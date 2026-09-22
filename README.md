# Hangtag Checker
Upload a multi-page hangtag PDF (one page per variant) → scan every page's
printed fields → cross-check the item name against the filename → validate
every field against the POS masterlist → store the result.

The frontend is a small multi-page app, not one long scrolling dashboard: a
**home page** with three tag-shaped buttons — **Bags**, **Apparel**,
**Barcode Scanner** — each opening its own dedicated page/URL
(`/bags`, `/apparel`, `/scanner`), client-side routed with
[react-router-dom](https://reactrouter.com/) (`frontend/src/App.tsx` /
`frontend/src/pages/`). Every page keeps its own upload panel, history table,
and CSV — nothing shared between them except the POS masterlist they all
validate against:

- **Bags** (`/bags`) — `COLOR` / `DEP_DESC` / `SRP` / `ITEM NAME` / `BRD_CODE` / `SUP_CODE`
- **Apparel** (`/apparel`) — `DEP_DESC` / `SRP` / `ITEM NAME` / `SIZE` / `COLOR` / `BRD_CODE` / `SUP_CODE`
  — same checks as bags, plus `SIZE` validated against a SIZE reference CSV
- **Barcode Scanner** (`/scanner`) — a PDF-free way to check one physical
  apparel tag on the spot: scan its barcode with the browser's camera, fill
  in the rest from the POS masterlist, check it against the physical tag in
  hand (see **Live apparel barcode check** below)

Every row that fails validation, on any of the three pages, also gets a
**Reasoning** column: a short AI-written diagnosis of *why* it likely
failed — a genuine data/printing mismatch, a probable OCR-or-camera-scan
misread of one field, or the wrong tag on the wrong item — on top of, never
instead of, the deterministic pass/fail check, which stays authoritative
either way. Blank for a passed row, always. See **AI second-opinion review**
below.

```
hangtag-sku-extractor/
├── backend/    FastAPI + PyMuPDF + OpenCV + Tesseract
│   ├── app/
│   │   ├── main.py                 API routes
│   │   ├── tag_parsing.py          low-level line/segment/barcode/OCR helpers shared by both flows below
│   │   ├── page_extraction.py      scan every page of a multi-page BAG hangtag PDF
│   │   ├── page_validation.py      check a scanned bag page against the POS masterlist
│   │   ├── page_storage.py         PageRowRepository + CSV backend (bags)
│   │   ├── apparel_extraction.py   scan every page of a multi-page APPAREL hangtag PDF (adds SIZE);
│   │   │                          also exposes parse_apparel_text(), the plain-text parser reused below
│   │   ├── apparel_validation.py   check a scanned apparel page against the POS masterlist + SIZE reference
│   │   ├── apparel_page_storage.py ApparelPageRowRepository + CSV backend (apparel)
│   │   ├── live_apparel_scan.py    live single-tag check: camera-scanned barcode + pasted tag text, no PDF
│   │   ├── ai_review.py            AI second opinion (Claude) on why a failed row failed — see below
│   │   ├── barcode_validation.py   MasterlistStore (POS masterlist lookup)
│   │   ├── date_code.py            filename quarter/month/year -> SKU date code
│   │   ├── size_code.py            SIZE label <-> SIZE-SKU code lookup (apparel only)
│   │   ├── schemas.py / config.py
│   ├── data/
│   │   ├── page_extractions.csv             bag scan results (created at runtime)
│   │   ├── apparel_page_extractions.csv     apparel PDF scan results (created at runtime)
│   │   ├── live_apparel_scans.csv           live barcode-check results (created at runtime)
│   │   ├── pos-masterlist-data-tracker.csv  BRD_CODE lookup for masterlist validation
│   │   └── reference/*.csv                  quarter/month/year date-code + SIZE lookups
│   └── .dockerignore
├── frontend/   React + TypeScript + Vite
│   └── src/
│       ├── pages/            HomePage + one page per feature (BagsPage, ApparelPage, BarcodeScannerPage)
│       │                     — PageShell.tsx is the shared "← Home" header/theming frame they all use
│       ├── components/       the actual upload panels + history tables, unchanged by which page hosts them
│       ├── icons.tsx         inline line-icons for the three tag families
│       └── App.tsx           react-router-dom routes: / /bags /apparel /scanner
├── deploy/
│   └── nginx.conf   reverse-proxy + static frontend config — see "Deploying with nginx"
└── .do/
    └── app.yaml      DigitalOcean App Platform spec — see "Deploying on DigitalOcean App Platform"
```

