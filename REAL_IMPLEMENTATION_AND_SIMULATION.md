# Real Implementation and Simulation in This Benchmark

This document explains clearly which parts of this repository are implemented with real working components, which parts are simulated or proxy-modeled, and how both are used in the benchmark and demo workflow.

## Short Answer

This repository uses a mixed approach:

- for the functional demo and `Demo_v.3`, the core cryptographic workflow is real
- for the benchmark suite, some primitives are measured with real code, while some scheme components are simulated or approximated with proxy operations
- for blockchain, the repository uses a real local Ganache-based execution path, but not a public production blockchain deployment
- for identity, policy, and domain relationships, the repository mostly uses simplified or simulated application logic

So the benchmark is not "all simulated" and not "fully production-real" either. It is a research prototype that combines:

- real cryptographic execution
- real local persistence and local blockchain execution in the stronger demo
- simulation or proxy modeling for the parts that are too large, unavailable, or outside the scope of the current prototype

## 1. What Is Real in This Repository

### A. Real cryptography in the functional demo

The file [demo/demo_workflow.py](/home/terios/Cloud_project/Experiment/demo/demo_workflow.py) performs real cryptographic operations:

- ECC key generation on `SECP256R1`
- AES-256-GCM payload encryption
- ECDSA signing and verification
- ECDH shared-secret derivation
- HKDF key derivation
- AES-GCM wrapping of the data key for the receiver
- real receiver-side decryption

In practice, the flow is:

1. Generate device, edge, and receiver ECC keys plus a symmetric data key.
2. Encrypt the input file with AES-GCM.
3. Sign the request metadata with ECDSA.
4. Verify the request at the edge side.
5. Authorize access.
6. Wrap the data key for the remote receiver using ECDH + HKDF + AES-GCM.
7. Unwrap the key and decrypt the ciphertext at the receiver side.

This means the data protection path itself is real, not mocked.

### B. Real persistence and real local blockchain audit in `Demo_v.3`

The folder [Demo_v.3](/home/terios/Cloud_project/Experiment/Demo_v.3) keeps the same real cryptographic core and adds:

- real SQLite persistence through [Demo_v.3/persistence.py](/home/terios/Cloud_project/Experiment/Demo_v.3/persistence.py)
- real local blockchain execution through Ganache and Solidity via [Demo_v.3/blockchain_bridge.py](/home/terios/Cloud_project/Experiment/Demo_v.3/blockchain_bridge.py)

So in `Demo_v.3`, the run evidence is actually:

- stored in a real database file
- written to real JSON artifacts
- submitted to a real local blockchain process

This is still local and prototype-style, but it is a real implementation of those steps inside the experiment environment.

### C. Real measured primitives in the IoT benchmark

The IoT benchmark in [IoT/iot_benchmark_v.4.2_raspi](/home/terios/Cloud_project/Experiment/IoT/iot_benchmark_v.4.2_raspi) supports multiple backends in [bench_backends.py](/home/terios/Cloud_project/Experiment/IoT/iot_benchmark_v.4.2_raspi/bench_backends.py):

- `simulated`
- `real-python`
- `hybrid`

In the `real-python` backend, these are real operations:

- toy RLWE-style polynomial multiplication
- pairing computation if `Charm-Crypto` or `py_ecc` is installed
- ECC scalar multiplication using `cryptography`
- a proxy TEE-boundary workload using real ECDSA verify, ECDH, HKDF, and AES-GCM
- modular exponentiation
- SHA-256 hashing
- Schnorr-style ZKP generation and verification

The `hybrid` backend tries the real implementation first and falls back to simulation only when a real primitive is unavailable on the machine.

### D. Real primitive timing in the edge benchmark

The edge benchmark in [Edge_Server/auth_dashboard(1)/benchmark_edge.py](/home/terios/Cloud_project/Experiment/Edge_Server/auth_dashboard(1)/benchmark_edge.py) uses real cryptographic libraries for primitive timing such as:

- real ECDSA verification
- real ECDH exchange
- real HKDF
- real SHA-256

But the full compared schemes are not fully reimplemented end to end. They are modeled from counts of primitive operations.

