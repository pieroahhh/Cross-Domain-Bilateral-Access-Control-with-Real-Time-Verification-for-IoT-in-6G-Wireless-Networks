# 6G Cross-Domain Access Control Experiment

This folder contains the code we used for the experiment part of our proposed 6G cross-domain bilateral access control work.

The code is not one complete deployed system. It is split into experiment parts so we can test the main phases separately:

1. IoT device-side benchmark
2. Edge-server authentication benchmark
3. Cross-domain proxy/blockchain benchmark
4. Small functional demo using a real input file

The basic flow is:

```text
run benchmark -> save CSV -> generate plot
```

For the demo:

```text
input file -> key generation -> encryption -> edge authorization
-> cross-domain key wrapping -> decryption
```

## Folder Structure

```text
.
├── demo/
│   ├── demo_workflow.py
│   ├── run_all_laptop_demo.py
│   ├── demo_inputs/
│   └── demo_result/
├── IoT/
│   └── iot_benchmark_v.4.2_raspi/
├── Edge_Server/
│   └── auth_dashboard(1)/
├── Cross_Domain/
│   └── crossdomain/
├── README.md
└── CROSS_DOMAIN_TABLE_IV_ALIGNMENT.md
```

## Install

Use Ubuntu 24.04 or a similar Linux environment. Python 3.12 was used for the current run.

Install Python packages for each part:

```bash
cd /path/to/Experiment

python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install cryptography matplotlib PyNaCl py-ecc pqcrypto
```

Install Cross-Domain JavaScript packages:

```bash
cd Cross_Domain/crossdomain
npm install
```

If you run the IoT benchmark on Raspberry Pi, install its Python packages there:

```bash
cd IoT/iot_benchmark_v.4.2_raspi
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Edge benchmark packages:

```bash
cd 'Edge_Server/auth_dashboard(1)'
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Cross-Domain Python packages:

```bash
cd Cross_Domain/crossdomain
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run

### Run Functional Demo

This shows the simplified data-flow demo from key generation until decryption:

```bash
cd /path/to/Experiment
python3 demo/demo_workflow.py
```

Run with another input file:

```bash
python3 demo/demo_workflow.py --input /path/to/file.txt
```

Result folder:

```text
demo/demo_result/functional/
```

### Run One-Laptop Demo

This runs the functional demo and quick benchmark runs for IoT, Edge, and Cross-Domain:

```bash
cd /path/to/Experiment
python3 demo/run_all_laptop_demo.py
```

Result folder:

```text
demo/demo_result/run_YYYYMMDD_HHMMSS/
```

### Run IoT Benchmark

For final IoT result, run this on Raspberry Pi:

```bash
cd IoT/iot_benchmark_v.4.2_raspi
BENCH_BACKEND=hybrid BENCH_ITERATIONS=100 BENCH_REPEATS=3 python3 run_all.py
```

### Run Edge Benchmark

Quick run:

```bash
cd 'Edge_Server/auth_dashboard(1)'
EDGE_RUNS=10 python3 benchmark_edge.py
python3 plot_edge.py --latest-single
```

Final repeated run:

```bash
cd 'Edge_Server/auth_dashboard(1)'
EDGE_RUNS=500 EDGE_REPEATS=3 python3 run_all_edge.py
```

### Run Cross-Domain Benchmark

Quick run:

```bash
cd Cross_Domain/crossdomain
PRE_ITERATIONS=10 \
PRE_TRIALS=1 \
BLOCKCHAIN_ITERATIONS=3 \
BLOCKCHAIN_TRIALS=1 \
MODEL_PRIMITIVE_ITERATIONS=10 \
MODEL_PAIRING_ITERATIONS=2 \
CROSS_DOMAIN_RUNS=1 \
python3 benchmark_pre.py
python3 plot_graph.py --latest
```

Final run:

```bash
cd Cross_Domain/crossdomain
PRE_ITERATIONS=1000 \
PRE_TRIALS=5 \
BLOCKCHAIN_ITERATIONS=50 \
BLOCKCHAIN_TRIALS=3 \
MODEL_PRIMITIVE_ITERATIONS=500 \
MODEL_PAIRING_ITERATIONS=20 \
CROSS_DOMAIN_RUNS=3 \
python3 benchmark_pre.py
python3 plot_graph.py
```

## Test

Use these commands to quickly check that the code works.

### 1. Compile Python Files

```bash
cd /path/to/Experiment
python3 -m py_compile \
  demo/demo_workflow.py \
  demo/run_all_laptop_demo.py \
  IoT/iot_benchmark_v.4.2_raspi/run_all.py \
  IoT/iot_benchmark_v.4.2_raspi/plot_results.py \
  'Edge_Server/auth_dashboard(1)/benchmark_edge.py' \
  'Edge_Server/auth_dashboard(1)/plot_edge.py' \
  Cross_Domain/crossdomain/benchmark_pre.py \
  Cross_Domain/crossdomain/plot_graph.py \
  Cross_Domain/crossdomain/audit_plot_data_sources.py