## Prerequisites

- **Python 3.10+**
- **Node 18+**
- **Tesseract OCR** (the engine `pytesseract` calls, for the OCR fallback —
  see **Bag hangtag scan** / **Apparel hangtag scan** below):
  - macOS: `brew install tesseract`
  - Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
  - Windows: install from the UB-Mannheim build, then ensure `tesseract.exe`
    is on `PATH`.
- **An `ANTHROPIC_API_KEY`** — optional. Powers the AI-written **Reasoning**
  column (see **AI second-opinion review** below); without one, everything
  else works exactly the same, that column just stays blank.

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
asd
The Vite dev server proxies `/api` to the backend, so just open
<http://localhost:5173> — pick Bags, Apparel, or Barcode Scanner off the
home page (or go straight to `/bags`, `/apparel`, `/scanner`) and scan a tag.

The **live barcode check**'s camera (see below) needs `getUserMedia`, which
browsers only grant on `localhost`/`127.0.0.1` or a real `https://` origin —
it won't work over plain `http://` on a LAN IP or a non-`localhost`
hostname. That's already satisfied by `npm run dev` locally and by the
`https://` deployment paths below (nginx + certbot, or DigitalOcean App
Platform); the manual barcode text field still works everywhere regardless.

## Frontend pages

`frontend/src/App.tsx` sets up four client-side routes
([react-router-dom](https://reactrouter.com/)):

| Route      | Page                              | What it does |
| ---------- | ---------------------------------- | ------------ |
| `/`        | `pages/HomePage.tsx`               | Three tag-shaped buttons — Bags, Apparel, Barcode Scanner — each its own colour identity (amber / indigo / green), tilted like real hangtags fanned on a table, straightening on hover. |
| `/bags`    | `pages/BagsPage.tsx`               | `MultiPagePanel` + `PageRecordsTable` — the bag PDF upload flow. |
| `/apparel` | `pages/ApparelPage.tsx`            | `ApparelPanel` + `ApparelRecordsTable` — the apparel PDF upload flow. |
| `/scanner` | `pages/BarcodeScannerPage.tsx`     | `LiveApparelScanPanel` + `LiveApparelScanRecordsTable` — the live camera barcode check (see **Live apparel barcode check** below). |

Any unmatched path redirects to `/`. The three feature pages share
`pages/PageShell.tsx` — a "← Hangtag Checker" link back home plus a section
header — rather than duplicating that chrome three times; the actual upload
panels and history tables underneath are the exact same components the
single-page version used, untouched, just each now living on its own route
instead of all three stacked on one long page.

**Per-page colour theming, with no component changes:** `PageShell` sets one
`data-accent="bags" | "apparel" | "scanner"` attribute on its wrapper;
`styles.css` swaps the `--accent`/`--accent-tint` CSS custom properties for
everything nested inside that attribute. Buttons' focus rings, dropzone
hover borders, links, and section headers already read those two variables
off the cascade, so a whole page re-themes from one attribute — no `if`
statements, no prop drilling, no per-component variant classes. "Passed"/
"Failed" badges are deliberately **not** wired to `--accent` (a separate
fixed `--success` variable instead), so a passing check always reads green
regardless of which page it's on.

## Bag hangtag scan

Some tag families print `COLOR` / `DEP_DESC` / `SRP` / `ITEM NAME` / the
barcode line / `SUP_CODE` as real PDF text, one page per color variant — but
the line order isn't fixed, even within the same tag family. Four real
layouts observed so far:

```
PHP 1,200                    PHP 1,750                    Chamoise                      Unisex
DVL Mini Clutch Sling        Keanu Tote                    Unisex                        Eiden Sling PHP1,500
Black                        Black                          U-1248-CMS-0-...-SWD031-...   Black
U-443-BLK-0-...-SWD031-...   Unisex                          PHP 850                       U-1313-BLK-0-...-SWD118-...
Unisex                       U-1266-BLK-0-...-SWD027-...     Mara Sleeve                   MADE IN THE PHILIPPINES

(SRP, ITEM, COLOR,           (SRP, ITEM, COLOR,             (COLOR, DEP_DESC,             (DEP_DESC, ITEM+SRP,
 barcode, DEP_DESC)           DEP_DESC, barcode)              barcode, SRP, ITEM)            COLOR, barcode)
```

So `POST /api/extract-pages` (`page_extraction.py`) doesn't rely on a fixed
line offset from the barcode line — instead it uses two anchors that both
regexes find regardless of position, and reads everything else relative to
*them*:

| Field       | How it's read                                                              |
| ----------- | ---------------------------------------------------------------------------- |
| BRD_CODE    | leading segments of the barcode line before the SKU segment, e.g. `U-443-BLK-0` |
| SUP_CODE    | barcode line segment `date_code_segment_index`, e.g. `SWD031`               |
| Item name   | the line immediately after the SRP line (`PHP <amount>`) — true in layouts 1-3 above, even the third where SRP sits near the *end*; falls back to the line immediately *before* SRP for layout 4 (see below) |
| DEP_DESC    | whichever line next to the barcode line (before *or* after) isn't already the SRP/item/color line |
| Color       | first tried as the line right after item name (works for layouts 1-2); when that's out of range, instead the line right *before* whichever of {barcode line, DEP_DESC line} comes first — true in layouts 1-3, since color always immediately precedes that pair |

**Layout 4 — "leading block", no design beyond the barcode and the fields
themselves:** a plain tag with nothing but the field text and the barcode
graphic can print `DEP_DESC` / `ITEM NAME` / `SRP` / `COLOR` as one
consecutive block *before* the barcode line, with item name right *before*
SRP instead of after — and PyMuPDF's text extraction can even run item name
and price together onto one raw line (`"Eiden Sling PHP1,500"`) since
they're visually close together, which would otherwise hide SRP from the
`^PHP`-anchored regex entirely. Handled in two steps:

1. **`tag_parsing.split_merged_price_lines`** — before any anchor runs,
   every line is checked for an SRP-shaped price *embedded* partway through
   it (not just at the start) and split into two: the text before the
   price, and the price itself. Downstream, that's indistinguishable from a
   tag whose price genuinely had its own line — the normal SRP anchor just
   works.
2. With SRP now a clean line of its own: the primary "item = SRP+1" anchor
   lands item name directly on the line right before the barcode, leaving
   no room for a COLOR line in between — which never happens in layouts
   1-3 (there's always at least one field between item name and the
   barcode there). That collision is the signal layout 4 is in play, and
   triggers re-deriving all three from SRP's position instead: item =
   SRP-1, `DEP_DESC` = SRP-2, color = SRP+1.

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

The barcode/SRP-splitting/layout-4 logic is shared with the apparel flow
below via `tag_parsing.py` and `apparel_extraction.parse_apparel_text` — a
fix to how either flow reads a layout benefits both at once.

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
equality). More than one masterlist row can share that shorter, indexed
prefix — apparel is the common case: the masterlist lists one row per SIZE,
with the SIZE-SKU digit as `BRD_CODE`'s own trailing segment (e.g.
`M-1303-CLT-1` .. `M-1303-CLT-6` for SIZE 1..6), so every SIZE variant of one
item collapses onto the same 3-segment prefix. `select_best_match()`
(`barcode_validation.py`) disambiguates by preferring whichever candidate's
own full `BRD_CODE` exactly equals the tag's — the one row this specific tag
actually corresponds to — falling back to the first indexed match only if
none matches exactly. Once the right row is picked, that row's `COLOR` /
`DEP_DESC` / `UPRICE` / `SUP_CODE` are compared — the tag's printed price
(still labeled `SRP`, since that's what's printed on the tag) is checked
against the masterlist's **`UPRICE`** column rather than its own `SRP`
column, since those two can genuinely differ per row (e.g. a bundle price)
and `UPRICE` is what's actually charged (numeric match). `COLOR` / `SUP_CODE`
are a case-insensitive **exact** match, with Unicode ligatures normalized
first so a PDF glyph like "Aﬀogato" still matches masterlist "Affogato", and
typographic quotes folded to plain ASCII first so a tag PDF's "smart"
apostrophe (e.g. "Men's Apparel" as U+2019) still matches a hand-typed
masterlist CSV's plain one ("Men's") — NFKC normalization alone doesn't
cover this, since the two apostrophe characters aren't Unicode compatibility
equivalents of each other, just visually similar (`tag_parsing.normalize_quotes`) —
`ITEM NAME` and `DEP_DESC` are instead a case-insensitive **whole-word
prefix** match either way, since the masterlist sometimes carries a
different length than the tag: tag ITEM NAME "DVL Mini Clutch Sling" vs.
masterlist "DVL Mini Clutch Sling Bag" (the tag's name is a whole-word
prefix of the masterlist's), or tag DEP_DESC "Men's Apparel" vs. masterlist
"Men's" (here it's the *masterlist's* that's the shorter prefix — either
side can be the shorter one, both spellings mean the same department). This
is deliberately *not* plain substring containment: tag "Keanu Tote" must not
match masterlist "Mini Keanu Tote" just because it appears inside it —
that's a different, unrelated product (a Mini variant with its own
BRD_CODE), and a tag whose BRD_CODE points at it instead is exactly the kind
of wrong-code case this check exists to catch.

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
shown in the UI as a persistent history table below the scan panel — capped
to a scrollable height so a long history stays inside the panel instead of
pushing the rest of the page down.

