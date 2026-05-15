# Full Implementation Roadmap

This document describes how to evolve the current experiment codebase into a more complete end-to-end implementation.

The current repository is a research prototype. It is strong for benchmarking and functional demonstration, but it is not yet a deployed system with persistent storage, separated services, and integrated infrastructure.

## Current State

The repository currently provides:

- phase-based experiment scripts
- a small functional demo
- measured cryptographic primitives
- local Ganache blockchain benchmarking
- PRE-like proxy transformation via key wrapping

The repository does not yet provide:

- a persistent database
- service-to-service APIs
- long-lived user/device/domain records
- production-style identity management
- integrated storage for encrypted files and metadata
- full deployment orchestration

## Goal

The goal is to transform this repository from an experiment-first prototype into a full workflow implementation that supports:

1. registration and identity management
2. encryption and upload
3. edge authentication and authorization
4. cross-domain delegation or transformation
5. blockchain-backed audit and policy interaction
6. receiver-side access and decryption

## Target Architecture

A practical target architecture for this project is:

- `device-service`
  Handles device registration, key association, encryption requests, and payload upload.

- `auth-service`
  Verifies device requests, checks policy, and issues authorization decisions.

- `cross-domain-service`
  Handles delegation validation, PRE or PRE-like key transformation, and recipient delivery logic.

- `blockchain-service`
  Wraps smart contract interaction for policy lookup, authorization state access, and audit logging.

- `storage-service`
  Stores encrypted payloads and related metadata.

- `database`
  Stores users, domains, devices, policies, authorizations, wrapped keys, and audit records.

- `frontend` or `demo-ui`
  Optional dashboard to show the system flow phase by phase.

## Implementation Levels

### Level 1: Persistent Prototype

This level converts the current script-based flow into a persistent system while keeping the present cryptographic design mostly unchanged.

Main objectives:

- add a database
- split the demo flow into separate services or modules
- replace in-memory passing with API calls and stored records
- store encrypted files and metadata persistently
- preserve current benchmark and demo capabilities

Recommended outputs:

- REST API for each major phase
- database-backed audit records
- persisted ciphertext and authorization artifacts
- reproducible end-to-end execution

### Level 2: Scheme Alignment

This level upgrades the implementation so it more closely matches the full scheme.

Main objectives:

- replace simplified PRE-like key wrapping with a fuller PRE implementation if available
- connect blockchain operations directly into the authorization workflow
- add revocation, expiration, and replay protection
- strengthen identity and domain trust handling
- keep both database and blockchain-backed audit trails aligned

Recommended outputs:

- stronger mapping between design and implementation
- clearer thesis justification for each scheme component
- more realistic cross-domain access control behavior

### Level 3: Deployment-Ready System

This level focuses on usability, deployment, testing, and demonstration quality.

Main objectives:

- containerize services with Docker
- add dashboards or admin tools
- add monitoring and logging
- add automated testing
- add deployment scripts
- optionally move from only local Ganache to a testnet environment

Recommended outputs:

- thesis demo environment
- repeatable deployment
- maintainable multi-service project structure

## Suggested Phase Separation

The full implementation should separate the system into these functional phases:

1. Device registration phase
2. User and domain enrollment phase
3. Key generation and key management phase
4. Data encryption and upload phase
5. Edge authentication phase
6. Policy evaluation and authorization phase
7. Cross-domain delegation or re-encryption phase
8. Blockchain audit and policy recording phase
9. Receiver access and decryption phase

## Recommended Database Design

Start with a small relational database such as PostgreSQL or SQLite for development.

Suggested tables:

- `users`
- `domains`
- `devices`
- `device_keys`
- `policies`
- `encrypted_files`
- `authorization_requests`
- `authorizations`
- `delegations`
- `wrapped_keys`
- `audit_logs`
- `blockchain_transactions`

Suggested responsibilities:

- `users`
  Store requester, owner, and administrator identities.

- `domains`
  Store domain relationships and trust metadata.

- `devices`
  Track registered IoT devices and ownership.

- `device_keys`
  Track public keys, key identifiers, rotation timestamps, and status.

- `policies`
  Store access policy definitions and version history.

- `encrypted_files`
  Store ciphertext metadata, hashes, storage path, and linked policy.

- `authorization_requests`
  Store incoming access requests and verification state.

- `authorizations`
  Store allow or deny decisions and signatures.

- `delegations`
  Store cross-domain approval, receiver metadata, and validity windows.

- `wrapped_keys`
  Store transformed key packages or PRE output metadata.

- `audit_logs`
  Store application audit entries.

- `blockchain_transactions`
  Store transaction hash, action type, and sync state.

## Recommended API Surface

The first API version can be simple.

Suggested endpoints:

- `POST /devices/register`
- `POST /files/encrypt`
- `POST /files/upload`
- `POST /auth/request`
- `POST /auth/verify`
- `POST /auth/authorize`
- `POST /cross-domain/transform`
- `POST /audit/log`
- `GET /files/{id}`
- `POST /files/{id}/decrypt`

These do not need to be microservices immediately. A modular monolith is a good first step.

## Minimum Technology Stack

A practical stack for this repository is:

- backend: `FastAPI`
- database: `PostgreSQL` for full prototype, `SQLite` for early development
- ORM: `SQLAlchemy`
- storage: local filesystem first, object storage later
- blockchain: current `Ganache` setup first, optional testnet later
- crypto: reuse current Python cryptographic code where possible
- frontend: optional lightweight dashboard
- deployment: `Docker Compose`

## Recommended Build Order

Follow this order to reduce risk and reuse the current codebase effectively.

### Step 1: Preserve Core Crypto Logic

Keep the current cryptographic and benchmark logic as the trusted core. Do not rewrite everything at once.

Reuse:

- `demo/demo_workflow.py`
- `Cross_Domain/crossdomain/benchmark_pre.py`
- existing audit and result generation patterns

### Step 2: Add Persistent Storage

Add a database schema and move key artifacts from JSON-only output into persistent tables.

Store at least:

- ciphertext package metadata
- authorization package metadata
- wrapped key package metadata
- audit records
- file hashes

### Step 3: Split the Demo by Phase

Break the current demo workflow into callable modules or API handlers:

- registration
- encryption
- authorization
- cross-domain transform
- decryption

This is the first major step toward a full implementation.

### Step 4: Add API Endpoints

Expose each phase through HTTP APIs. This makes the flow observable and easier to demonstrate.

A modular monolith is enough at this stage.

### Step 5: Integrate Blockchain into the Workflow

Move blockchain from standalone benchmark mode into a real workflow role.

Examples:

- store or reference policy state on chain
- log authorization decisions to chain
- log access audit events to chain

Keep the local Ganache environment first for reproducibility.

### Step 6: Add Identity and Session Handling

Introduce:

- user roles
- domain membership
- device ownership
- access tokens or signed sessions
- revocation and expiration rules

### Step 7: Improve Scheme Fidelity

If the thesis requires closer design fidelity, replace the current PRE-like transform with a more formal PRE component.

If full PRE is not feasible, document clearly that:

- the scheme uses PRE conceptually
- the implementation uses a PRE-like authenticated key transform operationally

### Step 8: Add Demo and Deployment Tooling

Add:

- Docker Compose
- `.env` configuration
- startup scripts
- API documentation
- a small dashboard or demo UI

## What Is Needed Beyond the Current Repo

Compared with a benchmark-oriented research repository, a full implementation usually requires:

- persistent state management
- service boundaries
- database schema design
- API contract design
- error handling and retries
- access control and identity lifecycle management
- deployment automation
- operational logging and testing

## Suggested Folder Structure

One possible future structure is:

```text
Experiment/
├── services/
│   ├── device_service/
│   ├── auth_service/
│   ├── cross_domain_service/
│   ├── blockchain_service/
│   └── storage_service/
├── shared/
│   ├── crypto/
│   ├── models/
│   ├── schemas/
│   └── utils/
├── database/
│   ├── migrations/
│   └── seed/
├── frontend/
├── deployment/
│   ├── docker/
│   └── compose/
├── demo/
├── IoT/
├── Edge_Server/
├── Cross_Domain/
└── README.md
```

## Risks and Tradeoffs

As the project evolves, these tradeoffs should be explained clearly:

- a full implementation improves realism but takes much more engineering effort
- a local Ganache chain is useful for controlled measurement but does not represent public-chain latency
- a PRE-like transform is easier to reproduce than full PRE but is a weaker implementation claim
- microservices are not required early; a modular monolith is often better for a thesis prototype

## Thesis-Safe Positioning

Use this wording when describing the current repository:

> The current repository is an experimental prototype focused on validating the main cryptographic, authorization, and cross-domain workflow costs. A full implementation would require persistent storage, service-based orchestration, integrated blockchain workflow handling, and a production-style identity and deployment model.

Use this wording when describing the upgrade path:

> The roadmap toward full implementation begins with database integration and phase separation, then progresses to API orchestration, blockchain workflow integration, stronger scheme fidelity, and finally deployment-ready infrastructure.

## Practical Next Step

The best immediate next step is:

1. add a small backend framework such as FastAPI
2. create database tables for the current demo artifacts
3. split `demo_workflow.py` into phase-based API handlers
4. persist audit, authorization, and ciphertext metadata
5. connect local Ganache logging into the same flow

That gives a strong intermediate milestone: a full-flow prototype with persistent state, separated phases, and integrated audit.
