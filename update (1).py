#!/usr/bin/env python3
"""
KR AI PSX Portal: daily data builder.

Reads the PSX screener and each stock's daily history, scores every stock,
runs a simple back-test, and writes two files for the website:

    docs/data/summary.json   one row per stock (signal, score, reasons, filters)
    docs/data/prices.json    the last closes of each stock, for the charts

Only the Python standard library is used.
"""
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.request import Request, urlopen

BASE = "https://dps.psx.com.pk"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "docs", "data"))

HORIZON = 10      # trading days looked ahead in the back-test
KEEP = 180        # closes kept per stock for the charts
MAX_HIST = 1000   # newest closes used for the back-test
MIN_BARS = 60     # fewer closes than this: no signal
WORKERS = 6
PKT = dt.timezone(dt.timedelta(hours=5))

# PSX sector codes. Used only when the screener page does not name them.
SECTORS = {
    "0801": "Automobile Assembler", "0802": "Automobile Parts & Accessories",
    "0803": "Cable & Electrical Goods", "0804": "Cement", "0805": "Chemical",
    "0806": "Close-End Mutual Fund", "0807": "Commercial Banks",
    "0808": "Engineering", "0809": "Fertilizer", "0810": "Food & Personal Care",
    "0811": "Glass & Ceramics", "0812": "Insurance",
    "0813": "Inv. Banks / Securities", "0814": "Jute", "0815": "Leasing Companies",
    "0816": "Leather & Tanneries", "0818": "Miscellaneous", "0819": "Modarabas",
    "0820": "Oil & Gas Exploration", "0821": "Oil & Gas Marketing",
    "0822": "Paper, Board & Packaging", "0823": "Pharmaceuticals",
    "0824": "Power Generation & Distribution", "0825": "Refinery",
    "0826": "Sugar & Allied", "0827": "Synthetic & Rayon",
    "0828": "Technology & Communication", "0829": "Textile Composite",
    "0830": "Textile Spinning", "0831": "Textile Weaving", "0832": "Tobacco",
    "0833": "Transport", "0834": "Vanaspati & Allied", "0835": "Woollen",
    "0836": "REIT", "0837": "Exchange Traded Funds", "0838": "Property",
    "0839": "Apparel",
}


def log(*a):
    print(*a, flush=True)


def get(url, tries=4, timeout=30):
    last = None
    for i in range(tries):
        try:
            req = Request(url, headers={"User-Agent": UA, "Accept": "*/*",
                                        "Referer": BASE + "/"})
            with urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # network, HTTP error, timeout
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


# ---------------------------------------------------------------- parsing
def pnum(s):
    if s is None:
        return None
    t = re.sub(r"[,%\s]", "", str(s))
    if t in ("", "-"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def pmcap(s):
    m = re.match(r"^([\d.]+)\s*([KMBT]?)$", str(s or "").replace(",", "").strip(), re.I)
    if not m:
        return 0.0
    mult = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(2).upper()]
    try:
        return float(m.group(1)) * mult
    except ValueError:
        return 0.0


class TableParser(HTMLParser):
    """Collects table rows and <select> options from an HTML page."""

    def __init__(self):
        super().__init__()
        self.rows, self.selects = [], []
        self._row = self._cell = self._sel = self._opt = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "select":
            self._sel = {"id": a.get("id") or a.get("name") or "", "opts": []}
        elif tag == "option" and self._sel is not None:
            self._opt = {"value": a.get("value", ""), "text": ""}

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
        elif tag == "option" and self._opt is not None and self._sel is not None:
            self._opt["text"] = " ".join(self._opt["text"].split())
            self._sel["opts"].append(self._opt)
            self._opt = None
        elif tag == "select" and self._sel is not None:
            self.selects.append(self._sel)
            self._sel = None

    def handle_data(self, d):
        if self._cell is not None:
            self._cell.append(d)
        if self._opt is not None:
            self._opt["text"] += d


def sector_name(cell, smap):
    c = (cell or "").strip()
    if re.fullmatch(r"\d{3,4}", c):
        return smap.get(c) or SECTORS.get(c) or "Sector " + c
    return c.title() if c.isupper() else c