### E. Real local PRE-like and blockchain timing in the cross-domain benchmark

The cross-domain benchmark in [Cross_Domain/crossdomain/benchmark_pre.py](/home/terios/Cloud_project/Experiment/Cross_Domain/crossdomain/benchmark_pre.py) measures:

- real ECC scalar multiplication
- real modular exponentiation
- real token-transform cost using ECDSA verify + ECDH + HKDF + AES-GCM
- real lattice/KEM cost if `pqcrypto` is installed
- real pairing cost if `Charm-Crypto` or `py_ecc` is installed
- real local Ganache blockchain timing if Node/Ganache are available

This makes the benchmark closer to "measured primitive cost modeling" than pure synthetic simulation.

## 2. What Is Simulated or Simplified

### A. The benchmark does not implement the full deployed system

As stated in [FULL_IMPLEMENTATION_ROADMAP.md](/home/terios/Cloud_project/Experiment/FULL_IMPLEMENTATION_ROADMAP.md), this repository is not yet a full service-based production system.

It does not yet provide:

- persistent multi-service APIs across the whole benchmark suite
- full identity management
- real long-lived domain enrollment
- full policy engine
- full production storage and orchestration

So the architecture around the crypto is still simplified.

### B. The cross-domain step is PRE-like, not a full PRE protocol

The repository uses a PRE-like transformation, not a complete formal proxy re-encryption implementation.

What it really does is:

1. verify authorization or delegation material
2. derive a shared secret with ECDH
3. derive a wrapping key with HKDF
4. wrap the symmetric data key with AES-GCM
5. let the receiver unwrap that key and decrypt the payload

This captures the practical effect of cross-domain key transformation, but it is not the same as implementing a full PRE construction from the literature.

### C. Some benchmark operations are explicit proxies

In the IoT benchmark, the `simulated` backend replaces expensive or unavailable primitives with controlled hash-loop workloads. For example:

- RLWE operation: simulated hash loop
- pairing operation: simulated hash loop
- ECC point multiplication: simulated hash loop
- TEE-ABE call: placeholder/proxy workload
- group exponentiation: simulated hash loop
- ZKP proof: simulated hash loop

Even in the "real" side of the benchmark, some labels explicitly say "proxy" because the benchmark measures a stand-in for the practical cost rather than the exact original protocol.

Examples:

- TEE attestation is modeled by ECDSA verification, not by real hardware enclave attestation
- blockchain Merkle verification is modeled by hash operations, not by full blockchain RPC interaction in the edge benchmark
- ZKP in the edge benchmark is hash-based proxy logic, not a full deployed ZKP protocol

### D. Identity and policy logic are still simplified

In `Demo_v.3`, the repository itself says these are still simplified:

- patient identity is simulated
- requester identity is simulated
- policy logic is simplified
- blockchain stores hashes and audit events, not plaintext medical data

So the system demonstrates the security workflow structure, but not a hospital-grade identity and policy infrastructure.

## 3. How the Real Implementation Works

This is the "real implementation" path used in the demo-oriented part of the benchmark.

### Step 1: Key generation

The system generates:

- device ECC private/public key pair
- edge ECC private/public key pair
- receiver ECC private/public key pair
- random AES data-encryption key

### Step 2: Payload encryption

The input file or patient record is encrypted with AES-GCM.

At the same time:

- metadata is prepared
- a policy object is attached as authenticated data
- the request metadata is signed with the device key using ECDSA

### Step 3: Edge verification and authorization

The edge side:

- verifies the device signature
- checks the request structure
- creates an authorization decision
- signs that authorization with the edge key

The cryptographic verification is real, but the policy decision logic is simplified.

### Step 4: Cross-domain key transformation

The proxy side:

- verifies the signed authorization
- creates an ephemeral ECC key
- derives a shared secret with the receiver public key
- derives a wrap key with HKDF
- wraps the AES data key using AES-GCM

This is the implemented substitute for the cross-domain PRE step.

### Step 5: Receiver recovery

The receiver:

- derives the same wrap key from its private key and the proxy ephemeral public key
- decrypts the wrapped data key
- decrypts the original payload with AES-GCM