## Apparel hangtag scan

Apparel tags follow the same "one page per variant, line order isn't fixed"
shape as bags (`POST /api/extract-apparel-pages`, `apparel_extraction.py`) —
same barcode-line and SRP-line anchors, same OCR fallback for a page with no
text layer, same filename item-name cross-check — plus one more field
printed on every page: **SIZE** (e.g. `XS`), one page per size/color variant:

```
Men's Apparel                                  <- DEP_DESC
Stuart Shorts                                  <- ITEM NAME
XS                                              <- SIZE
PHP 1,200                                       <- SRP
Khaki                                           <- COLOR
M-1304-KHA-1-040J2600-SWD122-0001398            <- barcode line (BRD_CODE / SUP_CODE / SKU segment)
```

SIZE is deliberately **not** read via a fixed line offset the way the
low-confidence fallback offsets are for bags — there's no barcode-shaped or
`"PHP "`-prefixed pattern to anchor it on the way SRP/the barcode line are,
and bag tags have already shown a fixed offset breaks across real-world
layout variants. Instead a line is recognized as SIZE **by its content**:
it's matched against the labels loaded from
`reference/SWD-Hangtag-Format-SIZE.csv` (`size_code.py`, `SizeCodeStore`) —

1. First, a line that's *entirely* a known label (a line reading just `XS`).
2. If none is found, a standalone label inside any other field's line
   (word-boundary match, so `S` doesn't fire on part of another word) —
   covers a layout where a SIZE badge shares a line with, say, the item name.

Whichever line SIZE claims is excluded before the item-name/color anchors
run, so it doesn't shift their "N lines after SRP" offsets the way an
unaccounted-for extra field otherwise would.

This also covers an apparel tag with no `SIZE` field at all (some items are
genuinely sizeless, e.g. a bag-shaped item run through this flow because it
otherwise fits the same shape) — `SizeCodeStore` finds nothing, `size` stays
`None`, and `apparel_validation.py` treats a masterlist `SIZE` of `"0"` (or
blank) — this POS's way of marking "not applicable" — as a match for that,
rather than flagging a size the tag was never going to print.

Item name sitting *before* SRP instead of after (rather than a bag-specific
quirk) is now handled the same way as the bag flow's layout 4 above — see
**"Leading block", no design beyond the barcode and the fields themselves**
there; the anchor logic is shared via `apparel_extraction.parse_apparel_text`.

### SIZE vs. the POS masterlist

The masterlist's own `SIZE` column holds the **SIZE-SKU code** (e.g. `1`),
not the label printed on the tag (`XS`) — same reference CSV, read via
`SIZE-SKU` → `SIZE` this time instead of `SIZE` → `SIZE-SKU`. So
`apparel_validation.py` converts the tag's label to its SKU first and
compares that against the masterlist's `SIZE` column; as a fallback (in case
a particular masterlist row was entered with the label itself rather than
the code), the raw label is also compared directly. Like `COLOR` / `DEP_DESC`
/ `SRP` / `SUP_CODE`, a `SIZE` mismatch is blamed only on its own cell
(`size_match`) — it doesn't affect `brand_code_matched`.

