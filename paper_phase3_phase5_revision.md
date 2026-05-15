## Suggested manuscript revisions for `Cross_Domain_Bilateral_Access_Control__6G-latest.pdf`

### Phase 3 title

Replace the Phase 3 title with:

`Phase 3: 6G-Native Bilateral Authentication with Reusable Token-Based Trust Revalidation`

### Phase 3 opening paragraph

Replace the opening Phase 3 paragraph with:

`This phase establishes secure bilateral trust between the requester and the IoT Data Owner (DO) before ciphertext admission, batching, delegation, or cross-domain retrieval is permitted. Unlike conventional unilateral access-control schemes that authenticate only the requester, the proposed framework enforces bilateral authentication, where both entities must be simultaneously validated under context-aware security policies. To reduce repeated authentication overhead in dynamic 6G environments, the framework additionally introduces a TEE-sealed reusable bilateral session token. Once full authentication succeeds, this token enables lightweight trust revalidation within the same authorized window and service context without repeating complete VC verification, ZKP verification, and device attestation for every subsequent request.` 

### Phase 3 token-generation paragraph

Use this version for the token-generation explanation:

`If bilateral authorization succeeds, the enclave issues a reusable bilateral session token`

`T_oku <- Sign_TEE(ID_DID_u, W_t, Sigma, AuthMode, phi_mob, T_DO, ts, exp).`

`The token is window-bound, service-bound, mobility-bound, and trust-bound. Therefore, for subsequent requests within the same valid context, the enclave can invoke a fast token-reuse validation procedure instead of re-executing the full authentication pipeline. This design significantly reduces authentication latency while preserving strong security guarantees for large-scale cross-domain 6G IoT access.`

### Phase 3 algorithm note

If you want a one-line description before Algorithm 1, use:

`Algorithm 1 summarizes the bilateral authentication workflow together with the reusable token fast-revalidation path.`

---

### Phase 5 title

Replace the Phase 5 title with:

`Phase 5: Cross-Domain Secure Search with Cache-Assisted Window-Bound Ciphertext Transformation`

### Phase 5 opening paragraph

Replace the opening Phase 5 paragraph with:

`After secure batch construction in Phase 4, the system proceeds to cross-domain retrieval and delegated access. In this phase, an authenticated requester performs privacy-preserving search over the encrypted index and obtains delegated access to the protected batch key through an optimized proxy-assisted transformation mechanism. Unlike conventional cloud retrieval approaches that expose search patterns or require expensive per-ciphertext re-encryption, the proposed framework realizes a token-bound, window-consistent, and cache-assisted delegated retrieval workflow. In particular, the Proxy Gateway (PG) performs lightweight window-bound ciphertext transformation and reuses cached delegated ciphertexts whenever possible, significantly reducing repeated cross-domain delegation overhead under bursty or repeated access requests.`

### Phase 5 search-and-transform paragraph

Use this version in the proxy-processing part:

`Upon receiving the authenticated query, the Proxy Gateway first verifies token validity, freshness, nonce uniqueness, and window consistency. It then performs secure matching over window-bound encrypted index tokens to identify the authorized batch set. For each matched batch, the PG derives a lightweight window-bound delegation context and checks whether a delegated ciphertext for the tuple (T_oku, BID_j, W_t) already exists in the cache. If a cached delegated ciphertext is found, the PG directly reuses it. Otherwise, the PG performs a lightweight window-bound ciphertext transformation and stores the resulting delegated ciphertext in the cache until token expiration or window expiration. By combining cache reuse with window-bound ciphertext transformation, the framework minimizes repeated proxy-side delegation work while preserving token binding, window consistency, and cross-domain access correctness.`

### Phase 5 optimization emphasis

If you want a stronger optimization sentence near the end of Phase 5, use:

`This optimization shifts the proxy workload from repeated full delegation toward cache-assisted reuse and lightweight per-window transformation, thereby improving scalability, reducing latency, and lowering cross-domain processing cost when multiple authorized ciphertexts share the same delegation window.`

---

### Short replacement sentences

If you only want minimal edits, these two single-sentence replacements are enough:

`Phase 3 introduces a TEE-sealed reusable bilateral session token that enables lightweight authentication revalidation for repeated requests within the same authorized window and service context.`

`In Phase 5, the Proxy Gateway performs lightweight window-bound ciphertext transformation and reuses cached delegated ciphertexts whenever possible, significantly reducing repeated cross-domain delegation overhead.`
