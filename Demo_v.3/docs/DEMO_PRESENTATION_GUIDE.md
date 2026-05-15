ha# Demo v3 Presentation Guide

## Purpose

This guide explains how to use `Demo_v.3` and how to present it clearly to a professor or committee.

The main message is:

> This is a research prototype that uses real cryptography, real database persistence, and a local blockchain audit path, while simulating the paper's main Domain A to Domain B workflow.

## What The Demo Shows

The demo models a healthcare cross-domain sharing scenario.

- `Domain A`
  local hospital, data owner side, IoT device side, and edge authorization side
- `Domain B`
  external requester side and receiver side
- `Bridge`
  cross-domain transfer boundary with audit evidence and PRE-like key wrapping

The demo shows:

1. patient telemetry is prepared in `Domain A`
2. the payload is encrypted with real AES-GCM
3. the request metadata is signed and verified with real ECDSA
4. the edge makes an allow or deny decision using simplified policy logic
5. if allowed, the data key is wrapped for the remote receiver using ECDH + HKDF + AES-GCM
6. if allowed, `Domain B` unwraps the key and decrypts locally
7. the run is stored in SQLite and audited through a local Ganache + Solidity path

## What Is Real

- AES-GCM payload encryption
- ECDSA signing and verification
- ECDH key agreement
- HKDF key derivation
- AES-GCM receiver-bound key wrapping
- receiver-side decryption
- SQLite persistence
- local Ganache / Solidity audit execution
- stored artifacts and hashes

## What Is Simulated Or Simplified

- patient identity and requester identity are simulated
- policy logic is simplified rather than full SSI / VC / ZKP verification
- the TEE is represented as a protected boundary snapshot, not real SGX / TrustZone
- the cross-domain step is PRE-like key wrapping, not a full formal PRE implementation
- the integrity proof is represented by a Merkle root over artifacts, not full proof-carrying retrieval

## How To Run The Demo

From the repository root:

```bash
python3 Demo_v.3/patient_demo_server.py
```

Then open:

```text
http://127.0.0.1:8030
```

## Recommended Live Demo Flow

### Run 1: Authorized case

Use:

- `Requester preset`: `Authorized AR: Cardiology Specialist`
- `Patient case`: `cardiology`

Expected outcome:

- authorization decision `allow`
- cross-domain transform `success`
- receiver decryption `success`
- output matches input `True`

### Run 2: Unauthorized case

Use:

- `Requester preset`: `Unauthorized AR: Research Visitor`
- `Patient case`: `cardiology`

Expected outcome:

- authorization decision `deny`
- cross-domain transform `denied`
- receiver decryption `skipped`
- output matches input `False`

## Suggested Speaking Script

### Opening

You can say:

> This demo is not claiming to implement every subsystem from the paper. Instead, it simulates the paper's main workflow while keeping the core cryptographic and audit path real.

### Page 1: Home page

Explain:

- the form represents a `Domain B` requester asking for data from `Domain A`
- requester presets let us trigger both allowed and denied flows quickly
- the recent-runs table shows route, requester, decision, result, and blockchain status

### Page 2: Run summary

Explain the top summary:

- patient case
- Domain A and Domain B
- requester
- match result
- blockchain status
- input and recovered hashes

Then explain:

- `Domain overview`
  maps the actors and responsibilities
- `Main workflow story`
  shows the bilateral flow in a presentation-friendly order
- `Process timeline`
  shows the real step-by-step evidence and timings

### Persistence section

Explain that the demo stores:

- high-level run row
- patient snapshot
- request context
- policy snapshot
- lifecycle events
- integrity snapshot
- TEE boundary snapshot

### Integrity explanation

You can say:

> To get closer to the paper's integrity story, the demo computes a Merkle root over stored artifacts and records it in the database and audit record. This is still a simplified version, but it makes integrity anchoring visible and explainable.

### TEE explanation

You can say:

> We do not claim real hardware TEE execution here. Instead, the demo makes the protected edge boundary explicit by recording which operations are conceptually handled inside the MEC / TEE layer.

### Simulation explanation

If your professor asks how the simulated part is done, say:

> For each heavy paper component, we keep its workflow purpose but replace the implementation mechanism with a smaller stand-in. For example, SSI / VC / ZKP is represented by structured requester attributes and policy checks, TEE is represented by a protected-edge boundary snapshot, PRE is represented by receiver-bound key wrapping, and integrity proof is represented by a Merkle root over stored artifacts.

## Best High-Level Explanation

If you need a short explanation:

> Domain B submits a request, Domain A encrypts and evaluates policy, the bridge records evidence and prepares receiver-bound key material if approved, and Domain B decrypts locally only when authorization succeeds.

## Questions You May Get

### Is this a full implementation of the paper?

Answer:

> No. It is a prototype aligned to the main workflow of the paper. The real cryptography, database persistence, and local blockchain audit are implemented, while SSI / VC / ZKP, hardware TEE, and full PRE remain simplified or simulated.

### Why is the TEE simulated?

Answer:

> The goal of this prototype is to show workflow logic and security boundaries clearly without requiring enclave deployment complexity. So the demo records the TEE boundary explicitly and keeps the crypto path real.

### Why use PRE-like key wrapping?

Answer:

> It preserves the main operational idea of receiver-bound cross-domain transformation while staying reproducible inside the prototype.

## Final Thesis-Friendly Summary

> The demo provides a credible end-to-end prototype of cross-domain bilateral access control using real payload protection, real authorization evidence, database-backed persistence, and local blockchain-backed audit, while clearly labeling the parts that remain simulated or simplified relative to the full paper design.
