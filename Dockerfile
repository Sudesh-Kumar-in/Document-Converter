FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps:
# - ca-certificates: TLS for outbound requests (Telegram API)
# - gosu: lets the container start as root just long enough to fix
#   ownership of a mounted volume, then drop to the non-root 'appuser'
#   before running the app (see docker-entrypoint.sh). Needed because
#   Railway Volumes (and Docker volumes generally) are always mounted
#   owned by root, which would otherwise block this image's non-root
#   user from writing to persistent storage.
# - libreoffice-writer (+ core): headless DOC/DOCX/ODT/RTF/TXT/HTML -> PDF
#   conversion via `soffice`, and vice versa
# - libreoffice-calc: headless XLS/XLSX/ODS/CSV -> PDF conversion via `soffice`
#   Installed without the full `libreoffice` metapackage to keep the image smaller
#   (no Impress/etc. components, which aren't needed by this bot).
# - pandoc: Markdown (.md) conversion. Deliberately NOT paired with a LaTeX
#   engine (texlive) here - pandoc's own PDF export needs one, but this bot
#   never calls pandoc for PDF output; MD -> PDF instead goes via
#   MD -> HTML (pandoc) -> PDF (LibreOffice, already installed above), which
#   avoids adding a multi-hundred-MB-to-multi-GB LaTeX toolchain.
# - ghostscript, qpdf: required by ocrmypdf for PDF handling.
# - tesseract-ocr (+ language packs eng/hin/urd/ara): the actual OCR engine.
#   English is included by tesseract-ocr itself; Hindi, Urdu, and Arabic
#   each need their own traineddata package.
# - fonts-noto: recommended by ocrmypdf for correctly rendering non-Latin
#   scripts (Hindi/Devanagari, Urdu/Arabic script) in the OCR'd output.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    gosu \
    libreoffice-writer \
    libreoffice-calc \
    libreoffice-core \
    pandoc \
    ghostscript \
    qpdf \
    tesseract-ocr \
    tesseract-ocr-hin \
    tesseract-ocr-urd \
    tesseract-ocr-ara \
    fonts-noto \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p storage/tmp logs \
    && useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app \
    && chmod +x docker-entrypoint.sh

# Stays root here on purpose: docker-entrypoint.sh fixes ownership of
# storage/ and logs/ (needed for volume-mounted persistent storage,
# which Docker/Railway always mount as root-owned) and then drops to
# 'appuser' via gosu before the app itself ever runs. The app process
# never runs as root.
ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["python", "-m", "app.main"]
