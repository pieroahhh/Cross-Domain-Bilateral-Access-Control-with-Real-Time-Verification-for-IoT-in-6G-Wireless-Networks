# IoT XChaCha Benchmark Suite

This folder contains the IoT device-side benchmark suite with a dedicated XChaCha20-Poly1305 encryption phase.

## What It Contains

- `bench_01_setup.py` — system setup benchmark
- `bench_02_keygen.py` — device-side key generation benchmark
- `bench_03_encryption_xchacha.py` — XChaCha20-Poly1305 encryption benchmark
- `bench_04_decryption.py` — decryption benchmark
- `run_all_xchacha.py` — run the full XChaCha benchmark sequence
- `run_benchmarks_xchacha.sh` — shell wrapper for the XChaCha benchmark run
- `plot_results_xchacha.py` — plot XChaCha encryption results
- `requirements.txt` — Python dependencies

## How to Run

1. Create and activate the venv:
   ```bash
   cd /home/terios/Cloud_project/Experiment/IoT/iot_benchmark_xchacha
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --upgrade pip setuptools wheel
   pip install -r requirements.txt
   ```

2. Run the XChaCha benchmark suite:
   ```bash
   ./run_benchmarks_xchacha.sh real-python
   ```

3. View plots after completion:
   - `plot_03_encryption_xchacha.png`
   - `plot_03_encryption_xchacha_aggregate.png`

## Notes

- This suite is now self-contained: it includes all IoT benchmark phases plus the new XChaCha encryption benchmark.
- Use `run_all_xchacha.py` when you want the XChaCha benchmark to replace the normal AES-based encryption benchmark.
