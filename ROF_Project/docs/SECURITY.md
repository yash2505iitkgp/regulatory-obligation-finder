# Security and production-readiness status (honest)

| Control | Implemented in code | Needs deployment / not done |
|---|---|---|
| Authentication / authorization | Token auth (SHA-256 hashed tokens), roles viewer/operator/admin, owner check on every session route (`Service.authorize`), per-user tenant folders | SSO / OIDC, token rotation, rate limiting |
| CSRF / sessions | Double-submit CSRF token on every state-changing browser request; cookies HttpOnly + SameSite=Strict (+ Secure when `ROF_SECURE_COOKIES=1`); token moved out of the URL | Session expiry policy |
| Uploads | Allowed extensions, size limit (5 MB/file, 25 MB/request, 20 files), NUL/magic-byte/encoding checks, duplicate detection, path-traversal blocked | Antivirus scanning |
| Headers | CSP with per-response nonces, X-Frame-Options DENY, nosniff, no-referrer, no-store, HSTS when secure | TLS termination (see `deploy/`) |
| Encryption in transit | - | Run behind HTTPS (Caddy example in `deploy/`) |
| Encryption at rest | Uploaded source documents are Fernet-encrypted when `ROF_DATA_KEY` is set (`python -m rof keygen`) | Profiles/results/audit are NOT encrypted by the app: use an encrypted volume; key management (KMS/vault) |
| Audit | Hash-chained `audit.jsonl` (tamper-evident), resolutions log old/new value + user + time, owner overrides logged, `rof audit-verify` | Append-only/WORM storage for real tamper-proofing |
| Retention | End-session deletes everything; `--retention-days` purges expired sessions (tested) | Customer retention policy values |
| LLM data handling | Only local models (<= 1B parameters, approved list); no hosted provider, so documents never leave the machine; prompts treat documents as data; outputs schema-validated | Confirm the 1B reading (D-15) |
| Accessibility | Semantic HTML, labels, captions, skip link, lang, contrast token check, keyboard-reachable filters (automated static tests) | No screen-reader or formal WCAG 2.1 AA audit has been performed - conformance is NOT claimed |

This is an engineering status note, not a penetration test or certification.
