#!/usr/bin/env bash
# One-time environment setup. Re-runnable.
#   bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3.12}
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

# Tesseract language data. The Homebrew/apt package ships English only; the
# Hindi model comes from tessdata_best (LSTM, higher accuracy than tessdata_fast
# on Devanagari conjuncts, measured in docs/pipeline/challenge.md).
command -v tesseract >/dev/null || { echo "install tesseract first (brew install tesseract)"; exit 1; }
# The Kruti Dev converter uses the system word list to leave English words alone.
# macOS ships it; without it, English inside Hindi lines is garbled.
[ -f /usr/share/dict/words ] || { echo "install a word list first (apt install wamerican)"; exit 1; }
mkdir -p data/tessdata
SYS=$(tesseract --list-langs 2>&1 | head -1 | sed -E 's/.*"(.*)".*/\1/')
for l in eng osd; do
  [ -f "data/tessdata/$l.traineddata" ] || cp "$SYS/$l.traineddata" data/tessdata/ 2>/dev/null \
    || curl -sL -o "data/tessdata/$l.traineddata" "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/$l.traineddata"
done
[ -f data/tessdata/hin.traineddata ] || curl -sL -o data/tessdata/hin.traineddata \
  https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/hin.traineddata
TESSDATA_PREFIX=$PWD/data/tessdata tesseract --list-langs

echo "setup complete. Activate with: source .venv/bin/activate"