If everything is correct, the recovered output matches the original input.

### Step 6: Persistence and audit in `Demo_v.3`

In `Demo_v.3`, the workflow also:

- stores run records in SQLite
- writes per-phase artifacts to disk
- submits audit and policy hashes to a local Ganache-backed Solidity path

So this version is the most concrete implementation in the repository.

## 4. How the Simulation or Proxy Benchmark Works

This is the "simulation" side used when the benchmark compares schemes or estimates large-system behavior.

### A. Primitive-cost substitution

Instead of deploying each full literature scheme exactly as published, the benchmark breaks each scheme into important primitive costs such as:

- pairing cost
- ECC multiplication cost
- lattice multiplication or KEM cost
- hash cost
- exponentiation cost
- token transformation cost
- blockchain interaction cost

Then it does one of these:

- measures the primitive with a real local implementation, or
- substitutes a controlled simulated workload when a real implementation is unavailable

### B. Formula-based scheme comparison

In the cross-domain benchmark, scheme latency is estimated from formulas such as:

- number of pairings
- number of exponentiations
- number of ECC operations
- number of token transforms
- number of blockchain operations

So the repository is not claiming to fully implement every compared paper. It is using measured primitive costs to build a fair comparison model.

### C. Proxy modeling in the edge benchmark

In the edge benchmark, the compared schemes are represented by combinations of primitive operations.

For example:

- a scheme may be represented by repeated ECDSA verification plus hashing
- another scheme may be represented by ECDH plus hashing
- "our scheme" may use hash-based ZKP proxy, ECDSA-based TEE-attestation proxy, and hash-based Merkle verification proxy

This gives timing behavior for the main authentication burden without requiring full end-to-end reimplementation of each reference scheme.

### D. Fallback-based realism in the IoT benchmark

The IoT benchmark's `hybrid` backend improves realism:

- it uses real implementations whenever they are available
- it records fallbacks when they are not available
- it writes the operation sources into the CSV output

That means the output already tells the reader whether a result came from:

- a real primitive
- a proxy primitive
- a simulated fallback

## 5. Best Way to Describe This in Your Thesis or Report

You can describe the benchmark like this:

> The benchmark uses a hybrid evaluation methodology. The end-to-end demo path uses real cryptographic operations including AES-GCM, ECDSA, ECDH, and HKDF, with `Demo_v.3` further adding real SQLite persistence and local Ganache/Solidity audit execution. For broader scheme comparison, the benchmark uses measured primitive-cost modeling and proxy implementations for components such as PRE transformation, TEE attestation, ZKP, and blockchain verification when full production-grade implementations are outside the scope of the prototype.

An even shorter version:

> Real cryptography is used for the core data-protection workflow, while simulation and proxy modeling are used for large-scale comparative benchmarking and for components not yet implemented as full production services.

## 6. How TEE and CP-ABE Work in This Repository

This repository includes TEE and CP-ABE mainly as benchmarked design components, not as full production implementations.

### A. How TEE works here

In this repository, TEE does not mean a real deployed SGX, TrustZone, or other hardware enclave.

Instead, the benchmark uses a TEE proxy model with this idea:

1. the IoT device encrypts the payload locally with symmetric cryptography
2. the device derives or prepares a data-encryption key
3. the device sends the key-handling step to a trusted edge-side component
4. that trusted component is represented in the benchmark as a `tee_abe_call`

In [IoT/iot_benchmark_v.4.2_raspi/bench_03_encryption.py](/home/terios/Cloud_project/Experiment/IoT/iot_benchmark_v.4.2_raspi/bench_03_encryption.py), `OurScheme_Encrypt` describes this as:

- local payload encryption on the device
- one ZKP-related operation
- one `tee_abe_call` for the protected ABE-related step

The important point is that the TEE cost is treated as a constant boundary cost from the device point of view. The code comments explicitly say the ABE work is assumed to happen inside the TEE, so the device does not pay a per-attribute ABE computation cost in this model.

### B. What the `tee_abe_call` actually does

The exact behavior depends on the active backend.

In the `simulated` backend:

- `tee_abe_call` is only a short hash-loop placeholder
- it represents enclave-boundary overhead in a lightweight way

