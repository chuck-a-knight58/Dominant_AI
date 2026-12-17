#!/bin/bash
# Install Kokoro, the local voice engine, in ~/Models/kokoro (about 500 MB). Safe to run again.
# After this, speech works offline: no text or audio leaves this machine.
set -e

DIR="$HOME/Models/kokoro"
BASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
mkdir -p "$DIR"
cd "$DIR"

get() {   # file, sha256
  if [ -f "$1" ] && echo "$2  $1" | shasum -a 256 -c - >/dev/null 2>&1; then
    echo "$1: already here"
    return
  fi
  echo "$1: downloading"
  curl -fL --progress-bar -o "$1.part" "$BASE/$1"
  if ! echo "$2  $1.part" | shasum -a 256 -c - >/dev/null 2>&1; then
    rm -f "$1.part"
    echo "$1: the download doesn't match its expected checksum; not installed"
    exit 1
  fi
  mv "$1.part" "$1"
}
get kokoro-v1.0.onnx 7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5
get voices-v1.0.bin bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d

# Kokoro's Python packages get their own environment, so the app itself needs none.
[ -x venv/bin/python ] || python3 -m venv venv
echo "Installing Python packages"
venv/bin/python -m pip install --quiet --disable-pip-version-check "kokoro-onnx==0.6.1"
venv/bin/python -c "import kokoro_onnx"
echo "Done. Restart the app to use the Kokoro voices."
