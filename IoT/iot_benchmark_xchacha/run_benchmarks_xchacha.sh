#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$ROOT_DIR/.venv"
BACKEND="${1:-simulated}"

if [[ "$BACKEND" != "simulated" && "$BACKEND" != "real-python" && "$BACKEND" != "rust" ]]; then
  echo "Usage: ./run_benchmarks_xchacha.sh [simulated|real-python|rust]"
  exit 1
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "[!] Missing Linux virtual environment at $VENV_DIR"
  echo "    Create it with:"
  echo "    python3 -m venv .venv"
  echo "    source .venv/bin/activate"
  echo "    python -m pip install --upgrade pip setuptools wheel"
  echo "    pip install -r requirements.txt"
  exit 1
fi

if [[ -f "$VENV_DIR/bin/activate" ]] && grep -Eq 'cygpath "?[A-Za-z]:\\' "$VENV_DIR/bin/activate"; then
  echo "[!] The current .venv was created on Windows and cannot run under Ubuntu/WSL."
  echo "    Rebuild it with:"
  echo "    rm -rf .venv"
  echo "    sudo apt-get install -y python3.12-venv"
  echo "    python3 -m venv .venv"
  echo "    source .venv/bin/activate"
  echo "    python -m pip install --upgrade pip setuptools wheel"
  echo "    pip install -r requirements.txt"
  exit 1
fi

source "$VENV_DIR/bin/activate"

python - <<'PY'
missing = []
for name in ("cryptography", "Crypto", "matplotlib", "nacl"):
    try:
        __import__(name)
    except Exception:
        missing.append(name)

if missing:
    print("[!] Missing Python packages:", ", ".join(missing))
    print("    Run: pip install -r requirements.txt")
    raise SystemExit(1)
PY

cd "$ROOT_DIR"

echo "[+] Running XChaCha IoT benchmarks with backend: $BACKEND"
BENCH_BACKEND="$BACKEND" python run_all_xchacha.py

echo
echo "[+] Generating XChaCha plots"
python plot_results_xchacha.py