**Flexible about bag vs. apparel, per matched row — not per upload panel or
scan flow:** bags and apparel share this one masterlist, and BRD_CODE
already located the single correct row for this exact tag, so whether SIZE
even applies is read straight off *that row's own* `SIZE` column. A real
SIZE-SKU code (`1`..`6`) means this BRD_CODE is an apparel item and SIZE is
checked for real — a wrong size still fails. `"0"` (or blank) is this POS's
way of marking "not applicable": this BRD_CODE is actually a **bag**, which
never carries a SIZE at all, so `size_match` is satisfied automatically
rather than flagging a size the tag was never going to print — regardless
of whether anything happened to be typed into the SIZE line or not. That's
what lets a bag barcode scanned live (or a bag tag run through the apparel
PDF upload by mistake — same masterlist, same BRD_CODE lookup either way)
check out cleanly through this same apparel-shaped validation path, with no
need to know ahead of time which family a given code belongs to.

That same flexibility also covers extraction's own "no SIZE line found"
warning (`apparel_extraction.SIZE_NOT_FOUND_WARNING`) — accurate for a real
apparel item genuinely missing its size, but misleading for a bag, which is
never going to have a SIZE line to find in the first place; seeing it would
read as "still checking for size" even though `size_match` is already
correctly `True`. Once the masterlist match confirms SIZE doesn't apply
(`apparel_validation.is_size_applicable`), `drop_size_warning_if_not_applicable`
strips just that one warning from the row before it's returned or stored —
every other warning (missing item name, missing price, etc.) is left alone,
and the warning stays for a real apparel item that's actually missing its
size.

