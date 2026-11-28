#!/usr/bin/env bash
# Prepare the benchmark. Everything stays inside this folder: the Rust toolchain (.toolchain/), the Python
# environment (.venv/) and the data (.data/). Nothing outside it is changed.
# Needs: uv, a C++ compiler (Xcode tools / build-essential), Node.js with the product's frontend/node_modules
# installed, and Playwright for Node with Chromium (PLAYWRIGHT_MODULE, see README.md).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
export RUSTUP_HOME="$here/.toolchain/rustup" CARGO_HOME="$here/.toolchain/cargo"
if [[ ! -x "$CARGO_HOME/bin/cargo" ]]; then
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) target=aarch64-apple-darwin ;;
    Darwin-x86_64) target=x86_64-apple-darwin ;;
    Linux-x86_64) target=x86_64-unknown-linux-gnu ;;
    Linux-aarch64) target=aarch64-unknown-linux-gnu ;;
    *) echo "Unsupported platform; install Rust by hand into .toolchain." >&2; exit 1 ;;
  esac
  mkdir -p "$here/.toolchain"
  cd "$here/.toolchain"
  url="https://static.rust-lang.org/rustup/dist/$target/rustup-init"
  curl --proto '=https' --tlsv1.2 -sSfO "$url"
  expected="$(curl --proto '=https' --tlsv1.2 -sSf "$url.sha256" | cut -d' ' -f1)"
  [[ "$(shasum -a 256 rustup-init | cut -d' ' -f1)" == "$expected" ]] || { echo 'rustup-init checksum mismatch' >&2; exit 1; }
  chmod +x rustup-init
  ./rustup-init -y --no-modify-path --profile minimal --default-toolchain 1.100.1
fi
cd "$here"
[[ -d .venv ]] || uv venv --python 3.12 .venv
VIRTUAL_ENV="$here/.venv" uv pip install -r requirements.txt
(cd rust_backend && "$CARGO_HOME/bin/cargo" build --release --locked)
"$here/../../frontend/node_modules/.bin/vite" build --config web/vite.config.mjs
echo "Ready. Next: ./run.sh"
