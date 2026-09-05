# Hangtag SKU Extractor

Upload a multi-page hangtag PDF (one page per color variant) → scan every
page's `COLOR` / `DEP_DESC` / `SRP` / `ITEM NAME` / `BRD_CODE` / `SUP_CODE`
→ cross-check the item name against the filename → validate every field
against the POS masterlist → store the result.

```
hangtag-sku-extractor/
├── backend/    FastAPI + PyMuPDF + OpenCV + Tesseract
│   ├── app/
│   │   ├── main.py                 API routes
│   │   ├── page_extraction.py      scan every page of a multi-page hangtag PDF
│   │   ├── page_validation.py      check a scanned page against the POS masterlist
│   │   ├── page_storage.py         PageRowRepository + CSV backend
│   │   ├── barcode_validation.py   MasterlistStore (POS masterlist lookup)
│   │   ├── date_code.py            filename quarter/month/year -> SKU date code
│   │   ├── schemas.py / config.py
│   ├── data/
│   │   ├── page_extractions.csv             multi-page scan results (created at runtime)
│   │   ├── pos-masterlist-data-tracker.csv  BRD_CODE lookup for masterlist validation
│   │   └── reference/*.csv                  quarter/month/year date-code lookups
│   └── .dockerignore
├── frontend/   React + TypeScript + Vite
├── deploy/
│   └── nginx.conf   reverse-proxy + static frontend config — see "Deploying with nginx"
└── .do/
    └── app.yaml      DigitalOcean App Platform spec — see "Deploying on DigitalOcean App Platform"
```

## Prerequisites

- **Python 3.10+**
- **Node 18+**
- **Tesseract OCR** (the engine `pytesseract` calls, for the OCR fallback —
  see **Multi-page hangtag scan** below):
  - macOS: `brew install tesseract`
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
  - Windows: install from the UB-Mannheim build, then ensure `tesseract.exe`
    is on `PATH`.

## Run the backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload            # http://localhost:8000
```

Interactive API docs: <http://localhost:8000/docs>

## Run the frontend

```bash
cd frontend
npm install
npm run dev                              # http://localhost:5173
```

The Vite dev server proxies `/api` to the backend, so just open
<http://localhost:5173> and scan a tag PDF.

## Multi-page hangtag scan

Some tag families print `COLOR` / `DEP_DESC` / `SRP` / `ITEM NAME` / the
barcode line / `SUP_CODE` as real PDF text, one page per color variant — but
the line order isn't fixed, even within the same tag family. Three real
layouts observed so far (same 8 logical lines each time — 3 header lines,
then SRP/ITEM/COLOR/DEP_DESC/barcode in some order):

```
PHP 1,200                    PHP 1,750                    Chamoise
DVL Mini Clutch Sling        Keanu Tote                    Unisex
Black                        Black                          U-1248-CMS-0-...-SWD031-...
U-443-BLK-0-...-SWD031-...   Unisex                          PHP 850
Unisex                       U-1266-BLK-0-...-SWD027-...     Mara Sleeve

(SRP, ITEM, COLOR,           (SRP, ITEM, COLOR,             (COLOR, DEP_DESC,
 barcode, DEP_DESC)           DEP_DESC, barcode)              barcode, SRP, ITEM)