This is also exactly the field that makes apparel's BRD_CODE lookup pick a
specific row rather than just the first match under the shared prefix — see
**POS masterlist validation** above (`select_best_match()`): without it,
every SIZE variant of an item would validate against a single masterlist
row's `SIZE` value instead of its own.

Results are persisted to `backend/data/apparel_page_extractions.csv`, whose
first six columns are exactly `DEP_DESC | SRP | ITEM NAME | SIZE | COLOR |
BRD_CODE`; the rest carry traceability, same shape as the bag CSV.
`GET /api/apparel-page-extractions` lists everything stored so far (newest
first), shown in the UI as its own persistent, scrollable history table.

## Live apparel barcode check

For checking a single physical hangtag on the spot — no PDF, no filename —
the **Barcode Scanner** page (`/scanner`, its own top-level button on the
home page — see **Frontend pages** below) has:

1. A **camera barcode scanner**: click "Scan barcode with camera" to open
   the browser's camera (via [`@zxing/browser`](https://github.com/zxing-js/browser),
   loaded on demand so it never weighs down the initial page load); once a
   barcode-shaped code is in frame it's decoded automatically, filled into an
   editable text field, and the camera stops itself. No camera, or scanning
   fails to pick it up? Type the barcode line into that field directly —
   it's a plain text input, not a read-only scan result.
2. A **text box below it** for the rest of what's printed on the tag —
   DEP_DESC / SRP / ITEM NAME / SIZE / COLOR, one line each, typed or pasted
   in whatever order they're printed (same "line order isn't fixed" tolerance
   as the PDF flow) — **auto-filled** as soon as the barcode resolves to a
   POS masterlist entry (see below), so checking a tag starts from what the
   masterlist already has on file rather than an empty box.

### Auto-fill from the POS masterlist