def fetch_screener():
    html = get(BASE + "/screener")
    p = TableParser()
    p.feed(html)
    smap = {}
    for sel in p.selects:
        for o in sel["opts"]:
            v = o["value"].strip()
            if re.fullmatch(r"\d{3,4}", v) and o["text"]:
                smap[v] = o["text"]
    col = {"symbol": 0, "sector": 1, "listed": 2, "mcap": 3, "price": 4, "chg": 5, "pe": 7, "dy": 8}
    rows, start = p.rows, 0
    for i, r in enumerate(rows[:10]):
        if any(re.match(r"^symbol", c, re.I) for c in r):
            rx = {"symbol": r"^symbol", "sector": r"^sector", "listed": r"listed",
                  "mcap": r"market\s*cap", "price": r"^price", "chg": r"^change",
                  "pe": r"^p\s*/?\s*e", "dy": r"div"}
            for k, pat in rx.items():
                for j, c in enumerate(r):
                    if re.search(pat, c, re.I):
                        col[k] = j
                        break
            start = i + 1
            break
    out, seen = [], set()
    for r in rows[start:]:
        if len(r) < 4:
            continue
        tok = (r[col["symbol"]] if col["symbol"] < len(r) else "").split()
        sym = tok[0].upper() if tok else ""
        if not re.fullmatch(r"[A-Z0-9]{1,12}", sym) or sym in seen:
            continue
        seen.add(sym)

        def cell(k):
            return r[col[k]] if col[k] < len(r) else ""

        pe = pnum(cell("pe"))
        out.append({
            "sym": sym,
            "flags": " ".join(tok[1:]).replace("(", "").replace(")", ""),
            "sector": sector_name(cell("sector"), smap),
            "idx": [x for x in re.split(r"[,\s]+", cell("listed").upper()) if x and x != "-"],
            "mcap": pmcap(cell("mcap")),
            "price": pnum(cell("price")),
            "chg": pnum(cell("chg")),
            "pe": pe if pe and pe > 0 else None,
            "dy": pnum(cell("dy")),
        })
    return out


def fetch_symbol_info():
    """Company names (and a fallback symbol list) from the PSX symbols feed."""
    data = json.loads(get(BASE + "/symbols"))
    info = {}
    for d in data:
        sym = str(d.get("symbol", "")).upper()
        if sym:
            info[sym] = d
    return info


def to_date(ts):
    try:
        if isinstance(ts, (int, float)) or re.fullmatch(r"\d+(\.\d+)?", str(ts)):
            v = float(ts)
            if v > 1e11:
                v /= 1000.0
            return dt.datetime.fromtimestamp(v, tz=PKT).date()
        s = str(ts).strip()
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%b %d, %Y", "%d %b %Y"):
            try:
                return dt.datetime.strptime(s[:12].strip(", "), fmt).date()
            except ValueError:
                pass
        return dt.date.fromisoformat(s[:10])
    except Exception:
        return None


def fetch_eod(sym):
    j = json.loads(get("%s/timeseries/eod/%s" % (BASE, sym)))
    rows = j.get("data") if isinstance(j, dict) else j
    pts = {}
    for r in rows or []:
        if isinstance(r, (list, tuple)) and len(r) >= 2:
            ts, c = r[0], r[1]
        elif isinstance(r, dict):
            ts = r.get("timestamp") or r.get("date") or r.get("t")
            c = r.get("close") or r.get("c") or r.get("price")
        else:
            continue
        try:
            c = float(c)
        except (TypeError, ValueError):
            continue
        d = to_date(ts)
        if c > 0 and d:
            pts[d] = c
    days = sorted(pts)
    return days, [pts[d] for d in days]


