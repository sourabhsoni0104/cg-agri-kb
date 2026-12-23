#!/usr/bin/env bash
# Download the release assets that are too large for git and unpack them:
#   corpus.zip        -> data/raw/ (collected documents, 55 MB) and data/processed/ OCR caches
#   cg-agri-extract-v1.zip   -> models/adapters/cg-agri-extract-v1/ (LoRA adapter, 27 MB)
#
#   bash scripts/fetch_assets.sh            # both
#   bash scripts/fetch_assets.sh adapter    # adapter only
#   bash scripts/fetch_assets.sh corpus     # corpus only
#
# Uses the GitHub CLI when it is installed and logged in, otherwise plain HTTPS downloads.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=sourabhsoni0104/cg-agri-kb
TAG=${TAG:-v1.0}
WHAT=${1:-all}
mkdir -p .assets

get() {  # get <asset name>
  if [ -s ".assets/$1" ]; then return; fi
  if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
    gh release download "$TAG" --repo "$REPO" --pattern "$1" --dir .assets --clobber
  else
    curl -fL --retry 3 -o ".assets/$1" "https://github.com/$REPO/releases/download/$TAG/$1"
  fi
}

if [ "$WHAT" = all ] || [ "$WHAT" = corpus ]; then
  get corpus.zip
  python3 -m zipfile -e .assets/corpus.zip .
  echo "corpus: $(find data/raw -type f | wc -l | tr -d ' ') files in data/raw/"
fi
if [ "$WHAT" = all ] || [ "$WHAT" = adapter ]; then
  get cg-agri-extract-v1.zip
  mkdir -p models/adapters
  python3 -m zipfile -e .assets/cg-agri-extract-v1.zip models/adapters/
  ls models/adapters/cg-agri-extract-v1/
fi
