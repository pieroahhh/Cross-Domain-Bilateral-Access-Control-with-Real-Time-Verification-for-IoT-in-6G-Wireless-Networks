import runpy
from pathlib import Path


TARGET_SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "iot_benchmark_xchacha"
    / "bench_03_encryption_xchacha.py"
)


if __name__ == "__main__":
    runpy.run_path(str(TARGET_SCRIPT), run_name="__main__")