The barcode alone is usually enough to locate the item in the masterlist —
that's the same BRD_CODE lookup the check itself does. So as soon as a
barcode is scanned by the camera (or, for one typed by hand, via the "Fill
in from masterlist" button next to the field), `GET /api/apparel-masterlist-lookup`
(`live_apparel_scan.lookup_apparel_masterlist`) runs that lookup ahead of
time and, if it finds a row, fills the text box with its known DEP_DESC /
SIZE / SRP / ITEM NAME / COLOR (`suggested_text_from_match`) — formatted in
an order (DEP_DESC, SIZE, SRP, ITEM NAME, COLOR) chosen to reliably parse
itself back correctly once "Check tag" combines it with the barcode again,
rather than needing any layout-specific fallback. A masterlist SIZE of
`"0"`/blank (this POS's "not applicable" convention) omits the SIZE line
entirely, matching how a genuinely sizeless item's tag prints.

This is a starting point, not the final answer — **the whole point of the
check is comparing the tag's actual print against the masterlist**, so the
user reviews the auto-filled text against the physical tag in hand and
corrects whatever's actually different (a wrong price, a color that doesn't
match, a typo) before clicking "Check tag". If the barcode doesn't resolve
to anything in the masterlist yet, the text box is left alone and a note
says so — the tag's text still needs typing in by hand in that case, same
as before this existed.

`POST /api/scan-apparel-barcode` (`live_apparel_scan.py`) puts the scanned
barcode line ahead of the pasted text and parses the combined block with the
exact same line-anchored parser the apparel PDF flow uses
(`apparel_extraction.parse_apparel_text` — it already just takes a block of
text, not a PDF page, so nothing had to be duplicated), then validates the
result against the POS masterlist the same way
(`apparel_validation.validate_apparel_page_row`). There's no filename here,
so the filename date-code cross-check is skipped rather than failed.

Unlike the PDF flow — which has to *discover* which of several ambiguous
lines on the page is the barcode line, by checking each one against
`full_line_re()`'s strict shape (at least 6 hyphen-separated segments) —
a scanned/typed barcode is unambiguous: it's already in its own field, so
`parse_apparel_text`'s `known_barcode_idx` parameter tells it to trust that
line directly instead of re-deriving it via the same regex. That matters in
practice: the barcode *symbol* on a tag doesn't necessarily encode every
segment of the human-readable line printed under it (it may stop short of
the trailing SKU/SUP_CODE/serial segments), and requiring the full shape
would make a real scan that reads fewer segments fail to find *anything* in
the POS masterlist — including a perfectly usable partial BRD_CODE.
`leading_segments`/`segment` already degrade to `None` for whichever
trailing segments a shorter scan doesn't have (surfaced as blank cells and
warnings, e.g. "Could not read barcode segment 6 (SUP_CODE)"), and the
masterlist lookup itself only needs `HT_BRAND_CODE_SEGMENT_COUNT` (default
3) segments to find the row — so even a 3-4 segment scan still locates it,
same as a bag or apparel PDF scan reliably does.

For that same reason, **SUP_CODE isn't checked at all for this flow** —
`validate_apparel_page_row(..., check_sup_code=False)`, passed only from
`POST /api/scan-apparel-barcode`. SUP_CODE is barcode-line segment
`HT_DATE_CODE_SEGMENT_INDEX` (default 6), one of the trailing segments a
real camera scan may not have read at all; flagging it as a "mismatch"
would really just be blaming the tag for a segment the scan never had a
chance to see. The PDF upload flows always have the tag's complete printed
line, so they keep checking it for real (`check_sup_code` defaults to
`True`) — this is opt-out per call site, not a global relaxation.

The result is persisted to its own `backend/data/live_apparel_scans.csv` /
`GET /api/live-apparel-scans`, shown in the UI as its own "Scanned hangtag
barcode history" table right below the live-scan panel — kept separate from
the apparel PDF upload history (`apparel_page_extractions.csv`), same
principle as bags vs. apparel above: each capture method gets its own
history so they never mix, even though both write the same
`ApparelPageRow`/`ApparelPageValidationResult` shape via the same
`ApparelPageRowRepository` class, just pointed at a different file.

## AI second-opinion review

The deterministic masterlist check above is authoritative for pass/fail —
this never changes that verdict. It adds one more thing on top: every row
that fails, on **any** of the three pages, gets a short plain-English
diagnosis from Claude of *why* it likely failed — shown as that row's
**Reasoning** column, in every results table (the immediate scan/check
result and the persistent history, on Bags, Apparel, and Barcode Scanner
alike) — always **blank for a passed row**.

`ai_review.py`'s `review_rows()` runs after validation, once per batch (all
the failed pages in one PDF upload, or the single row from a live scan), and
only for rows where `all_checks_passed` is `False` — a passed row never
triggers an API call at all. For each one it hands Claude:

- which tag family (bag / apparel / live-scan) and how the row was captured
  (`text-layer` / `ocr` / `live-scan`)
- what was scanned off the tag (`DEP_DESC` / `SRP` / `ITEM NAME` / `SIZE` /
  `COLOR` / `BRD_CODE` / `SUP_CODE`)
