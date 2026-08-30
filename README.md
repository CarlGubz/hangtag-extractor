# Hangtag SKU Extractor

Upload a hangtag PDF → OCR the **green-highlighted SKU** under the barcode →
store it → compare it against your reference data sources → validate the
barcode's segments against business rules.

For the sample tag `U-1205-AGN-0-040L2600-SWD026-0001364`, the app extracts the
green segment **`040L2600`** and checks it against every CSV in the reference
folder, and additionally validates:

1. Brand code `U-1205-AGN` (leading segments) appears in the `BRD_CODE` column
   of `backend/data/pos-masterlist-data-tracker.csv` — this also locates the
   masterlist row used for checks 2–5.
2. That row's price is populated (`UPRICE`, e.g. `P850`).
3. That row's department is populated (`DEP_DESC`, e.g. `Unisex`).
4. That row's color is populated (`COLOR`, e.g. `Army Green`).
5. That row's item name is populated (`ITEM NAME`, e.g. `DVL Chibi`).
6. SKU segment `040L2600` appears in the uploaded file's filename.
7. Date-code segment `SWD026` appears in the uploaded file's filename.

(The trailing serial number, e.g. `0001364`, isn't checked against anything.)

```
hangtag-sku-extractor/
├── backend/    FastAPI + PyMuPDF + OpenCV + Tesseract
│   ├── app/
│   │   ├── main.py                 API routes
│   │   ├── ocr.py                  render PDF → find green → OCR the SKU
│   │   ├── storage.py              SkuRepository interface + CSV backend
│   │   ├── postgres_repository.py  drop-in PostgreSQL backend (template)
│   │   ├── comparison.py           match SKUs against reference CSVs
│   │   ├── barcode_validation.py   validate barcode segments (brand code / filename)
│   │   ├── schemas.py / config.py
│   └── data/
│       ├── extracted_skus.csv               the "database" (created at runtime)
│       ├── pos-masterlist-data-tracker.csv  BRD_CODE lookup for brand-code validation
│       └── reference/*.csv                  your data sources to compare against
└── frontend/   React + TypeScript + Vite
```

## How the SKU is found

1. **Render** the first PDF page to an image (PyMuPDF, 300 DPI).
2. **Isolate the green highlight** by HSV colour thresholding (OpenCV) and take
   its bounding box — this is how the app knows *which* part of the code is the
   SKU rather than reading the whole line.
3. **Crop + binarise + OCR** that box with Tesseract, restricted to
   alphanumerics.
4. The whole under-barcode line is also captured for reference.

> **More accuracy, optionally:** set `HT_PREFER_TEXT_LAYER=true`. If the PDF has
> a real text layer and the highlight is a green vector rectangle, the app reads
> the exact glyphs inside it (no OCR error) and only falls back to OCR when
> needed.

## Prerequisites

- **Python 3.10+**
- **Node 18+**
- **Tesseract OCR** (the engine `pytesseract` calls):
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
<http://localhost:5173> and upload a tag.

## Reference data (the comparison sources)

`backend/data/reference/` is empty by default — the POS masterlist
(`pos-masterlist-data-tracker.csv`, see **Barcode validation** below) is the
source of truth now, so the small standalone sample CSVs that used to live
here were removed. You can still drop additional CSV files in here if you
want extra SKU-vs-reference-data sources checked (each file is auto-detected
by a `sku` / `style_code` / `code` … column, first column as a fallback);
with the folder empty, that comparison's `match_status` will always report
`unmatched`. After editing files, call `POST /api/references/reload` (or
restart) to pick up changes.

## Barcode validation (masterlist + filename checks)

Every upload's full barcode line is split on `-` and checked against business
rules, in addition to the existing SKU-vs-reference-data comparison:

| Check         | Barcode segment(s) / source                 | Checked against                                        |
| ------------- | -------------------------------------------- | -------------------------------------------------------- |
| Brand code    | leading segments 1–3, e.g. `U-1205-AGN`      | `BRD_CODE` column of `pos-masterlist-data-tracker.csv`  |
| Price         | the matched masterlist row                   | `UPRICE` is populated, e.g. `P850`                       |
| Department    | the matched masterlist row                   | `DEP_DESC` is populated, e.g. `Unisex`                   |
| Color         | the matched masterlist row                   | `COLOR` is populated, e.g. `Army Green`                  |
| Item name     | the matched masterlist row                   | `ITEM NAME` is populated, e.g. `DVL Chibi`                |
| SKU segment   | segment 5, e.g. `040L2600`                   | the uploaded file's filename                              |
| Date code     | segment 6, e.g. `SWD026`                     | the uploaded file's filename                              |

The trailing serial-number segment (e.g. `0001364`) isn't checked against
anything.

The masterlist's `BRD_CODE` values are usually a few segments longer than the
brand code (e.g. `U-1205-AGN-0`), so the brand-code check matches on the
*leading* segments, not full equality — and that match is what locates the
row used for the price/department/color/item-name checks (there's nothing on
the tag itself to OCR those against, since this tag family has no PDF text
layer, so they're surfaced from — and checked for completeness in — that
masterlist row). All segment positions and column names are configurable —
see **Tuning** below.

The result of these checks (`UploadResponse.validation`) is shown in the UI as
a pass/fail checklist and persisted per-record as `brand_code`,
`validation_status` (`passed` / `failed` / `not_checked`), and
`validation_issues`.

## API

| Method | Path                     | Purpose                                          |
| ------ | ------------------------ | ------------------------------------------------- |
| POST   | `/api/extract`           | Upload a PDF → extract, compare, validate, store |
| GET    | `/api/records`           | List stored extractions (newest first)           |
| GET    | `/api/references`        | List loaded reference sources                    |
| POST   | `/api/references/reload` | Re-scan the reference directory                  |
| GET    | `/api/masterlist`        | POS masterlist status (brand codes loaded)       |
| POST   | `/api/masterlist/reload` | Re-scan the POS masterlist CSV                   |
| GET    | `/api/health`            | Liveness probe                                   |

## Switching CSV → PostgreSQL later

Storage sits behind the `SkuRepository` interface, so the migration is a
one-line swap:

```bash
pip install sqlalchemy psycopg2-binary
export DATABASE_URL=postgresql+psycopg2://user:pass@localhost/hangtags
```

In `backend/app/main.py` replace:

```python
repository = CsvSkuRepository(settings.extracted_csv)
```

with:

```python
import os
from .postgres_repository import PostgresSkuRepository
repository = PostgresSkuRepository(os.environ["DATABASE_URL"])
```

Nothing else changes — `postgres_repository.py` already implements the same
`add` / `list` / `find_by_sku` methods.

## Tuning

Everything is configurable via env vars (prefix `HT_`) — see
`backend/.env.example`. The most useful:

- `HT_DPI` — render resolution; raise to 400 for tiny type.
- `HT_GREEN_HSV_LOWER` / `HT_GREEN_HSV_UPPER` — widen if your highlight colour
  differs from the sample lime green.
- `HT_SKU_REGEX` — enforce a SKU format and flag mismatches.
- `HT_PREFER_TEXT_LAYER` — exact text-layer extraction when available.
- `HT_POS_MASTERLIST_CSV` — path to the BRD_CODE lookup file (default
  `backend/data/pos-masterlist-data-tracker.csv`).
- `HT_BRD_CODE_COLUMNS` / `HT_UPRICE_COLUMNS` / `HT_DEPARTMENT_COLUMNS` /
  `HT_COLOR_COLUMNS` / `HT_ITEM_NAME_COLUMNS` — column names accepted for
  each looked-up field (first hit wins).
- `HT_BRAND_CODE_SEGMENT_COUNT` — how many leading barcode segments form the
  brand code (default 3).
- `HT_DATE_CODE_SEGMENT_INDEX` — which segment is the date code checked
  against the filename (default 6).

## Docker (backend)

The backend `Dockerfile` bundles Tesseract:

```bash
cd backend
docker build -t hangtag-backend .
docker run -p 8000:8000 -v "$PWD/data:/app/data" hangtag-backend
```
