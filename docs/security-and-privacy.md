# Security and privacy

> OncoInterpret is **research software**. It has not been assessed against HIPAA, GDPR, ISO 27001, IVDR/FDA or any clinical-software standard. Use it with real patient-derived data only after your own security, privacy and regulatory review.

## Controls implemented
| Area | Control |
|---|---|
| Authentication | scrypt password hashing (N=2¹⁵, r=8, p=1, per-user salt, constant-time verify); HS256 JWT (stdlib; `alg=none`/forgery rejected, expiry enforced); 12-char minimum + repetition check; generic login failure (no enumeration, timing-equalized for unknown users); lockout after 5 failures for 15 min; per-IP rate limit |
| Authorization | RBAC per endpoint + project-scoped queries; objects outside scope → 404; admin-only user/audit/job endpoints; raw exports need `export:download` |
| Input handling | pydantic models with `extra="forbid"`; file content sniffing; size cap enforced while streaming; server-generated storage keys + path-containment check; LIKE wildcards escaped; subprocess calls use argument lists only (never a shell) |
| Secrets | none in the repository; `.env` generated with random values (mode 600) and git-ignored; production refuses to start without `ONCO_SECRET_KEY` (≥ 32 chars); CI runs gitleaks |
| Transport/browser | CORS allow-list; security headers on the web app (nosniff, frame deny, referrer policy, permissions policy); report preview served with `default-src 'none'; sandbox` CSP and rendered in a sandboxed iframe; API responses `Cache-Control: no-store` |
| Auditability | append-only audit log (PostgreSQL trigger) for login success/failure, user changes, uploads, validation, analysis create/retry, report generate/download/preview, review/notes; no genomic content or filenames |
| Supply chain | dependency ranges (lockfiles to be generated on first install: `make lock-api`, `npm install`); CI: pip-audit, npm audit, Trivy FS, gitleaks |
| Containers | non-root users, ports bound to 127.0.0.1, healthchecks |

## Privacy rules for users
* Use **pseudonymous** case/sample codes. Never enter names, dates of birth, MRNs or other direct identifiers in case codes, notes or file names.
* Files named by users are display-only and are never written to logs/audit.
* The synthetic dataset is fictional; no real patient data is bundled anywhere.

## Known gaps / your responsibility before real data
* JWT is held in `sessionStorage` (XSS-sensitive): prefer an httpOnly-cookie session behind your own gateway for production, and serve everything over HTTPS (TLS is **not** terminated by this compose file).
* The rate limiter and lockout are per-process; use a gateway/Redis-backed limiter for multiple API replicas.
* No encryption at rest, no key management, no malware scanning of uploads, no SSO/MFA, no automatic session revocation. Storage is local-disk (S3-compatible storage with signed URLs is a planned alternative).
* Retention/deletion/subject-rights procedures are not implemented.
* The build environment could not run the API, so **the security tests (`apps/api/tests`) have been written but not executed by the authors**: run `make test-api` before trusting any of this (see `docs/VERIFICATION_STATUS.md`). The password/JWT/RBAC/rate-limit primitives **were** executed and pass (`tests/test_pure_core.py`).
