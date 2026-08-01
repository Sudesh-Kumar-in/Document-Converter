# Telegram File Bot

A production-ready Telegram bot built with **Python 3.12** and **aiogram 3.x**.
Handles file uploads (documents, photos, videos, audio, voice, animations,
stickers, video notes), detects file type, stores files in temporary
local storage with metadata recorded in SQLite, and converts between
common document/image formats via inline keyboard.

## Features

- Async architecture (aiogram 3.x, aiosqlite)
- SQLite database with a minimal migration-free schema
- Routers split by feature (start, file upload, my files, fallback)
- Outer middlewares: request logging, DB injection + user upsert
- Inline keyboards (main menu, file actions)
- File upload handling with type detection and size limits
- **Image ↔ PDF conversion**: JPG, JPEG, PNG, WEBP, BMP, TIFF ↔ PDF, triggered automatically via inline keyboard after upload
- **PDF ↔ DOCX conversion**: multi-page aware, via inline keyboard after upload
- **DOCX ↔ image conversion**: DOCX → PNG/JPG (multi-page aware) and PNG/JPG → DOCX
- **Spreadsheet ↔ PDF conversion**: XLS, XLSX, ODS, CSV → PDF, and PDF → any of those (table extraction)
- **PDF Tools**: merge, split, rotate, compress, password protect, unlock, extract images, extract text — all via a "PDF Tools" menu on any PDF upload
- Temporary storage manager with cleanup of stale files
- Centralized config via environment variables (pydantic-settings)
- Rotating file + console logging
- Global error handler
- Docker + docker-compose support, deployable to Railway out of the box

## Project structure

```
telegram-bot/
├── app/
│   ├── main.py                     # Entrypoint: wiring + polling
│   ├── core/
│   │   ├── config.py                # Settings (env vars)
│   │   └── logging_config.py        # Logging setup
│   ├── db/
│   │   └── database.py              # SQLite access layer
│   ├── bot/
│   │   ├── error_handler.py         # Global error router
│   │   ├── handlers/
│   │   │   ├── start.py             # /start, /help, main menu
│   │   │   ├── file_upload.py       # File upload handling
│   │   │   ├── conversion.py        # Image/PDF/DOCX/spreadsheet/document conversion callbacks
│   │   │   ├── ocr.py               # OCR language selection + run
│   │   │   ├── pdf_tools.py         # Merge/split/rotate/compress/protect/unlock/extract
│   │   │   ├── my_files.py          # List/delete/inspect files
│   │   │   └── fallback.py          # Catch-all handler
│   │   ├── keyboards/
│   │   │   ├── main_menu.py
│   │   │   ├── file_actions.py
│   │   │   ├── conversion.py        # Image/PDF/DOCX/spreadsheet/document format choice buttons
│   │   │   ├── ocr.py               # OCR language choice buttons
│   │   │   └── pdf_tools.py         # PDF Tools menu buttons
│   │   ├── states/
│   │   │   └── pdf_tools_states.py  # FSM states for merge/split/password flows
│   │   ├── middlewares/
│   │   │   ├── logging_middleware.py
│   │   │   ├── database_middleware.py
│   │   │   └── setup.py
│   │   └── routers/
│   │       └── root_router.py       # Aggregates all routers
│   └── utils/
│       ├── file_detection.py        # File type classification
│       ├── converter.py             # Image/PDF/DOCX/spreadsheet conversion (Pillow + PyMuPDF + pdf2docx + openpyxl + LibreOffice)
│       ├── document_converter.py    # DOC/DOCX/ODT/RTF/TXT/MD/HTML/PDF conversion (LibreOffice + pandoc)
│       ├── ocr.py                   # OCR via ocrmypdf (English/Hindi/Urdu/Arabic)
│       ├── pdf_tools.py             # Merge/split/rotate/compress/protect/unlock/extract (PyMuPDF)
│       ├── temp_storage.py          # Download + temp file management
│       └── formatting.py            # Display helpers
├── storage/
│   └── tmp/                         # Downloaded files (gitignored)
├── logs/                            # Log files (gitignored)
├── .env.example
├── .gitignore
├── .dockerignore
├── Dockerfile
├── docker-entrypoint.sh            # Fixes volume ownership, then drops to non-root user
├── docker-compose.yml
├── railway.json                    # Railway deployment config (Dockerfile builder, restart policy)
├── requirements.txt
└── README.md
```

## Setup

### 1. Get a bot token

