# Eight-phase completion status

This checklist separates two very different things: **work finished and verified locally**, and **work that can only be verified on a deployed host and is intentionally left to the owner**.

Nothing in this project has been deployed. No hosting account, provider credential, private reference repository, or public URL was created. No Git history was rewritten and no force-push was performed. Where a claim could not be tested locally, it is marked unverified rather than assumed.

Scope has not grown: the application is still upload → parse → deterministic validation → reference retrieval → AI review → display, with a shared member password and a static anonymous demo. No accounts, registration, dashboards, scores, analytics, review history, or document management were added.

| Phase | Local status | Deferred to the owner |
| --- | --- | --- |
| 1. Audit | Complete | — |
| 2. Deployment refactor (Vercel) | Complete | Cloud build, cold start, peak memory, bundle size |
| 3. Security / member access | Complete | Live cookie behavior across real instances |
| 4. Anonymous demo | Complete | — |
| 5. UI | Complete | — |
| 6. Git privacy | Complete for the current index and the source export | Publishing the new repository; old history stays private |
| 7. README / documentation | Complete | Updating notes with real hosted results |
| 8. Verification | Local suite passing | Hosted smoke checks, live provider quality |

## 1. Audit — complete

The existing pipeline, PDF parser, deterministic validator, Chroma collection, dependency tree, privacy exposure, and Git history were examined before any change. The audit found 41 confidential PDFs, 41 parser reports, and 5 Chroma artifacts tracked in Git.

Existing owner fixes to the parser and validator were identified and preserved rather than rewritten. Specifically: signature role/position validation stays disabled, the signature-location check stays active, and Meeting Result still warns below three points while accepting more than three. These behaviors were deliberately not "corrected."

## 2. Deployment refactor for Vercel — locally complete

The initial refactor targeted Render. After the owner changed the target, the code was reworked for Vercel and the local tests for it pass.

What changed:

- `index.py` exports the FastAPI app at a Vercel-supported entrypoint.
- Root `requirements.txt` lists the pinned runtime dependencies directly, mirroring `backend/requirements.txt` because Vercel's dependency discovery cannot follow an include directive; a test asserts the two never drift. `.python-version` pins 3.12.
- `vercel.json` sets the FastAPI framework preset, the public model build command, `maxDuration: 300`, and `excludeFiles` covering data, output, tests, docs, `.env`, `.git`, PDFs, databases, virtualenvs, and caches.
- `.vercelignore` restricts CLI source uploads to an explicit allowlist.
- `render.yaml` was deleted. `Dockerfile` moved to Python 3.12 and remains an optional local/container path only.
- Serverless mode is selected by `APP_RUNTIME=vercel`, with `APP_ENV=production` enabling Secure cookies. Vercel's `VERCEL`/`VERCEL_ENV` markers are detected as well, but they are opt-in per project, so a deployment sets both variables explicitly instead of relying on them. Blank values are treated as unset.
- The private bundle path is forced to temporary scratch storage on serverless runtimes; the public model defaults to `model_assets/`.
- Upload size is clamped to 4 MiB on serverless, below the platform's 4.5 MB request-body cap. The UI reads the effective limit from the login/session response.
- Review work runs in a single-worker `ThreadPoolExecutor` on serverless and a single-worker `ProcessPoolExecutor` locally.

Verified locally: `vercel.json` validates against Vercel's published schema at the instance level using `jsonschema.Draft7Validator`; `.vercelignore` was checked with the npm `ignore` package, confirming 11 required paths included and 10 private or unneeded paths excluded; 36 runtime dependency wheels exist for Linux CPython 3.12.

Not verified: the hosted build itself. Full schema self-validation failed on a public meta-schema mismatch, which is a tooling artifact and **not** evidence of a successful cloud build. Local tests ran on Windows Python 3.14; Linux Python 3.12 was confirmed only for wheel availability. See [deployment.md](deployment.md).

## 3. Security and member access — locally complete

The shared member password is checked server-side with a timing-safe digest comparison and is never sent to the browser. Session cookies are HttpOnly, SameSite=Strict, and Secure in production and on Vercel.

Serverless deployments use `SignedMemberGate`: a four-hour HMAC-signed cookie whose key is derived from the member password with domain separation, so any instance can validate it across cold starts. Local process mode keeps revocable opaque token digests in bounded memory.

Unauthenticated review requests are rejected before the request body is read. Origin checks, explicit CORS, bounded bodies, PDF signature checks, a 50-page processing limit, and per-instance login throttling are in place.

Documented limits rather than fixed: logout clears the browser cookie but cannot individually revoke a copied signed token, which stays valid until expiry or `MEMBER_PASSWORD` rotation. Login throttling and review admission control are per instance, not global across Vercel's fleet. These are deliberate consequences of having no session database, and they are stated in [privacy.md](privacy.md) and [deployment.md](deployment.md) rather than overstated as fleet-wide protection.

