# Consolidated Demo (Demo v3)

This is the unified, production-ready demo combining all capabilities from previous versions.

## What Is Real

- **XChaCha20-Poly1305** payload encryption
- **ECDSA** signing and verification  
- **ECDH + HKDF + XChaCha20-Poly1305** key wrapping
- **Receiver-side decryption**
- **SQLite persistence** for run history and phase records
- **Local Ganache + Solidity** audit trail for blockchain-backed evidence
- **Browser UI** for visualization of cross-domain workflow

## What Is Still Simplified

- Patient identity and requester identity are simulated
- Policy logic is simplified
- The two domains (A and B) are simulated within one prototype server
- Cross-domain step is PRE-like key wrapping, not full PRE protocol
- Blockchain stores hashes and audit events, not plaintext medical data
- This is not a TEE or full SSI/VC/ZKP implementation

## How To Run

### Command-line demo
```bash
python demo_workflow.py --input demo_input.txt --output /tmp/demo_output
```

### Browser-based demo with blockchain audit trail
```bash
python patient_demo_server.py
# Open http://127.0.0.1:8030 in your browser
```

## File Structure

- `demo_workflow.py` - Core cryptographic workflow (keygen, encrypt, authorize, wrap, decrypt)
- `patient_demo_server.py` - HTTP server with browser UI and blockchain integration
- `persistence.py` - SQLite database for run history
- `blockchain_bridge.py` - Python/JavaScript bridge to Ganache blockchain
- `blockchain_audit.js` - Solidity contract for audit logging
- `docs/` - Detailed documentation and guides

## Consolidated From

- **Demo v1** → Core workflow (demo_workflow.py)
- **Demo v2** → Added browser UI and patient scenario
- **Demo v3** → Added SQLite persistence and blockchain audit trail

This consolidated version uses **Demo v3** as the foundation with all previous improvements integrated.