```

So `POST /api/extract-pages` (`page_extraction.py`) doesn't rely on a fixed
line offset from the barcode line — instead it uses two anchors that both
regexes find regardless of position, and reads everything else relative to
*them*:

| Field       | How it's read                                                              |
| ----------- | ---------------------------------------------------------------------------- |
| BRD_CODE    | leading segments of the barcode line before the SKU segment, e.g. `U-443-BLK-0` |
| SUP_CODE    | barcode line segment `date_code_segment_index`, e.g. `SWD031`               |
| Item name   | the line immediately after the SRP line (`PHP <amount>`) — true in all three layouts above, even the third where SRP sits near the *end* |
| DEP_DESC    | whichever line next to the barcode line (before *or* after) isn't already the SRP/item/color line |
| Color       | first tried as the line right after item name (works for the first two layouts); when that's out of range, instead the line right *before* whichever of {barcode line, DEP_DESC line} comes first — true in all three layouts, since color always immediately precedes that pair |

If none of that resolves a field (e.g. no SRP line at all — some layout not
yet seen), the configured line offsets (`page_item_name_line_offset` etc.)
are used as a last-resort fallback. A page with a real text layer but no
barcode-shaped line in it (e.g. a cover page) is skipped rather than
producing an empty row — but a page with **no text layer at all** (a
genuinely scanned or rasterized tag, as opposed to one authored with real
PDF text) falls back to **Tesseract OCR of the whole page**: it's rendered
to an image and OCR'd in full, with the OCR'd text run through the exact
same line-parsing logic above. Each row's `method` says which path it came
from (`"text-layer"` or `"ocr"`) — tune `HT_PAGE_OCR_PSM` if that layout
needs different Tesseract segmentation than the default (a single block of
text).

### Filename date-code conversion

A hangtag's filename encodes the SKU segment's date code as a quarter/
month/year triple instead of spelling it out, e.g.
`Q4_Dec_2026_DVL Mini Clutch Sling_Suntaya.pdf` for SKU segment `040L2600`.
`date_code.py` (`DateCodeStore`):

1. Pulls the quarter (`Q4`), month (`Dec`) and year (`2026`) tokens out of
   the filename.
2. Looks each one up in its reference CSV in `backend/data/reference/` —
   `QuarterNum` → `QuarterSKU` (`Q4` → `04`), `Month` → `POMonth` (`Dec` →
   `0L`), `Year` → `YearSKU` (`2026` → `2600`) — and concatenates the
   result: `04` + `0L` + `2600` = `040L2600`.
3. Compares that derived code against each page's SKU segment — surfaced as
   `filename_date_code` / `filename_date_code_match` on the validation
   result, e.g. a file named `Q1_...` whose barcode actually encodes `04`
   (Q4) fails this check, which is exactly the kind of filename/tag
   mismatch it's meant to catch.

The reference CSVs are auto-detected by header (not filename), so any CSV in
`backend/data/reference/` with `QuarterNum`/`QuarterSKU`, `Month`/`POMonth`,
or `Year`/`YearSKU` columns is picked up — the sample files are
`SWD-Hangtag Format-Qtr.csv`, `-Mth.csv`, `-Year.csv`. Edit them and call
`POST /api/masterlist/reload` (or restart) to pick up changes.

### Filename item-name cross-check

The filename itself (`Q4_Dec_2026_<Item Name>_<Supplier>.pdf`) carries its
own copy of the item name. A typo baked into the tag's own PDF text (e.g.
"Mara Sleeve" for what's actually "Marta Sleeve") reads back the same wrong
value every time no matter how carefully it's read, so it's cross-checked
against an independent source: if the filename's item name doesn't tally
with what was scanned off the tag (same whole-word-prefix comparison as the
masterlist check below), **the filename's version wins** — the tag's value
is replaced, and the correction is recorded in that row's `warnings` (never
applied silently), e.g. `"Item name mismatch: the tag reads 'Mara Sleeve',
the filename says 'Marta Sleeve' — used the filename's."` A filename that
doesn't match the `Q#_Month_YYYY_...` convention skips this check rather
than guessing.

### POS masterlist validation

Each row is checked against the POS masterlist (`page_validation.py`):
BRD_CODE locates the row (leading segments of the barcode line, matched
against the masterlist's `BRD_CODE` column — its values are usually a few
segments longer, so this matches on the *leading* segments, not full
equality), then that row's `COLOR` / `DEP_DESC` / `UPRICE` / `SUP_CODE` are
compared for an exact (case-insensitive / numeric) match — the tag's
printed price (still labeled `SRP`, since that's what's printed on the tag)
is checked against the masterlist's **`UPRICE`** column rather than its own
`SRP` column, since those two can genuinely differ per row (e.g. a bundle
price) and `UPRICE` is what's actually charged. Unicode ligatures are
normalized first, so a PDF glyph like "Aﬀogato" still matches masterlist
"Affogato" — and `ITEM NAME` for a case-insensitive **whole-word prefix**
match either way (masterlist names sometimes carry a trailing suffix the
tag doesn't print, e.g. tag "DVL Mini Clutch Sling" vs. masterlist "DVL
Mini Clutch Sling Bag" — the tag's name is a whole-word prefix of the
masterlist's). This is deliberately *not* plain substring containment: tag
"Keanu Tote" must not match masterlist "Mini Keanu Tote" just because it
appears inside it — that's a different, unrelated product (a Mini variant
with its own BRD_CODE), and a tag whose BRD_CODE points at it instead is
exactly the kind of wrong-code case this check exists to catch.