## 4. Anonymous demo — complete

The anonymous view shows a fully fictional document and a static example review. It performs no upload, calls no API route, touches no reference data, and consumes no AI credits. Browser testing confirmed zero `/auth` and `/review` requests during the demo flow.

## 5. UI — complete

`frontend/index.html`, `styles.css`, `app.js`, and `demo.js` implement the access, password, upload, loading, error, result, and demo views with no framework, no CDN JavaScript, no external fonts, and no analytics. Result data is rendered with `textContent`, so injected HTML appears as literal text. Layout was checked at 320, 375, 768, and 1440 px.

## 6. Git privacy — locally complete

All 87 previously tracked private files (41 PDFs, 41 parser reports, 5 Chroma artifacts) were removed from the Git index with `git rm --cached`. **Every local file was kept.** No PDF or database was deleted, and no `git reset` or `git checkout` was used to discard work.

**The original Git history still contains confidential data.** Untracking does not rewrite old commits. That repository must stay private, must not be force-pushed or rewritten without explicit instruction, and must not be forked or mirrored publicly.

The publication strategy is a source-only export with no `.git`. `scripts/export_public_source.py` copies an explicit file list and writes `release-manifest.json` with a SHA-256 per file, refusing to overwrite an existing destination. It also fails closed rather than publishing real credentials: a filled-in `.env.example`, or any release input repeating a secret or private identifier from the local `.env`, aborts the export. The current export lives in `output/public-release-vercel/`.

An older export in `output/public-release/` predates the Vercel finalization and is **not** the current release. Do not publish it as such.

Legacy diagnostic scripts that printed raw document content were disabled; backups remain only in ignored `output/legacy-tools/`. Use `scripts/check_local_documents.py` for aggregate-only counts with no filenames or content.

Remaining for the owner: creating the new repository and pushing the reviewed export. Repository creation, remote configuration, and Git author identity were deliberately not fabricated here.

## 7. Documentation — complete

`README.md` and `docs/privacy.md` describe the Vercel architecture, its limits, and its privacy boundaries. `docs/deployment.md` is a Vercel guide written for the owner to execute later. `docs/verification.md` records results and explicitly separates what was and was not tested. `README_hf.md` retires the old Hugging Face instructions and redirects to the current guides. `.env.example` matches the configuration the code actually reads.

`docs/phase-2-deployment.md` is a historical intermediate report from the Render-targeted refactor. It is marked as superseded and is excluded from the public export. Do not read it as current deployment instructions.

## 8. Verification — local suite passing, hosted checks deferred

The backend suite passes with 30 tests including model-enabled integration, exercising the real parser, deterministic validator, ONNX retrieval, worker, provider SDK, and a local fake AI HTTP server. Both the local process path and the serverless thread path are covered, along with cross-instance cookie authentication, tamper/expiry/password-rotation rejection, logout, pre-body rejection of anonymous uploads, origin checks, upload limits, invalid and locked PDFs, oversized documents, provider failure and cleanup, the reference privacy boundary, tolerance of differently wrapped provider replies, sanitization of invalid provider responses, runtime selection with blank or absent hosting markers, root dependency pins, and the export leak guard.

Browser smoke tests pass in serverless simulation using Edge via Playwright. The private regression corpus of 41 PDFs parses and validates with unchanged aggregate findings. Retrieval parity previously showed identical top-five results for all 41 queries.

**No real document was ever sent to an external AI provider during verification.** All AI-facing tests used a local fake server and synthetic documents.

The configured provider is Gemini via its OpenAI-compatible endpoint. Its free tier operates under terms that let Google use submitted content and have human reviewers read API input and output, and the uploaded document's parsed text is sent to the provider. The owner accepted this tradeoff deliberately rather than paying for the billed tier; it is recorded in [privacy.md](privacy.md) instead of being presented as a solved privacy control. Compatibility was confirmed with `gemini-2.5-flash` using `scripts/check_provider.py` and synthetic text: the call shape was accepted and the reply matched the required schema. Review quality on real documents, and behavior under full-size prompts and free-tier rate limits, remain unassessed.

The private reference bundle download was additionally verified against the real private GitHub repository, using a fine-grained read-only token and a pinned commit ref, by renaming the local cache away so the runtime had to fetch it. SHA-256 matched and `/ready` returned 200. That covers the local runtime; the same path on Vercel, where the bundle lands in `/tmp` and each cold instance re-downloads it, is still unverified.

Deliberately not done: any deployment, any hosted URL, live provider quality measurement, and hosted memory and cold-start measurement. Details and exact limits are in [verification.md](verification.md).

## What "done" means here

Local implementation and local verification are complete for all eight phases. The service is **not** deployed and **not** production-verified. Until the hosted smoke checks in [deployment.md](deployment.md) pass, describe this project as locally verified and prepared for deployment.
