# XChaCha Benchmark: Real vs Proxy vs Simulated Components

This note explains which parts of the `iot_benchmark_xchacha` evaluation use real cryptographic libraries, which parts are implemented as simplified proxies, and which parts are simulated.

## Benchmark mode

By default, the benchmark uses:

```text
BENCH_BACKEND=hybrid
```

In `hybrid` mode:

- if a real backend primitive is available, the benchmark uses it
- if it is unavailable, the benchmark falls back to the simulated version

The selected backend and fallback information are recorded in the output CSV metadata.

## Summary table

| Primitive / Cost Term | Status | Implementation |
| --- | --- | --- |
| XChaCha20-Poly1305 payload encryption (`T_sym`) | Real | `PyNaCl` / libsodium |
| XChaCha20-Poly1305 payload decryption (`T_sym`) | Real | `PyNaCl` / libsodium |
| HKDF-style DEK derivation | Real | Python `hmac` + `hashlib.sha256` |
| ECC point multiplication | Real | `cryptography` SECP256R1 scalar multiplication |
| Hash check (`T_H`) | Real | SHA-256 |
| Group exponentiation (`T_E`) | Real | Python modular exponentiation `pow()` |
| Schnorr-style ZKP (`T_ZKP*`) | Real | Python implementation over RFC3526 group parameters |
| Pairing operation (`T_P`) | Real if library exists, otherwise simulated | `Charm-Crypto` or `py-ecc`, else fallback |
| RLWE operation | Proxy | Toy negacyclic polynomial multiplication in Python |
| TEE/ABE boundary cost | Proxy | ECDSA verify + ECDH + HKDF + AES-GCM boundary proxy |
| Ref. [20] extra proof overhead | Simulated / proxy | SHA-512 hash-loop placeholder |
| Simulated backend fallback | Simulated | SHA-256 / SHA-512 repeated hash loops |

## Real components

These parts use actual cryptographic libraries or concrete arithmetic implementations:

- `XChaCha20-Poly1305` encryption and decryption
- `ECC point multiplication`
- `SHA-256` hashing
- `modular exponentiation`
- `Schnorr-style ZKP`
- `pairing`, when a pairing library is installed

In particular, the updated XChaCha benchmark measures real symmetric encryption and decryption using `PyNaCl/libsodium`.

## Proxy components

Some benchmark terms are not full protocol implementations, but structured approximations of the cost category in the paper:

- `RLWE operation`
  - implemented as toy negacyclic polynomial multiplication
  - intended to stand in for RLWE-style algebraic cost, not a full lattice cryptosystem

- `TEE/ABE call`
  - implemented as a boundary-cost proxy using:
    - ECDSA verification
    - ECDH shared-secret derivation
    - HKDF
    - AES-GCM wrapping
  - intended to approximate the device-side cost of invoking a protected offloaded operation, not a real deployed TEE + CP-ABE stack

- `OurScheme_Setup`
  - lightweight local hashing / initialization
  - intended as a practical setup-side placeholder rather than a full protocol deployment step

## Simulated components

If a primitive is unavailable in the active backend, the benchmark may use the `simulated` backend.

The simulated backend uses repeated cryptographic hash loops over random input:

- RLWE fallback: repeated `SHA-512`
- pairing fallback: repeated `SHA-512`
- ECC fallback: repeated `SHA-256`
- TEE fallback: repeated `SHA-256`
- group exponentiation fallback: repeated `SHA-256`
- ZKP fallback: repeated `SHA-512`

These simulations preserve relative workload structure for benchmarking, but they are not full implementations of those primitives.

## How simulation is applied

Each benchmark phase defines a cost profile such as:

```python
{"ecc_point_mult": num_attrs}
```

or

```python
{"pairing_operation": 3 * num_attrs, "group_exponentiation": 3 * num_attrs}
```

The benchmark runtime executes these profiles by repeatedly calling the corresponding backend primitive.

Therefore:

- the benchmark preserves the paper's computation-cost structure
- the concrete implementation of each term depends on the active backend
- the CSV output records which source was used for each primitive

## Recommended wording for the paper

You can describe the benchmark like this:

> The evaluation follows the computation-cost structure derived from Table X. Real XChaCha20-Poly1305 primitives are used for symmetric encryption and decryption, while selected higher-level components such as RLWE-style and TEE/ABE-related costs are represented using consistent proxy operations. When supported by the runtime environment, concrete cryptographic backends are used; otherwise, the benchmark falls back to controlled simulated primitives.

## Important interpretation note

This is best described as:

- a prototype-based benchmark
- a hybrid real-and-proxy benchmark
- a cost-model-driven experimental evaluation

It should not be described as:

- a full end-to-end deployed system benchmark
- a complete production CP-ABE / PRE / TEE implementation benchmark