- the matching POS masterlist row's own fields — **only** the ones the
  checker actually compares against (`barcode_validation.masterlist_public_fields`),
  never the full masterlist row; `UCOST` and every other internal-only
  column are deliberately left out of the prompt
- the specific mismatches the deterministic check already found (`issues`)
  and any extraction warnings (e.g. "Could not read the item name line")

...and asks for 1-2 plain-English sentences naming the specific field(s)
responsible — a genuine data/printing mismatch, a likely OCR-or-camera-scan
misread of one field, or the wrong tag on the wrong item — not just the raw
values read back. That text becomes `ApparelPageValidationResult.reasoning`
/ `PageValidationResult.reasoning`, persisted as each CSV's `reasoning`
column and returned in every API response above. Each repository's own
header-migration logic (`page_storage.py` / `apparel_page_storage.py`)
adds that column to an existing CSV automatically the first time the
backend starts after upgrading — no manual migration step needed.

**Entirely best-effort, never a hard dependency.** With `HT_AI_REVIEW_ENABLED=false`,
no `ANTHROPIC_API_KEY` configured, the `anthropic` package not installed, or
the API call itself failing for any reason (rate limit, network, etc.),
`review_failure()` just returns `None` and logs a one-time warning — the
Reasoning column stays blank, and nothing else about a scan is affected. A
batch upload reviews its failed pages concurrently
(`HT_AI_REVIEW_MAX_CONCURRENCY`, default 4) rather than one at a time.

Configuration — all optional, `backend/.env.example` has the full list:

| Variable | Default | Purpose |
| -------- | ------- | ------- |
| `ANTHROPIC_API_KEY` | unset | Standard Anthropic SDK credential (not an `HT_` setting) — unset means the Reasoning column stays blank |
| `HT_AI_REVIEW_ENABLED` | `true` | Turn AI review off outright without touching the API key |
| `HT_AI_MODEL` | `claude-opus-5` | Which Claude model reviews failed rows |
| `HT_AI_REVIEW_MAX_CONCURRENCY` | `4` | Failed rows reviewed concurrently per batch |

Put `ANTHROPIC_API_KEY` in `backend/.env` alongside the `HT_` settings and it
just works — `config.py` calls `load_dotenv(".env")` on startup, which
exports *every* variable in the file into the real process environment
(not just the `HT_`-prefixed ones `Settings` itself reads), so the
`anthropic` SDK's own environment-based credential lookup finds it. That
explicit `load_dotenv()` call matters: `pydantic-settings`' own `env_file`
support (what actually reads `HT_DPI` etc. out of `.env`) only feeds values
into *that class's own* fields — it never touches `os.environ` as a side
effect, so a key sitting in `.env` with no other wiring stays invisible to
anything that isn't a declared `Settings` field. In a container or on a
host where `ANTHROPIC_API_KEY` is already set directly in the environment
(Docker `-e`, systemd `Environment=`, a platform's own env var UI), no
`.env` file is needed at all — `load_dotenv()` never overrides a variable
that's already set.

## API

Every `POST` below that produces a validated row runs the AI second-opinion
review (previous section) on whichever rows failed, before storing or
returning them — folded into each row's `validation.reasoning`.

| Method | Path                          | Purpose                                          |
| ------ | ----------------------------- | ------------------------------------------------- |
| POST   | `/api/extract-pages`          | Upload a multi-page bag PDF → scan every page, validate, store |
| GET    | `/api/page-extractions`       | List stored bag scan results (newest first)      |
| POST   | `/api/extract-apparel-pages`  | Upload a multi-page apparel PDF → scan every page (incl. SIZE), validate, store |
| GET    | `/api/apparel-page-extractions` | List stored apparel scan results (newest first) |
| POST   | `/api/scan-apparel-barcode`   | Live single-tag check: camera-scanned barcode + pasted tag text → validate, store |
| GET    | `/api/live-apparel-scans`     | List stored live-scan results (newest first)     |
| GET    | `/api/apparel-masterlist-lookup` | Look up a scanned barcode alone in the POS masterlist → suggested tag text |
| GET    | `/api/masterlist`             | POS masterlist status (brand codes loaded)       |
| POST   | `/api/masterlist/reload`      | Re-scan the POS masterlist CSV and the quarter/month/year/SIZE reference CSVs |
| GET    | `/api/health`                 | Liveness probe                                   |

## Tuning

Everything is configurable via env vars (prefix `HT_`) — see
`backend/.env.example`. The most useful:

- `HT_DPI` — render resolution for the OCR fallback; raise to 400 for tiny type.
- `HT_POS_MASTERLIST_CSV` — path to the BRD_CODE lookup file (default
  `backend/data/pos-masterlist-data-tracker.csv`). Can also be an
  `http(s)://` URL, re-fetched on every `POST /api/masterlist/reload` (or a
  restart) instead of read from disk — e.g. a Google Sheet published as CSV
  (File > Share > Publish to web > pick the tab > CSV). That dialog defaults
  to an HTML link ending in `/pubhtml`; swap that suffix for
  `/pub?output=csv` (or re-pick "Comma-separated values (.csv)" in the
  dialog) to get the CSV link this setting needs.
- `HT_BRD_CODE_COLUMNS` / `HT_UPRICE_COLUMNS` / `HT_DEPARTMENT_COLUMNS` /
  `HT_COLOR_COLUMNS` / `HT_ITEM_NAME_COLUMNS` / `HT_SUP_CODE_COLUMNS` /
  `HT_SIZE_COLUMNS` — masterlist column names accepted for each looked-up
  field (first hit wins); `HT_SIZE_COLUMNS` is apparel-only (default
  `["SIZE"]`), holding the SIZE-SKU code, not the label — see **Apparel
  hangtag scan**.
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
- `HT_AI_REVIEW_ENABLED` / `HT_AI_MODEL` / `HT_AI_REVIEW_MAX_CONCURRENCY` —
  the AI-written Reasoning column; see **AI second-opinion review** above.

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
first place. Add `ANTHROPIC_API_KEY` here too if you want the AI-written
Reasoning column (see **AI second-opinion review**) — it's optional, and
everything else works the same without it.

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
`page_extractions.csv`, `apparel_page_extractions.csv`, `live_apparel_scans.csv`,
and the reference CSVs live) —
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
**`backend/data/page_extractions.csv`, `backend/data/apparel_page_extractions.csv`,
and `backend/data/live_apparel_scans.csv` — the actual scan histories — do
not survive a redeploy.** Every `git push` (with `deploy_on_push: true`)
silently resets all three to empty.

