# Cross-Domain Experiment Explanation

## Purpose

This experiment evaluates the cross-domain access phase. It compares the proposed scheme against reference schemes using a hybrid methodology:

- real measured cryptographic work for the proposed PRE-like operation
- real measured local blockchain work using Ganache
- formula-based cost models for reference schemes
- required local primitive costs measured before CSV output
- a fail-fast audit gate when a real primitive/library is unavailable

This is not a full implementation of every compared reference scheme. It is a measured/proxy/formula experiment designed to estimate computational cost under a controlled setting.

## Main Files

| File | Role |
|---|---|
| `benchmark_pre.py` | Runs the cross-domain benchmark and writes CSV files |
| `blockchain_benchmark.js` | Measures local Solidity/Ganache blockchain operations |
| `audit_plot_data_sources.py` | Refuses plotting CSVs with fixed/fallback or missing provenance |
| `plot_graph.py` | Plots the latest cross-domain CSV results |
| `benchmark_results/` | Stores generated benchmark CSV files |

## What Is Measured Directly

### Proposed PRE-Like Cost

`benchmark_pre.py` measures `T_PRE` using real Python cryptographic primitives:

- ECDSA verification
- ECDH shared-secret derivation
- HKDF key derivation
- AES-GCM data-key wrapping

This represents the dominant proxy-side work of a PRE-like transformation.

Important limitation:

> `T_PRE` is not a full PRE protocol implementation. It is a real cryptographic proxy workload.

### Blockchain Cost

`blockchain_benchmark.js` measures local blockchain operations using:

- Solidity contract
- Ganache local blockchain
- ethers.js
- contract deployment
- policy write
- authorization write
- policy read
- authorization read
- audit write

The benchmark reports `T_BC` from local Ganache timing.

Important limitation:

> `T_BC` is local blockchain overhead, not public-chain or real network latency.

## Formula-Based Reference Schemes

Reference schemes `[19]`, `[20]`, `[22]`, and `[33]` are evaluated using operation-count formulas. The formulas are implemented in `benchmark_pre.py`.

Example:

```python
def scheme_19(l_value, costs, include_blockchain=False, t_bc=0):
    cost = (2 * l_value + 6) * costs["T_MUL_RQ"]
```

This means Scheme `[19]` cost is calculated as:

```text
number of operations * measured primitive cost
```

So reference-scheme values are not guessed manually, but they are not full implementation runtimes either. They are model estimates based on operation counts.

## Primitive Cost Calibration

Before calculating formula-based schemes, `benchmark_pre.py` now measures required local primitive costs.

Measured locally:

| Symbol | Meaning | Source |
|---|---|---|
| `T_MUL_RQ` | lattice/RLWE-family primitive proxy | `pqcrypto` ML-KEM/Kyber encapsulation + decapsulation |
| `T_ECM` | ECC scalar multiplication | `cryptography` SECP256R1 |
| `T_E` | modular exponentiation | Python `pow()` over large modulus |
| `T_H` | SHA-256 hash | `cryptography` SHA-256 |

Real local measurements:

| Symbol | Meaning | Source |
|---|---|---|
| `T_P` | pairing operation | Charm-Crypto SS512 or `py_ecc` optimized BLS12-381 |
| `T_ECA` | ECC point addition | `py_ecc` optimized BN128 point addition |
| `T_ET` | token/transform operation | ECDSA verification, ECDH, HKDF, AES-GCM |

If Charm-Crypto is installed, `T_P` is measured using:

```python
pair(g ** a, h ** b)
```

If Charm-Crypto is not installed but `py_ecc` is installed, `T_P` is measured with BLS12-381 pairing. `py_ecc` is also required for point-addition timing. If no supported backend is available, the benchmark now stops instead of recording a fallback value:

```text
Cannot measure T_P pairing operation.
```

## CSV Outputs

The benchmark writes three CSV types:

| CSV Prefix | Meaning |
|---|---|
| `cross_domain_crypto_only_*.csv` | PRE/model cost without blockchain added |
| `cross_domain_system_with_blockchain_*.csv` | Table IV system cost: proposed scheme, `[19]`, and `[20]` include measured `T_BC`; `[22]` and `[33]` follow their listed cross-domain formulas without `T_BC` |
| `cross_domain_e2e_access_*.csv` | proposed prototype access workflow cost |

Each CSV includes metadata columns such as:

| Column | Meaning |
|---|---|
| `cost_model` | The overall experiment model |
| `T_PRE` | measured PRE-like proxy cost |
| `T_PRE_source` | source of `T_PRE` |
| `T_BC` | measured blockchain cost |
| `T_BC_source` | source of `T_BC` |
| `model_primitive_costs` | JSON table of primitive costs used in formulas |
| `model_primitive_sources` | JSON table explaining where primitive costs came from |
| `model_primitive_iterations` | number of iterations used for primitive calibration |

This metadata is important because it shows which numbers are measured and how each plotted value was derived.

## Plot Data Integrity Gate

Before plotting, `plot_graph.py` now audits the selected CSV. The audit fails if any plotted input:

- is missing plotted columns or source metadata
- uses `fixed_*` or fallback source labels
- has formula-model primitive costs without JSON provenance
- has formula-model primitive sources marked as fallback constants
- claims measured Ganache blockchain data but omits the measured read/audit components

Run the same audit directly with:

```bash
python3 audit_plot_data_sources.py
```

Existing fallback CSVs are retained as historical records, but they are not acceptable plotting inputs under the zero-fabrication policy.

## How To Run

From the cross-domain folder:

```bash
cd Cross_Domain/crossdomain
python3 benchmark_pre.py
python3 plot_graph.py
```

Useful environment variables:

```bash
PRE_ITERATIONS=1000
PRE_TRIALS=5
BLOCKCHAIN_ITERATIONS=50
BLOCKCHAIN_TRIALS=3
MODEL_PRIMITIVE_ITERATIONS=500
MODEL_PAIRING_ITERATIONS=20
CROSS_DOMAIN_RUNS=3
MEASURE_BLOCKCHAIN=1
```

Example:

```bash
PRE_ITERATIONS=1000 PRE_TRIALS=5 BLOCKCHAIN_ITERATIONS=50 BLOCKCHAIN_TRIALS=3 MODEL_PRIMITIVE_ITERATIONS=500 MODEL_PAIRING_ITERATIONS=20 CROSS_DOMAIN_RUNS=3 python3 benchmark_pre.py
python3 plot_graph.py
```

Do not disable blockchain measurement for zero-fabrication results:

```bash
MEASURE_BLOCKCHAIN=0 python3 benchmark_pre.py
```

This is no longer allowed for zero-fabrication results. `MEASURE_BLOCKCHAIN=0` now fails the benchmark instead of writing fallback data.

## Fairness

The experiment is fair as a controlled hybrid cost comparison because:

- the same machine is used
- the same formula code is used for all reference schemes
- local primitive costs are measured once and reused consistently
- blockchain cost is measured consistently with the same local Ganache workflow
- CSV metadata records all measured sources

However, it is not a full end-to-end implementation comparison because:

- reference schemes are not fully implemented
- pairing-based schemes require Charm-Crypto or `py_ecc` to be installed
- Ganache does not represent real public-chain latency
- `T_PRE` is a PRE-like proxy workload, not a full PRE protocol

## Honest Paper Wording

Recommended wording:

> The cross-domain evaluation uses a hybrid measured/formula methodology. The proposed PRE-like operation is measured using real cryptographic primitives, and blockchain overhead is measured on a local Ganache chain. Reference schemes are evaluated using operation-count formulas, with primitive costs calibrated from local measurements. If a required primitive cannot be measured locally, the benchmark stops rather than writing fallback values.

Avoid saying:

> We fully implemented all compared cross-domain schemes.

Better:

> We compare cross-domain computational cost using measured prototype components and formula-based reference models under a common local benchmark configuration.
