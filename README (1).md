# KR AI PSX Portal: setup (sirf ek dafa, lagbhag 10 minute)

Is ke baad portal roz sham ko khud update hota hai. Aap sirf website kholte hain aur symbol likhte hain. Sab kuch free hai.

## Aap ko 4 files chahiye

1. `scripts/update.py`
2. `.github/workflows/update.yml`
3. `docs/index.html`
4. `README.md` (yeh file, upload karna zaroori nahi)

## Qadam 1: GitHub account

1. https://github.com par jayein aur Sign up karein (free).
2. Email verify kar lein.

## Qadam 2: Repository banayein

1. Upar right mein `+` dabayein, phir **New repository**.
2. Repository name: `psx-portal`
3. **Public** chunein (free GitHub Pages ke liye zaroori hai).
4. Neeche koi box tick na karein, phir **Create repository** dabayein.

## Qadam 3: Teen files bana kar paste karein

Naye repository ke page par **creating a new file** ka link dabayein (ya Add file, phir Create new file).

Har file ke liye yahi karein:

1. Upar "Name your file..." wale box mein file ka poora naam likhein. Slash `/` likhne se folder khud ban jata hai.
2. Neeche bare box mein file ka poora text copy karke paste karein.
3. Neeche **Commit changes** dabayein, phir dobara **Commit changes**.

Teeno files ke naam bilkul aise likhein:

- `scripts/update.py`
- `.github/workflows/update.yml`
- `docs/index.html`

## Qadam 4: Website on karein (GitHub Pages)

1. Repository mein **Settings** (upar tab) kholein.
2. Left menu mein **Pages**.
3. "Build and deployment" mein Source: **Deploy from a branch**.
4. Branch: `main`, folder: `/docs`, phir **Save**.
5. 1 se 2 minute baad usi page par aap ki website ka link aa jayega, jaise `https://AAPKA-NAAM.github.io/psx-portal/`.

## Qadam 5: Pehli baar data banayein

1. Repository mein **Actions** tab kholein.
2. Agar "Workflows aren't being run" jaisa button aaye to **I understand my workflows, go ahead and enable them** dabayein.
3. Left mein **Update PSX data** chunein, phir **Run workflow** (do dafa dabana parta hai).
4. 3 se 8 minute intezar karein. Hara tick aa jaye to data tayyar hai.
5. Apni website ka page reload karein. Symbol likh kar **Get signal** dabayein.

## Agar laal (red) X aa jaye

1. Actions mein us laal run par click karein, phir **update** par.
2. Neeche ke 30 lines copy karke mujhe bhej dein. Main script theek kar dunga.

Do aam wajahein:

- PSX ki website ne request roka. Script ke log mein yeh nazar aata hai.
- "Permission denied" ya `git push` ka masla: Settings, phir Actions, phir General, phir **Workflow permissions** mein **Read and write permissions** chunein aur Save karein. Phir Run workflow dobara dabayein.

## Roz ka kaam

Kuch nahi. Workflow Peer se Jumma tak (Monday se Friday) Pakistan ke waqt shaam 4:30 baje khud chalta hai. Agar kabhi kai hafte kuch na ho aur data purana lage, to Actions mein Run workflow ek dafa dabayein.

## Zaroori ehtiyat

- Signals sirf pichli qeematon se bante hain. Koi signal har baar sahi nahi hota.
- "Past record" dikhata hai ke pichle signals us stock par random din se behtar rahe ya nahi.
- KMI All Shares ki membership PSX ki list se aati hai aur badalti rehti hai. Shariah status ka aakhri faisla PSX ya kisi Shariah advisor se confirm karein.
- Yeh sirf seekhne ka zariya hai, investment advice nahi.
