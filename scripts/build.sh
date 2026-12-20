#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Для этой сборки нужен Mac с Apple Silicon.' >&2
  exit 1
fi
command -v uv >/dev/null || { echo 'Установите uv и запустите сборку снова.' >&2; exit 1; }
xcrun --find swiftc >/dev/null
mkdir -p build
uv venv --managed-python --python 3.12.16 --allow-existing build/venv
uv pip install --only-binary=:all: --python build/venv/bin/python -r requirements.txt
exec build/venv/bin/python -B scripts/package_macos.py "$@"