# ------------------------------------------------------------- indicators
def sma(a, n):
    out, s = [None] * len(a), 0.0
    for i, v in enumerate(a):
        s += v
        if i >= n:
            s -= a[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(a, n):
    out = [None] * len(a)
    if len(a) < n:
        return out
    e = sum(a[:n]) / n
    out[n - 1] = e
    k = 2 / (n + 1)
    for i in range(n, len(a)):
        e = a[i] * k + e * (1 - k)
        out[i] = e
    return out


def rsi(a, n=14):
    out = [None] * len(a)
    if len(a) <= n:
        return out
    g = l = 0.0
    for i in range(1, n + 1):
        d = a[i] - a[i - 1]
        if d >= 0:
            g += d
        else:
            l -= d
    g /= n
    l /= n
    out[n] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    for i in range(n + 1, len(a)):
        d = a[i] - a[i - 1]
        g = (g * (n - 1) + (d if d > 0 else 0)) / n
        l = (l * (n - 1) + (-d if d < 0 else 0)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def macd(a):
    e12, e26 = ema(a, 12), ema(a, 26)
    line = [None if e26[i] is None else e12[i] - e26[i] for i in range(len(a))]
    first = next((i for i, v in enumerate(line) if v is not None), None)
    sig = [None] * len(a)
    if first is not None:
        for j, v in enumerate(ema(line[first:], 9)):
            sig[first + j] = v
    return line, sig


def f2(v):
    return "{:,.2f}".format(v)


def judge(i, c, s20, s50, rs, ml, sg, want_text=False):
    """Score one day from -5 to +5. Same rules as the website explains."""
    if s20[i] is None or rs[i] is None or ml[i] is None or sg[i] is None:
        return None
    price, pts, why = c[i], 0, []

    def add(p, t):
        nonlocal pts
        pts += p
        if want_text:
            why.append({"p": p, "t": t})

    if s50[i] is not None:
        if price > s50[i]:
            add(1, "The price (Rs %s) is above its 50-day average (Rs %s). The medium-term trend is up." % (f2(price), f2(s50[i])))
        else:
            add(-1, "The price (Rs %s) is below its 50-day average (Rs %s). The medium-term trend is down." % (f2(price), f2(s50[i])))
        if s20[i] > s50[i]:
            add(1, "The 20-day average is above the 50-day average. Recent prices are stronger than the longer run.")
        else:
            add(-1, "The 20-day average is below the 50-day average. Recent prices are weaker than the longer run.")
    else:
        if price > s20[i]:
            add(1, "The price is above its 20-day average. The short-term trend is up.")
        else:
            add(-1, "The price is below its 20-day average. The short-term trend is down.")
    hist = ml[i] - sg[i]
    if hist > 0:
        add(1, "MACD is above its signal line (gap %.2f). Momentum is building upward." % hist)
    else:
        add(-1, "MACD is below its signal line (gap %.2f). Momentum is fading or turning down." % hist)
    r = rs[i]
    if r < 30:
        add(2, "RSI is %.1f, below 30. The stock looks oversold and a bounce is more likely." % r)
    elif r < 45:
        add(1, "RSI is %.1f. Selling pressure has cooled and there is room to rise." % r)
    elif r > 70:
        add(-2, "RSI is %.1f, above 70. The stock looks overbought and a pullback is more likely." % r)
    elif r > 60:
        add(-1, "RSI is %.1f. It is getting stretched on the upside." % r)
    else:
        add(0, "RSI is %.1f, in the neutral 45 to 60 zone. It adds no push either way." % r)
    label = "BUY" if pts >= 2 else ("SELL" if pts <= -2 else "HOLD")
    return {"score": pts, "label": label, "why": why, "hist": hist}


def backtest(c, labels):
    """What happened HORIZON days after each past BUY or SELL day."""
    ups = tot = 0
    buys, sells = [], []
    for i in range(len(c) - HORIZON):
        if labels[i] is None:
            continue
        r = c[i + HORIZON] / c[i] - 1
        tot += 1
        ups += 1 if r > 0 else 0
        if labels[i] == "BUY":
            buys.append(r)
        elif labels[i] == "SELL":
            sells.append(r)

    def side(rs, up):
        if not rs:
            return {"n": 0}
        hits = sum(1 for r in rs if (r > 0 if up else r < 0))
        return {"n": len(rs), "hit": round(hits / len(rs) * 100, 1),
                "avg": round(sum(rs) / len(rs) * 100, 2)}

    return {"days": tot, "base": round(ups / tot * 100, 1) if tot else None,
            "buy": side(buys, True), "sell": side(sells, False)}


def edge_of(bt, signal):
    if signal not in ("BUY", "SELL") or bt["base"] is None:
        return None
    s = bt["buy" if signal == "BUY" else "sell"]
    if s["n"] < 20:
        return "few"
    base = bt["base"] if signal == "BUY" else 100 - bt["base"]
    good = s["avg"] > 0 if signal == "BUY" else s["avg"] < 0
    return "edge" if (s["hit"] - base >= 5 and good) else "none"


def vol_stop(c, n=14):
    ch = [abs(c[i] - c[i - 1]) for i in range(len(c) - n, len(c))]
    m = sum(ch) / len(ch)
    return round(max(c[-1] - 2 * m, 0), 2), round(2 * m / c[-1] * 100, 2)


def analyse(closes):
    c = closes[-MAX_HIST:]
    s20, s50, rs = sma(c, 20), sma(c, 50), rsi(c, 14)
    ml, sg = macd(c)
    labels = []
    for i in range(len(c)):
        j = judge(i, c, s20, s50, rs, ml, sg)
        labels.append(j["label"] if j else None)
    last = judge(len(c) - 1, c, s20, s50, rs, ml, sg, want_text=True)
    if last is None:
        return None
    bt = backtest(c, labels)
    stop, risk = vol_stop(c)
    n = len(c) - 1
    return {
        "score": last["score"], "signal": last["label"], "why": last["why"],
        "rsi": round(rs[n], 1), "hist": round(last["hist"], 3),
        "s20": round(s20[n], 2), "s50": round(s50[n], 2) if s50[n] is not None else None,
        "stop": stop, "risk_pct": risk, "bt": bt, "edge": edge_of(bt, last["label"]),
    }


# ------------------------------------------------------------------- main
def main():
    log("Reading the PSX screener...")
    stocks, fallback = [], False
    try:
        stocks = fetch_screener()
        log("Screener rows read:", len(stocks))
        if stocks:
            log("First row:", json.dumps(stocks[0]))
    except Exception as e:
        log("Screener failed:", repr(e))
    info = {}
    try:
        info = fetch_symbol_info()
        log("Symbols feed entries:", len(info))
    except Exception as e:
        log("Symbols feed failed:", repr(e))
    if len(stocks) < 100:
        log("Screener gave too few rows, using the symbols feed instead (no index filters).")
        fallback = True
        stocks = []
        for sym, d in info.items():
            if d.get("isDebt") or d.get("isETF"):
                continue
            stocks.append({"sym": sym, "flags": "", "sector": d.get("sectorName") or "",
                           "idx": [], "mcap": 0.0, "price": None, "chg": None,
                           "pe": None, "dy": None})
    if len(stocks) < 100:
        log("ERROR: could not get a stock list from PSX. Nothing was changed.")
        sys.exit(1)

    active = stocks if fallback else [s for s in stocks if s["mcap"] > 0]
    log("Stocks to download:", len(active))

    def work(s):
        try:
            return s["sym"], fetch_eod(s["sym"]), None
        except Exception as e:
            return s["sym"], None, repr(e)

    results = {}
    errors = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for sym, res, err in ex.map(work, active):
            if res and res[1]:
                results[sym] = res
            else:
                errors.append((sym, err or "no data"))
    log("History downloaded for %d of %d stocks." % (len(results), len(active)))
    for sym, err in errors[:5]:
        log("  example failure:", sym, err)
    if len(results) < max(10, 0.5 * len(active)):
        log("ERROR: too many downloads failed. Old data was kept.")
        sys.exit(1)

    out_rows, prices, newest = [], {}, None
    for s in active:
        row = dict(s)
        row["name"] = (info.get(s["sym"], {}) or {}).get("name") or ""
        res = results.get(s["sym"])
        row.update({"signal": None, "score": None, "bars": 0})
        if res:
            days, closes = res
            row["bars"] = len(closes)
            row["date"] = days[-1].isoformat()
            row["last"] = round(closes[-1], 2)
            if newest is None or days[-1] > newest:
                newest = days[-1]
            stale = (dt.date.today() - days[-1]).days > 10
            row["stale"] = stale
            if len(closes) >= MIN_BARS and not stale:
                a = analyse(closes)
                if a:
                    row.update(a)
            prices[s["sym"]] = {"d": days[-1].isoformat(),
                                "c": [round(x, 2) for x in closes[-KEEP:]]}
        out_rows.append(row)

    os.makedirs(OUT, exist_ok=True)
    summary = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "asof": newest.isoformat() if newest else None,
        "horizon": HORIZON,
        "filters": not fallback,
        "count": len(out_rows),
        "stocks": out_rows,
    }
    with open(os.path.join(OUT, "summary.json"), "w") as f:
        json.dump(summary, f, separators=(",", ":"))
    with open(os.path.join(OUT, "prices.json"), "w") as f:
        json.dump(prices, f, separators=(",", ":"))
    signals = [r["signal"] for r in out_rows]
    log("Done. BUY %d, HOLD %d, SELL %d, no signal %d." % (
        signals.count("BUY"), signals.count("HOLD"), signals.count("SELL"),
        signals.count(None)))


if __name__ == "__main__":
    main()
