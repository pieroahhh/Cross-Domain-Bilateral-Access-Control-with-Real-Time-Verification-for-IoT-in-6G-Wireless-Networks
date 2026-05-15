# Experiment Real vs Simulated Guide

## Purpose

This guide explains how the experiment and demo were conducted, which parts are real, which parts are simulated, and how the current prototype maps to the larger paper.

## Overall Method

The project uses a mixed evaluation approach:

- real cryptographic execution for the core payload and authorization flow
- real local persistence and local blockchain audit in `Demo_v.3`
- measured primitive-based or proxy-based modeling for the larger benchmark architecture
- explicit labeling of simplified or simulated parts

This means the project is neither fully simulated nor fully production-deployed. It is a research prototype with real building blocks and controlled simplifications.

## Main Repository Structure

- `demo/`
  functional crypto workflow
- `Demo_v.3/`
  stronger end-to-end prototype with UI, database, and blockchain audit
- `IoT/iot_benchmark_v.4.2_raspi/`
  device-side benchmark
- `Edge_Server/auth_dashboard(1)/`
  edge authentication benchmark
- `Cross_Domain/crossdomain/`
  cross-domain and blockchain benchmark

## What Is Real

### 1. Real cryptography

The implemented crypto path uses real libraries and real runtime execution:

- ECC key generation on `SECP256R1`
- ECDSA signing and verification
- AES-GCM encryption and decryption
- ECDH shared-secret derivation
- HKDF key derivation
- AES-GCM key wrapping for the receiver

In `Demo_v.3`, this means:

1. patient data is serialized
2. the payload is encrypted with AES-GCM
3. request metadata is signed with ECDSA
4. the edge verifies and signs an authorization decision
5. the receiver-bound wrapped key package is generated
6. the receiver decrypts locally if authorized

### 2. Real local persistence

The prototype stores run evidence in SQLite:

- `runs`
- `phase_events`
- `artifacts`
- `patient_snapshots`
- `request_contexts`
- `policy_snapshots`
- `lifecycle_events`
- `integrity_snapshots`
- `tee_snapshots`

This makes the demo inspectable and reproducible rather than only in-memory.

### 3. Real local blockchain audit

The prototype uses a local Ganache + Solidity path to record:

- policy storage
- authorization storage
- per-phase audit logging

This is a real local blockchain execution path, not a public deployment.

### 4. Real denied and allowed policy flows

The demo now produces both:

- allowed runs
- denied runs

Unauthorized requesters do not receive wrapped key material, and the receiver-side decryption step is skipped.

## What Is Simulated Or Simplified

### 1. SSI / VC / ZKP

The paper describes requester-side privacy-preserving authentication using SSI, Verifiable Credentials, and zero-knowledge proofs.

The prototype does not fully implement that stack.

Instead, it uses:

- requester name
- requester domain
- requester role
- case-driven policy rules
- explicit allow or deny reasoning

So the demo simulates the authorization semantics, not the full credential infrastructure.

### 2. TEE

The paper places sensitive edge operations inside a MEC-based TEE.

The prototype does not use hardware SGX, TrustZone, or another deployed enclave.

Instead, it:

- marks the edge boundary explicitly
- records a `tee_snapshot`
- documents protected operations, inputs, and outputs
- treats plaintext exposure as disallowed in the model

So this is a simulated TEE boundary with real supporting crypto, not hardware attestation.

### 3. PRE

The paper uses a proxy-assisted delegation or PRE-style transformation.

The prototype does not implement a full formal PRE construction.

Instead, it uses a PRE-like operational substitute:

1. verify authorization
2. derive receiver-bound shared material with ECDH
3. derive a wrapping key with HKDF
4. wrap the AES data key with AES-GCM
5. let the receiver unwrap locally

This preserves the main workflow idea while remaining practical for the prototype.

### 4. Integrity and completeness

The paper discusses Merkle-tree-based verification and blockchain anchoring.

The prototype adds:

- artifact hashes
- a Merkle root over stored artifacts
- local blockchain anchoring of policy and authorization data

This is closer to the paper than a plain file dump, but it is still not a full proof-carrying retrieval system.