In the `real-python` backend:

- the repository still does not use a hardware enclave
- instead, it uses real cryptographic operations as a proxy workload

That proxy workload does:

1. ECDSA signature verification
2. ECDH shared-secret derivation
3. HKDF key derivation
4. AES-GCM encryption of a short key payload

So the TEE part is best understood as:

- not real enclave attestation
- not real secure-enclave execution
- but a near-real protected-key-handling cost model using actual crypto primitives

### C. How CP-ABE works here

CP-ABE is also not fully implemented as a complete encryption system in this repository.

The benchmark uses CP-ABE mainly as an attribute-dependent cost model.

The basic idea is:

1. access control depends on attributes
2. more attributes should increase the cryptographic cost
3. the benchmark estimates that cost using per-attribute primitive operations

This is why most benchmark results are plotted against `num_attributes`.

### D. Where CP-ABE appears in the code

The clearest example is [IoT/iot_benchmark_v.4.2_raspi/bench_03_encryption.py](/home/terios/Cloud_project/Experiment/IoT/iot_benchmark_v.4.2_raspi/bench_03_encryption.py).

For reference scheme `Ref20_Encrypt`:

- the code labels it as `Partial CP-ABE`
- the cost is modeled by `num_attrs` ECC point multiplications
- this represents attribute preparation work performed on the device

So in this benchmark, CP-ABE is not implemented as:

- a full access tree or access policy engine
- a real CP-ABE ciphertext construction
- a real CP-ABE secret key generation and decryption library

Instead, it is represented as:

- per-attribute cryptographic workload
- enough to benchmark scaling behavior as the number of attributes increases

### E. Relationship between TEE and CP-ABE in our scheme

For the proposed scheme in this repository, the intended division is:

- symmetric payload encryption is done on the device
- expensive or sensitive ABE-related handling is conceptually offloaded to the edge-side TEE
- the device therefore measures only one protected `tee_abe_call`, not full per-attribute CP-ABE execution locally

This is different from the reference CP-ABE style benchmark, where the attribute-related cost is counted directly on the device side.

So the design idea is:

- CP-ABE-like policy protection exists at the architecture level
- TEE is used to hide or offload that cost from the constrained device
- the repository benchmarks that using a proxy TEE boundary model

### F. Most accurate one-paragraph explanation

You can describe it like this:

> In this repository, TEE and CP-ABE are represented as benchmarked architectural components rather than full production implementations. The TEE is modeled as a protected edge-side boundary using either simulated overhead or a proxy workload built from real ECDSA, ECDH, HKDF, and AES-GCM operations. CP-ABE is represented as attribute-dependent cryptographic cost, where the workload scales with the number of attributes, but the repository does not implement a complete CP-ABE encryption/decryption engine or hardware enclave.

## 7. Final Classification

### Real implementation

- AES-GCM encryption and decryption
- ECDSA signing and verification
- ECDH shared-secret derivation
- HKDF key derivation
- AES-GCM key wrapping
- receiver-side decryption
- SQLite persistence in `Demo_v.3`
- local Ganache/Solidity audit execution
- several primitive benchmarks with real local libraries

### Simulation or proxy implementation

- full PRE protocol is replaced by PRE-like key wrapping
- TEE attestation is represented by proxy cryptographic verification
- ZKP in some benchmarks is represented by proxy logic
- blockchain verification in some benchmarks is represented by hash/Merkle proxy operations
- patient identity, requester identity, and policy semantics are simplified
- some primitives fall back to simulated hash-loop workloads when unavailable

## 8. Bottom Line

This benchmark should be described as a hybrid prototype benchmark.

It uses real implementation where the repository already has executable and measurable components, especially for:

- encryption
- signing
- key exchange
- key wrapping
- decryption
- local persistence
- local blockchain audit

It uses simulation or proxy modeling where the goal is:

- comparing schemes from the literature
- estimating cost of hard-to-deploy components
- approximating full PRE, TEE, ZKP, or blockchain infrastructure without claiming a complete production deployment

That is the clearest and most accurate way to explain both the real implementation and the simulation used in this benchmark.