Create a bot with [@BotFather](https://t.me/BotFather) on Telegram and copy
the token it gives you.

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set at minimum:

```
BOT_TOKEN=your:token-here
```

Other variables (`ADMIN_IDS`, `MAX_FILE_SIZE_MB`, `LOG_LEVEL`, etc.) have
sensible defaults — see `.env.example` for the full list.

### 3. Run locally

```bash
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

The database and temp storage folders are created automatically on
startup.

### 4. Run with Docker

```bash
docker compose up --build -d
```

Logs and the SQLite database persist to `./storage` and `./logs` via
bind mounts.

To stop:

```bash
docker compose down
```

## Deploying to Railway

This bot runs as a background worker (long polling — no HTTP port to
expose), which Railway supports natively via its Dockerfile builder.
`railway.json` in the repo root already configures this; no dashboard
build/start command setup is required.

### 1. Push the project to GitHub

```bash
git init                          # if not already a git repo
git add .
git commit -m "Prepare for Railway deployment"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

Make sure `.env` is **not** committed (it's already in `.gitignore`) —
secrets belong in Railway's environment variables, not in the repo.

### 2. Deploy on Railway

1. Go to [railway.app](https://railway.app) and sign in.
2. **New Project → Deploy from GitHub repo** → select the repo you just pushed.
3. Railway detects `railway.json` and `Dockerfile` automatically and
   builds using Docker — no manual build/start command entry needed.
4. Open the new service → **Variables** tab → add at minimum:
   ```
   BOT_TOKEN=your:token-here
   ```
   See [Required environment variables](#required-environment-variables)
   below for the full list and defaults.
5. **Add a Volume** (Service → **Settings** → **Volumes** → **New Volume**):
   - Mount path: `/app/storage`
   - This is what makes the SQLite database and downloaded files
     survive redeploys and restarts. Railway's filesystem is otherwise
     **ephemeral** — without a volume, `storage/bot.db` and everything
     under `storage/tmp` are wiped on every redeploy.
   - The Dockerfile's entrypoint (`docker-entrypoint.sh`) automatically
     fixes the volume's ownership for the container's non-root user on
     every start, so no manual `chown` or extra configuration is needed
     here — attach the volume and it works.
6. Deploy. Railway builds the image (the LibreOffice/Tesseract/pandoc
   system packages make the first build take several minutes — this is
   normal) and starts the bot with polling.
7. Check the **Deployments → Logs** tab for a line like
   `Bot started as @your_bot_username (id=...)` to confirm it's running.

### Required environment variables

| Variable | Required? | Default | Notes |
|---|---|---|---|
| `BOT_TOKEN` | **Yes** | *(none)* | From [@BotFather](https://t.me/BotFather). The bot fails to start without this. |
| `ADMIN_IDS` | No | *(empty)* | Comma-separated Telegram user IDs treated as admins. |
| `DATABASE_PATH` | No | `storage/bot.db` | Keep this under the Railway Volume's mount path (`/app/storage`) so it persists. |
| `TMP_STORAGE_PATH` | No | `storage/tmp` | Same — keep under the mounted volume. |
| `MAX_FILE_SIZE_MB` | No | `20` | Max upload size accepted from users. |
| `LOG_LEVEL` | No | `INFO` | Set to `DEBUG` temporarily if troubleshooting. |
| `LOG_PATH` | No | `logs/bot.log` | Not on the volume by default — Railway's own log viewer is generally more useful than the file for a hosted deployment. |
| `ENVIRONMENT` | No | `development` | Set to `production` on Railway. |

Railway does **not** need a `PORT` variable for this service — the bot
has no HTTP server, so nothing needs to bind to a port, and no
healthcheck path should be configured in Railway's service settings.

### Start command

Railway runs the container's Docker `CMD`, which is already:

```
python -m app.main
```

`railway.json` also declares this explicitly under `deploy.startCommand`
so it's visible/overridable from the dashboard without editing the
Dockerfile, but the two stay in sync — no separate configuration step
needed.

### Automatic restarts

`railway.json` sets:

```json
"restartPolicyType": "ON_FAILURE",
"restartPolicyMaxRetries": 10
```

so Railway restarts the bot automatically if the process crashes or
exits non-zero, up to 10 attempts before giving up. Combined with
`numReplicas: 1` (also set in `railway.json`), this keeps exactly one
instance polling at all times — see the troubleshooting note below on
why a second instance would break the bot.

### Troubleshooting

- **`Conflict: terminated by other getUpdates request` in the logs**:
  Telegram allows only **one** active long-polling connection per bot
  token. This happens if you accidentally run two instances of the bot
  at once — for example, a local `python -m app.main` still running
  while Railway also has it deployed, or Railway briefly running both
  the old and new deployment during a redeploy (normal and
  self-resolving), or `numReplicas` in `railway.json`/the dashboard
  set above `1` (don't do this for a polling bot). Stop the duplicate
  instance and the error clears on its own.
- **Bot starts but the database/uploaded files disappear after a redeploy**:
  No volume is attached, or `DATABASE_PATH`/`TMP_STORAGE_PATH` point
  outside the volume's mount path. Attach a volume at `/app/storage`
  (see step 5 above) and make sure both paths stay under `storage/`.
- **`Permission denied` writing to `storage/` right after attaching a volume**:
  Shouldn't happen with the provided `Dockerfile`/`docker-entrypoint.sh`
  (it `chown`s the volume to the app's user on every container start),
  but if you've modified the entrypoint or Dockerfile's user setup,
  this is the classic cause — Railway (like Docker generally) always
  mounts new volumes owned by root.
- **Build fails or times out**: The first build installs LibreOffice,
  Tesseract (with 3 extra language packs), pandoc, and Ghostscript,
  which is a genuinely large `apt-get install` — several minutes is
  normal, especially on the first build before Railway's layer cache is
  warm. Subsequent builds that don't touch `Dockerfile` or
  `requirements.txt` reuse cached layers and are much faster.
- **`BOT_TOKEN is missing or malformed` on startup**: The `BOT_TOKEN`
  variable isn't set on the Railway service, or doesn't contain a colon
  (the format is `<numbers>:<letters>`, as issued by BotFather) — check
  the Variables tab for typos or accidental quotes around the value.
- **Bot responds locally but not on Railway**: Usually one of the two
  conflict scenarios above (local instance still running), or the
  Railway deployment crashed on startup — check **Deployments → Logs**
  for the actual error rather than assuming it's a Telegram-side issue.

## Configuration reference

| Variable            | Default            | Description                                  |
|---------------------|---------------------|-----------------------------------------------|
| `BOT_TOKEN`          | *(required)*        | Telegram bot token from BotFather              |
| `ADMIN_IDS`          | *(empty)*           | Comma-separated Telegram user IDs treated as admins |
| `DATABASE_PATH`      | `storage/bot.db`    | SQLite database file path                      |
| `TMP_STORAGE_PATH`   | `storage/tmp`       | Directory for downloaded files                 |
| `MAX_FILE_SIZE_MB`   | `20`                | Max file size accepted for upload              |
| `LOG_LEVEL`          | `INFO`              | Logging level                                  |
| `LOG_PATH`           | `logs/bot.log`      | Log file path (rotates at 5 MB, 5 backups)     |
| `ENVIRONMENT`        | `development`       | `development` or `production`                  |

## How file upload works

1. User sends a document/photo/video/audio/voice/animation/sticker/video note.
2. `file_upload.py` detects the type via `utils/file_detection.py`.
3. The file is downloaded to `TMP_STORAGE_PATH` via `utils/temp_storage.py`,
   with a size check against `MAX_FILE_SIZE_MB`.
4. Metadata (type, size, mime, local path) is saved to the `uploaded_files`
   table in SQLite.
5. User gets a confirmation message with inline buttons:
   - Convertible image (JPG/JPEG/PNG/WEBP/BMP/TIFF, sent as photo or document) → "Convert to PDF" button; PNG/JPG additionally get "Convert to DOCX"
   - PDF → row of target image format buttons (JPG/PNG/WEBP/BMP/TIFF), "Convert to DOCX", and a row of spreadsheet target formats (XLSX/XLS/ODS/CSV)
   - DOCX → "Convert to PDF" button plus PNG/JPG image export buttons
   - XLS/XLSX/ODS/CSV → "Convert to PDF" button
   - Anything else → standard details/delete buttons

## Image ↔ PDF conversion

- Supported formats: **JPG, JPEG, PNG, WEBP, BMP, TIFF ↔ PDF**.
- Detection is automatic: `utils/file_detection.py` flags any uploaded file
  as a convertible image or a PDF based on file extension and/or MIME type
  (covers both `photo` uploads and `document` uploads).
- Conversion runs in `utils/converter.py` using **Pillow** (image encode/decode)
  and **PyMuPDF** (`fitz`, for fast PDF rendering with no system dependencies
  like poppler/ghostscript required).
- All conversion work is offloaded to a worker thread via `asyncio.to_thread`,
  so the event loop keeps serving other users while a conversion runs —
  this is the main speed optimization, alongside PyMuPDF's native rendering
  speed and a moderate 150 DPI default for PDF→image (adjustable via
  `PDF_RENDER_DPI` in `converter.py`).
- Multi-page PDFs converted to images produce one file per page, sent as a
  sequence of documents.
- Converted output files are deleted from temp storage immediately after
  being sent to the user.

## PDF ↔ DOCX conversion

- **PDF → DOCX**: uses [`pdf2docx`](https://github.com/ArtifexSoftware/pdf2docx)
  (built on PyMuPDF + python-docx), which reconstructs text, tables, and
  layout page-by-page into an editable Word document. All pages are
  converted by default; multi-page PDFs (>3 pages) use pdf2docx's built-in
  multiprocessing to parallelize page conversion across CPU cores for speed.
- **DOCX → PDF**: uses headless **LibreOffice** (`soffice --headless
  --convert-to pdf`) run as a subprocess. No pure-Python library renders
  Word styles/layout with real fidelity, so this is the fastest path that
  still produces a faithful, production-quality PDF. Each conversion runs
  with an isolated LibreOffice user profile directory to avoid lock
  contention when multiple users convert concurrently, and is subject to a
  timeout (`LIBREOFFICE_TIMEOUT_SECONDS` in `converter.py`, default 120s).
- Requires `libreoffice-writer` + `libreoffice-core` in the runtime
  environment — already included in the provided `Dockerfile`. If running
  outside Docker, install LibreOffice locally (e.g. `apt install
  libreoffice-writer` on Debian/Ubuntu) or DOCX → PDF conversion will
  return a clear error instead of crashing.
- Both directions run off the event loop (`asyncio.to_thread` for
  pdf2docx, `asyncio.create_subprocess_exec` for LibreOffice), so
  conversions never block the bot from handling other users.

## DOCX ↔ image (PNG/JPG) conversion

- **DOCX → PNG/JPG**: composed from the two pipelines above — DOCX is first
  rendered to a PDF via headless LibreOffice (the most faithful available
  renderer for Word layout), then each PDF page is rasterized to an image
  via PyMuPDF. This reuses existing, already-optimized code paths rather
  than adding a third rendering engine. Multi-page DOCX files produce one
  image per page, sent as a sequence of documents, matching the PDF → image
  behavior. The intermediate PDF is deleted immediately after conversion.
- **PNG/JPG → DOCX**: uses `python-docx` to create a new Word document with
  the image embedded as a single inline picture, scaled to fit a standard
  6.5" usable page width (8.5" page minus 1" margins) while preserving
  aspect ratio, and never upscaled beyond the image's native resolution.
  Only PNG and JPG are offered for this direction (not WEBP/BMP/TIFF), per
  the requested scope — see `is_docx_convertible_image` in
  `utils/file_detection.py` if broader format support is needed later.
- Both directions run off the event loop, following the same
  `asyncio.to_thread` / subprocess pattern as the other conversions.

## Spreadsheet (XLS/XLSX/ODS/CSV) ↔ PDF conversion

- **XLS/XLSX/ODS/CSV → PDF**: uses headless **LibreOffice Calc**
  (`soffice --headless --convert-to pdf`), the same subprocess pipeline
  used for DOCX → PDF. LibreOffice reproduces the sheet's actual print
  layout — page breaks, print area, column widths, number formatting —
  which no pure-Python library can replicate, so this is the fastest
  path that still preserves formatting faithfully.
- **PDF → XLS/XLSX/ODS/CSV**: PDFs have no cell/formula structure, so
  there's no spreadsheet "formatting" to recover — this extracts the
  underlying tabular *data* instead, automatically, with no manual
  table-region selection required. Every page is scanned with PyMuPDF's
  built-in `page.find_tables()` (no extra dependency; ships with
  PyMuPDF, which is already required), and each detected table is
  named `Page1`, `Page2_T2` (second table on page 2), etc. Handling then
  splits by target format:
  - **XLSX**: all detected tables go into a single workbook, one
    worksheet per table, via `openpyxl`.
  - **XLS/ODS**: same as XLSX, then that workbook is converted to the
    final format via the LibreOffice pipeline used elsewhere; the
    intermediate `.xlsx` is deleted afterward.
  - **CSV**: written *directly* via Python's stdlib `csv` module rather
    than routed through LibreOffice. Headless LibreOffice's `--convert-to
    csv` only ever exports a workbook's first sheet, which would
    silently drop every table after the first on a multi-page PDF — so
    each detected table is written to its own `.csv` file instead, and
    multiple files are sent as a batch (matching how multi-page PDF →
    image conversion already behaves).
  
  PDFs with no detectable tables return a clear error rather than an
  empty file.
- Requires `libreoffice-calc` + `libreoffice-core` in the runtime
  environment for the XLS/ODS/PDF-export paths — already included in the
  provided `Dockerfile` alongside `libreoffice-writer`. The CSV export
  path has no LibreOffice dependency. If running outside Docker, install
  LibreOffice locally or the LibreOffice-backed conversions will return
  a clear error instead of crashing.
- Both directions run off the event loop (`asyncio.to_thread` for table
  extraction and CSV/XLSX writing, `asyncio.create_subprocess_exec` for
  LibreOffice-backed paths).

## PDF Tools

Every PDF upload gets a "🛠️ PDF Tools" button (alongside its conversion
options) leading to a menu with eight operations, all built on
**PyMuPDF** — no new dependency was needed for any of them:

- **Merge**: send additional PDFs after tapping "Merge with more PDFs";
  tap "Done" to combine them, in the order sent, into one file.
- **Split**: either one PDF per page, or a custom 1-indexed page-range
  spec like `1-3,5,7-9` (each range becomes its own output file).
- **Rotate**: 90°/180°/270°, applied to every page.
- **Compress**: two modes —
  - *Safe (lossless)*: garbage-collects unused objects and
    deflate-compresses streams (`garbage=4, deflate=True, clean=True,
    use_objstms=True`). Always safe, works on any PDF.
  - *Smaller (aggressive)*: additionally downsamples and re-encodes
    embedded images as JPEG above a size threshold. Meaningfully
    smaller for image-heavy PDFs, at some image quality cost. Uses
    `Pixmap.shrink()` for resizing rather than PyMuPDF's Pixmap-resize
    constructor, which has had breaking signature changes across
    versions — `shrink()` is the documented, stable API for this. Any
    single image that can't be safely re-encoded is left untouched
    rather than failing the whole document.
- **Password protect**: AES-256 encryption via a password sent in a
  follow-up message (the bot reminds you to delete that message
  afterward, since Telegram chat history isn't secure long-term
  storage for passwords).
- **Unlock**: removes password protection given the correct password.
- **Extract images**: every embedded image, deduplicated by internal
  PDF object reference so an image reused across pages is only
  extracted once, saved in its original embedded format.
- **Extract text**: all pages' text into a single `.txt` file, with
  `--- Page N ---` separators.

Password protect, unlock, and custom split use a short-lived FSM state
(`app/bot/states/pdf_tools_states.py`, aiogram's built-in in-memory
storage — no extra setup required) to collect the follow-up text input.
Merge uses the same mechanism to collect multiple files before
combining them. All PDF tool operations reject password-protected
input PDFs with a clear message (except Unlock itself), since none of
them can safely operate on an encrypted document without the password.

## Commands

- `/start` — Welcome message + main menu
- `/help` — Usage help
- `/myfiles` — List your recently uploaded files

## Extending this bot

- Add new feature handlers under `app/bot/handlers/`, register them in
  `app/bot/routers/root_router.py`.
- Add new inline keyboards under `app/bot/keyboards/`.
- Add new DB tables/queries in `app/db/database.py`.
- Additional conversion formats can be added to `IMAGE_FORMATS` in
  `app/utils/converter.py` and `CONVERTIBLE_IMAGE_EXTENSIONS` /
  `CONVERTIBLE_IMAGE_MIME_TYPES` in `app/utils/file_detection.py`.
- PDF ↔ DOCX conversion logic lives in `convert_pdf_to_docx` /
  `convert_docx_to_pdf` in `app/utils/converter.py`. If adding other
  LibreOffice-based conversions (e.g. ODT, RTF, PPTX), reuse
  `_libreoffice_convert_to` (which wraps `_run_libreoffice_convert` and
  handles renaming LibreOffice's output to the caller's desired path) —
  this is also what `convert_spreadsheet_to_pdf` and the XLSX-to-other
  step of `convert_pdf_to_spreadsheet` build on.
- Additional spreadsheet target formats for the LibreOffice side can be
  added to `SPREADSHEET_LIBREOFFICE_FILTERS` in `app/utils/converter.py`
  and `SPREADSHEET_EXTENSIONS` / `SPREADSHEET_MIME_TYPES` in
  `app/utils/file_detection.py`.

## Notes

- Long polling is used (`dp.start_polling`); switch to webhooks by
  replacing the polling block in `app/main.py` if deploying behind a
  public HTTPS endpoint.
- `temp_storage.cleanup_old_files()` runs once at startup to remove files
  older than 24h. Wire it to a scheduler (e.g. APScheduler) if periodic
  cleanup while running is needed.