That's acceptable for evaluating the app or low-stakes use, but not for
anything you need a durable audit trail from. Before relying on this in
production, do one of:

- **Export before every deploy**: `GET /api/page-extractions`,
  `GET /api/apparel-page-extractions`, and `GET /api/live-apparel-scans`
  return everything currently stored — script a pull of all three into your
  own storage as part of your deploy process.
- **Migrate to a database**: attach a
  [DigitalOcean Managed Database](https://docs.digitalocean.com/products/app-platform/how-to/store-data/)
  (Postgres) as a `databases` entry in `.do/app.yaml` and swap
  `page_storage.py`'s `PageRowRepository` and `apparel_page_storage.py`'s
  `ApparelPageRowRepository` for database-backed implementations — same
  shape as the swap described for the old single-tag flow's storage layer,
  just not built yet for these. Ask if you want this done.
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

# New Method for checking other details — ✅ implemented, see **Bag hangtag
# scan** above (`backend/app/page_extraction.py` / `page_validation.py` /
# `page_storage.py`, `POST /api/extract-pages`)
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

# Apparel hangtag checker — ✅ implemented, see **Apparel hangtag scan** above
# (`backend/app/apparel_extraction.py` / `apparel_validation.py` /
# `apparel_page_storage.py` / `size_code.py`, `POST /api/extract-apparel-pages`)
- Same functionality as the bag checker above, plus a SIZE field:
#1 DEP_DESC  (ex. Men's Apparel)
#2 SRP (ex. PHP 1,200)
#3 ITEM NAME (ex. Stuart Shorts)
#4 SIZE - reference is in reference/SWD-Hangtag-Format-SIZE.csv
#5 COLOR
#6 BRD_CODE (ex. U-443-BLK-0)
- The resulting CSV should be
DEP_DESC | SRP | ITEM NAME | SIZE | COLOR | BRD_CODE
Men's Apparel | 1,200 | Stuart Shorts | XS | Khaki | M-1304-KHA-1
- Own upload panel, history table, and CSV — kept separate from the bag flow
  so the two tag shapes never mix.