## How We Do The Simulated Parts

The simulation approach is not random substitution. For each paper component that is too heavy to fully deploy in this prototype, we keep its workflow purpose and security role, then replace it with a smaller stand-in that we can explain clearly.

### 1. Identity simulation

Instead of full SSI, VC, and ZKP:

- the requester is represented by name, domain, role, and implied specialty
- these values are carried in the request context
- the edge checks them against case policy

So the simulation preserves the meaning of attribute-based authorization, even though it does not deploy a full decentralized credential system.

### 2. Policy simulation

Instead of full proof-based policy satisfaction:

- the demo builds a structured policy with allowed domains, allowed roles, and required specialty
- the edge evaluates those fields directly
- the system stores the exact denial reasons

So the simulation preserves the allow or deny decision logic in a simpler form.

### 3. TEE simulation

Instead of real SGX or TrustZone execution:

- the demo defines a conceptual protected-edge boundary
- the `tee_snapshot` records what is treated as protected input, protected operation, and protected output
- plaintext exposure is modeled as disallowed

So the simulation preserves the architectural role of the TEE, even though the enclave itself is not hardware-backed.

### 4. PRE simulation

Instead of a full formal proxy re-encryption construction:

- the edge verifies authorization
- the edge derives receiver-bound shared material using ECDH
- the edge derives a wrap key with HKDF
- the AES data key is wrapped with AES-GCM for the receiver
- the receiver unwraps locally

So the simulation preserves the paper's main cross-domain idea: the receiver can decrypt only when the transfer step prepares receiver-specific protected key material.

### 5. Integrity simulation

Instead of a full proof-carrying retrieval protocol:

- each artifact is hashed
- a Merkle root is computed over the artifact set
- the result is stored in the database and included in the audit trail

So the simulation preserves the visible integrity-anchor concept from the paper in a smaller and more demo-friendly form.

### 6. Domain simulation

Instead of deploying separate systems for each administrative domain:

- one prototype server presents Domain A, bridge, and Domain B views
- the lifecycle states make the cross-domain transitions explicit
- the UI still walks through request, decision, transfer, and access as distinct stages

So the simulation preserves the paper's two-domain workflow even though the infrastructure is consolidated for demonstration.

## How The Experiment Was Conducted

### Functional demo path

For the demo:

1. choose a patient case
2. choose an external requester profile
3. generate keys
4. encrypt payload
5. verify and authorize or deny at the edge
6. if allowed, wrap key material for the receiver
7. if allowed, decrypt at the receiver
8. store artifacts, snapshots, lifecycle, integrity, and TEE-boundary records
9. write blockchain audit data through the local Ganache path

### Benchmark path

For the broader experiment:

- some primitives are measured directly
- some higher-level scheme components are represented by controlled proxies
- the prototype explicitly distinguishes between real measurements and approximated components

This is why the repository is best described as:

> a mixed real-and-simulated research prototype

## How To Explain The Real vs Simulated Split

Use this statement:

> The prototype keeps the core cryptographic data path, persistence layer, and local blockchain audit real. Components such as SSI / VC / ZKP, hardware TEE, and full PRE are represented through simplified logic or proxy-modeled boundaries so the main workflow can be demonstrated clearly without claiming a full production deployment.

## Best Short Summary

If you need a short version:

> The experiment combines real cryptographic execution, real SQLite persistence, and real local blockchain audit with carefully labeled simulated components for TEE, SSI / VC / ZKP, and PRE-level orchestration.

## Why This Is Still Defensible

This approach is defensible because:

- the real security-critical crypto path is not mocked
- the system records persistent evidence
- the audit trail is inspectable
- the simulated parts are clearly labeled rather than hidden
- the prototype demonstrates the paper's main workflow without overstating implementation completeness

## Final Summary

> Our experiment was conducted as a hybrid prototype. The end-to-end demo uses real cryptographic operations, real database-backed evidence, and a real local blockchain audit path. At the same time, more infrastructure-heavy paper components such as full SSI / VC / ZKP, hardware TEE, and formal PRE are represented through explicit simulated or proxy-modeled layers so the system remains reproducible, explainable, and suitable for academic demonstration.