`COLOR` / `DEP_DESC` / `SRP` / `SUP_CODE` are blamed only on their own cell
(`color_match` etc.) — a mismatch there doesn't affect `brand_code_matched`.
`ITEM NAME` is different: `BRD_CODE` is the unique identifier `ITEM NAME`
hangs off of in the masterlist, so a code that's found but maps to the
wrong item name is still a bad code (wrong/mistyped `BRD_CODE`), not just a
bad name — an item-name mismatch turns *both* the `ITEM NAME` cell red
(`item_name_match`) *and* the `BRD_CODE` cell red (folded into
`brand_code_matched`, alongside "not found in the masterlist at all"). Each
page's SKU segment is also checked against the filename's date code (see
above).

Results are persisted to `backend/data/page_extractions.csv`, whose first
six columns are exactly `COLOR | DEP_DESC | SRP | ITEM NAME | BRD_CODE |
SUP_CODE`; the rest carry traceability (source file, page number, per-field
match outcome including the filename date-code check, issues).
`GET /api/page-extractions` lists everything stored so far (newest first),
shown in the UI as a persistent history table below the scan panel.

## API

| Method | Path                     | Purpose                                          |
| ------ | ------------------------ | ------------------------------------------------- |
| POST   | `/api/extract-pages`     | Upload a multi-page PDF → scan every page, validate, store |
| GET    | `/api/page-extractions`  | List stored multi-page scan results (newest first) |
| GET    | `/api/masterlist`        | POS masterlist status (brand codes loaded)       |
| POST   | `/api/masterlist/reload` | Re-scan the POS masterlist CSV and the quarter/month/year date-code reference CSVs |
| GET    | `/api/health`            | Liveness probe                                   |

## Tuning

Everything is configurable via env vars (prefix `HT_`) — see
`backend/.env.example`. The most useful:

- `HT_DPI` — render resolution for the OCR fallback; raise to 400 for tiny type.
- `HT_POS_MASTERLIST_CSV` — path to the BRD_CODE lookup file (default
  `backend/data/pos-masterlist-data-tracker.csv`).
- `HT_BRD_CODE_COLUMNS` / `HT_UPRICE_COLUMNS` / `HT_DEPARTMENT_COLUMNS` /
  `HT_COLOR_COLUMNS` / `HT_ITEM_NAME_COLUMNS` / `HT_SUP_CODE_COLUMNS` —
  masterlist column names accepted for each looked-up field (first hit
  wins).
- `HT_BRAND_CODE_SEGMENT_COUNT` — how many leading barcode segments form the
  brand code (default 3).
- `HT_DATE_CODE_SEGMENT_INDEX` — which barcode segment is SUP_CODE (default 6).
- `HT_PAGE_ITEM_NAME_LINE_OFFSET` / `HT_PAGE_COLOR_LINE_OFFSET` /
  `HT_PAGE_DEP_DESC_LINE_OFFSET` — where the item name / color / department
  lines sit relative to the barcode line (defaults -2 / -1 / +1), used only
  as a fallback when the SRP-line anchor isn't found.
- `HT_PAGE_OCR_PSM` — Tesseract page-segmentation mode for the OCR fallback
  (pages with no PDF text layer at all; default 6, "a single uniform block
  of text").

## Docker (backend)

The backend `Dockerfile` bundles Tesseract:

```bash
cd backend
docker build -t hangtag-backend .
docker run -p 8000:8000 -v "$PWD/data:/app/data" hangtag-backend
```

## Deploying with nginx

Production shape: **nginx** serves the built frontend as static files and
reverse-proxies `/api/*` to the FastAPI backend, which runs as its own
process on `127.0.0.1:8000` (not exposed directly to the internet). This
walkthrough targets a Linux server (Ubuntu/Debian; adjust package manager
and paths for others) with a domain already pointing at it — drop the
`certbot` step and use the server's IP as `server_name` if you don't have a
domain yet.

### 1. Get the code and Python dependencies onto the server

```bash
git clone <your-repo-url> /var/www/hangtag-extractor
cd /var/www/hangtag-extractor/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
sudo apt-get update && sudo apt-get install -y tesseract-ocr   # see Prerequisites above
deactivate
```

Copy `backend/.env.example` to `backend/.env` and adjust for production —
at minimum double-check `HT_POS_MASTERLIST_CSV` points at your real
masterlist file. `HT_CORS_ORIGINS` (frontend/backend origin allow-list) can
be left at its default: once nginx serves both the frontend and `/api` from
the same domain, the browser never makes a cross-origin request in the
first place.

### 2. Run the backend as a systemd service

Create `/etc/systemd/system/hangtag-backend.service`:

```ini
[Unit]
Description=Hangtag SKU Extractor backend (uvicorn)
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/var/www/hangtag-extractor/backend
Environment=PATH=/var/www/hangtag-extractor/backend/.venv/bin
ExecStart=/var/www/hangtag-extractor/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

`User=www-data` needs write access to `backend/data/` (that's where
`page_extractions.csv` and the reference CSVs live) —
`sudo chown -R www-data:www-data /var/www/hangtag-extractor/backend/data`.
Then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hangtag-backend
sudo systemctl status hangtag-backend   # should show "active (running)"
```

### 3. Build the frontend

Build it wherever's convenient (the server, or locally then `scp`/`rsync`
the `dist/` folder over) — it's static output, no Node needed on the server
afterward:

```bash
cd /var/www/hangtag-extractor/frontend
npm install
npm run build             # -> frontend/dist/
```

### 4. Install the nginx config

[`deploy/nginx.conf`](deploy/nginx.conf) serves `frontend/dist` and proxies
`/api/` to the systemd service above. Edit its `server_name` and `root`
placeholders for this server, then:

```bash
sudo apt-get install -y nginx
sudo cp deploy/nginx.conf /etc/nginx/sites-available/hangtag-extractor
sudo ln -s /etc/nginx/sites-available/hangtag-extractor /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default   # avoid it catching requests first
sudo nginx -t                                  # validates syntax before touching the live config
sudo systemctl reload nginx
```

Visit `http://your-domain.example.com` — the app should load, and
`http://your-domain.example.com/api/health` should return
`{"status":"ok",...}`.

### 5. HTTPS (recommended)

Once the plain-HTTP site above is confirmed working and DNS resolves to
this server:

```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.example.com
```

Certbot edits `deploy/nginx.conf`'s installed copy in place — adds a `listen
443 ssl` server block with its certificate paths, and an http→https
redirect on the existing block. It also sets up auto-renewal; confirm it
with `sudo certbot renew --dry-run`.

### Updating a deployed instance

```bash
cd /var/www/hangtag-extractor
git pull
cd backend && source .venv/bin/activate && pip install -r requirements.txt && deactivate
sudo systemctl restart hangtag-backend
cd ../frontend && npm install && npm run build
sudo systemctl reload nginx   # picks up the new frontend/dist immediately; not strictly required, but harmless
```

## Deploying on DigitalOcean App Platform

App Platform is DigitalOcean's PaaS: point it at a GitHub repo and it builds
and runs both components for you — no server, nginx, or systemd to manage,
and it terminates HTTPS itself. [`.do/app.yaml`](.do/app.yaml) defines two
components sharing one app and one domain, split by path (App Platform's
own router handles this, so the frontend's relative `/api/...` calls just
work — no CORS config needed):

- **`frontend`** (static site) — builds with `npm run build`, serves
  `frontend/dist` at `/`.
- **`backend`** (service) — builds `backend/Dockerfile` (a buildpack can't
  install the `tesseract-ocr` apt package the OCR fallback needs, so this
  has to be a Docker build, not App Platform's auto-detected Python
  buildpack), serves at `/api` with `preserve_path_prefix: true` — without
  that flag App Platform strips the `/api` prefix before forwarding, and
  every FastAPI route here is registered *as* `/api/...`, so a stripped
  request would 404.

### ⚠️ Read before deploying: the filesystem is ephemeral

App Platform's local disk is wiped on every deploy, restart, and scaling
event, and isn't shared between instances if you ever scale beyond one.
`backend/data/pos-masterlist-data-tracker.csv` and `backend/data/reference/*.csv`
are fine — they're read-only reference data baked into the image at build
time from what's in the repo, so they come back every time regardless. But
**`backend/data/page_extractions.csv` — the actual scan history — does
not survive a redeploy.** Every `git push` (with `deploy_on_push: true`)
silently resets it to empty.

That's acceptable for evaluating the app or low-stakes use, but not for
anything you need a durable audit trail from. Before relying on this in
production, do one of:

- **Export before every deploy**: `GET /api/page-extractions` returns
  everything currently stored — script a pull of that into your own
  storage as part of your deploy process.
- **Migrate to a database**: attach a
  [DigitalOcean Managed Database](https://docs.digitalocean.com/products/app-platform/how-to/store-data/)
  (Postgres) as a `databases` entry in `.do/app.yaml` and swap
  `page_storage.py`'s `PageRowRepository` for a database-backed
  implementation — same shape as the swap described for the old single-tag
  flow's storage layer, just not built yet for this one. Ask if you want
  this done.
- **Use the Droplet path instead** (see **Deploying with nginx** above) —
  a Droplet's disk is a normal persistent disk, so this isn't a concern
  there at all.

### 1. Push the repo to GitHub

App Platform deploys from a GitHub (or GitLab/Bitbucket) repo — this
project isn't on one yet if you've only been working locally. Create a
repo and push:

```bash
git init                      # if this directory isn't already a git repo
git add -A
git commit -m "Initial commit"
gh repo create hangtag-extractor --private --source=. --push
# or: create the repo on github.com, then
#   git remote add origin git@github.com:<you>/hangtag-extractor.git
#   git push -u origin main
```

### 2. Edit the app spec

Open [`.do/app.yaml`](.do/app.yaml) and replace both
`your-github-username/hangtag-extractor` placeholders with your actual
`<owner>/<repo>`. Adjust `region` if you'd rather not deploy to `nyc`.

### 3. Create the app — with `doctl`, not the web console's GitHub wizard

**The plain "Create App" → GitHub wizard in the web console can't be used
here.** It only auto-detects components by scanning the *repo root* for a
`package.json` / `requirements.txt` / `Dockerfile` — this repo has neither
at the root (they're in `frontend/` and `backend/`), and the console has no
screen to paste or upload a custom spec instead, so it fails with **"No
components detected."** That's expected for this layout, not a
misconfiguration — the fix is to create the app from `.do/app.yaml`
directly via `doctl` (or the API), which skips auto-detection entirely:

```bash
# Install doctl first if you haven't: https://docs.digitalocean.com/reference/doctl/how-to/install/
doctl auth init                              # one-time, needs a DO API token
doctl apps create --spec .do/app.yaml
```

If that fails with a permissions/access error on the repo instead ("make
sure we have permission to read your repo"), it means the DigitalOcean
GitHub App isn't authorized for it — go to
[github.com/settings/installations](https://github.com/settings/installations),
find "DigitalOcean App Platform", and either give it access to all repos or
add this one explicitly (private repos need to be added by name).

The first build takes a few minutes (the backend's Docker build installs
Tesseract). Once it's live, `doctl apps list` (or the app's page in the
console — it exists now, just wasn't how you created it) shows its
`ondigitalocean.app` URL — visit `<that-url>/api/health`, which should
return `{"status":"ok",...}`, then the URL itself for the app.

### 4. Custom domain (optional)

**Settings -> Domains** in the app's console page, or add a `domains:`
entry to `.do/app.yaml` and re-apply it (see below) — App Platform
provisions and renews the HTTPS certificate for it automatically.

### Updating a deployed app

With `deploy_on_push: true` (already set in the spec), any `git push` to
the tracked branch redeploys automatically — nothing else to do. If you
change `.do/app.yaml` itself (a new env var, a different instance size),
push it to the repo and apply it explicitly:

```bash
doctl apps list                                    # find this app's ID
doctl apps update <app-id> --spec .do/app.yaml
```

## Additionals

# Sample of actual file to be uploaded

Q4_Dec_2026_DVL Mini Clutch Sling_Suntaya

# Method for Filename Check vs SKU — ✅ implemented, see **Filename date-code
# conversion** above (`backend/app/date_code.py`)
- Get the Q4_Dec_2026 on the filename
- Compare it with the actual SKU on the images
- Convert 'Q4_Dec_2026' into this format '040L2600' (Q4Dec2026) using the csv files for month year and quarter as reference

# New Method for checking other details — ✅ implemented, see **Multi-page
# hangtag scan** above (`backend/app/page_extraction.py` /
# `page_validation.py` / `page_storage.py`, `POST /api/extract-pages`)
- Scan all the PDF pages into separate rows of data. Data below is an example of one of the pages of hangtag PDF
COLOR (ex. Black)
DEP_DESC  (ex. Unisex)
UPRICE (ex. PHP 1,200)
ITEM NAME (ex. DVL Mini Clutch Sling)
BRD_CODE (ex. U-443-BLK-0) - also corresponds to the whole barcode
SUP_CODE (ex. SWD031)
- The resulting CSV should be
COLOR| DEP_DESC | SRP | ITEM NAME | BRD_CODE | SUP_CODE
Black | Unisex | 1,200 | DVL Mini Clutch Sling | U-443-BLK-0 | SWD031

- Then check it with POS Masterlist


User Email            Team       Droplet Limit    Email Verified    User UUID                               Status
carlgubz@gmail.com    My Team    10               true              26539c89-4526-4848-9e8b-1410f84814b8    active