```

### 2. Test Functional Demo

```bash
python3 demo/demo_workflow.py
```

Expected result:

```text
Recovered output matches input: True
```

You can also compare the files directly:

```bash
cmp -s demo/demo_inputs/sample_data.txt demo/demo_result/functional/decrypted_output.bin \
  && echo "match" || echo "different"
```

Expected result:

```text
match
```

### 3. Test One-Laptop Demo

```bash
python3 demo/run_all_laptop_demo.py
```

Expected result:

```text
One-laptop demo completed
```

This command may take longer because it also runs quick benchmark scripts.

## What We Actually Did

We made scripts for the main experiment phases.

For IoT, we benchmark:

- setup
- key generation
- encryption
- decryption

For the edge server, we benchmark:

- authentication
- ECDSA verification
- ECDH exchange
- HKDF
- SHA-256
- hash-based proxy checks

For cross-domain, we benchmark:

- PRE-like proxy work
- local blockchain operations with Ganache
- Table-IV formula comparison for reference schemes

We also added a functional demo that encrypts and decrypts a real file.

## Important Limitation

This is not a full implementation of every paper component.

Some parts are real cryptographic operations. Some parts are proxy/model/formula-based because full CP-ABE, full PRE, full TEE, full ZKP, and deployed blockchain are too large for this experiment code.

## Environment Used

IoT final benchmark:

```text
Raspberry Pi OS Lite 64-bit
```

Edge and Cross-Domain benchmark:

```text
Windows 11 laptop host
Intel Core i7-13700H 2.4 GHz
16 GB RAM
Ubuntu 24.04.3 64-bit VM
8 CPU cores assigned to VM
13.3 GB RAM assigned to VM
Python 3.12.3
Node.js v22.22.2
npm 10.9.7
```

Main libraries:

- `cryptography`
- `matplotlib`
- `PyNaCl`
- `py-ecc`
- `pqcrypto`
- `ethers`
- `ganache`
- `solc`

## Demo Run

The demo is in:

```text
demo/demo_workflow.py
```

Run sample demo:

```bash
python3 demo/demo_workflow.py
```

Run with another file:

```bash
python3 demo/demo_workflow.py --input /path/to/file.txt
```

Demo result is saved in:

```text
demo/demo_result/functional/
```

Important demo files:

```text
ciphertext_package.json
authorization_package.json
wrapped_key_package.json
decrypted_output.bin
audit_record.json
```

The main proof is in `audit_record.json`. It shows the input hash, output hash, timing for each phase, and whether the decrypted output matches the original input.

## One-Laptop Live Demo

For a fast professor demo, run:

```bash
python3 demo/run_all_laptop_demo.py
```

This runs:

1. functional data-flow demo
2. IoT smoke benchmark
3. Edge smoke benchmark
4. Cross-domain smoke benchmark

The laptop IoT run is only for quick demo. Final IoT result should still be from Raspberry Pi.

The laptop demo creates a timestamped folder like:

```text
demo/demo_result/run_YYYYMMDD_HHMMSS/
├── functional/
├── iot/
├── edge/
└── cross_domain/
```

## IoT Benchmark

Path:

```text
IoT/iot_benchmark_v.4.2_raspi/
```

Main files:

```text
bench_01_setup.py
bench_02_keygen.py
bench_03_encryption.py
bench_04_decryption.py
bench_backends.py
bench_common.py
run_all.py
plot_results.py
```

Run on Raspberry Pi:

```bash
cd IoT/iot_benchmark_v.4.2_raspi
BENCH_BACKEND=hybrid BENCH_ITERATIONS=100 BENCH_REPEATS=3 python3 run_all.py
```

Outputs:

```text
IoT/iot_benchmark_v.4.2_raspi/benchmark_results/
IoT/iot_benchmark_v.4.2_raspi/final_runs/
```

## Edge Benchmark

Path:

```text
Edge_Server/auth_dashboard(1)/
```

Main files:

```text
benchmark_edge.py
run_all_edge.py
plot_edge.py
benchmark_proposed_edge_workflow.py
```

Quick run:

```bash
cd 'Edge_Server/auth_dashboard(1)'
EDGE_RUNS=10 python3 benchmark_edge.py
python3 plot_edge.py --latest-single
```

Final run:

```bash
EDGE_RUNS=500 EDGE_REPEATS=3 python3 run_all_edge.py
```

Outputs:

```text
Edge_Server/auth_dashboard(1)/benchmark_results/
```

Plots:

```text
plot_edge_auth_mean.png/.pdf
plot_edge_auth_p95.png/.pdf
plot_edge_auth_mean_aggregate.png/.pdf
plot_edge_auth_p95_aggregate.png/.pdf
```

## Cross-Domain Benchmark

Path:

```text
Cross_Domain/crossdomain/
```

Main files:

```text
benchmark_pre.py
blockchain_benchmark.js
audit_plot_data_sources.py
plot_graph.py
benchmark_proposed_workflow.py
```

Quick run:

```bash
cd Cross_Domain/crossdomain
PRE_ITERATIONS=10 \
PRE_TRIALS=1 \
BLOCKCHAIN_ITERATIONS=3 \
BLOCKCHAIN_TRIALS=1 \
MODEL_PRIMITIVE_ITERATIONS=10 \
MODEL_PAIRING_ITERATIONS=2 \
CROSS_DOMAIN_RUNS=1 \
python3 benchmark_pre.py
python3 plot_graph.py --latest
```

Final run:

```bash
PRE_ITERATIONS=1000 \
PRE_TRIALS=5 \
BLOCKCHAIN_ITERATIONS=50 \
BLOCKCHAIN_TRIALS=3 \
MODEL_PRIMITIVE_ITERATIONS=500 \
MODEL_PAIRING_ITERATIONS=20 \
CROSS_DOMAIN_RUNS=3 \
python3 benchmark_pre.py
python3 plot_graph.py
```

Outputs:

```text
Cross_Domain/crossdomain/benchmark_results/
```

Plots:

```text
system_blockchain_comparison_aggregate.png/.pdf
system_blockchain_comparison_aggregate_log.png/.pdf
system_blockchain_comparison_aggregate_zoom.png/.pdf
```

## Real vs Simulated

Real measured parts:
- AES-GCM encryption/decryption
- SHA-256
- ECDSA
- ECDH
- HKDF
- local Ganache smart-contract calls
- py-ecc / pqcrypto primitive timing where available

Proxy or model parts:
- full CP-ABE
- full PRE
- hardware TEE
- full SSI/VC/ZKP stack
- full encrypted search
- full Merkle proof retrieval
- full baseline protocol implementation






