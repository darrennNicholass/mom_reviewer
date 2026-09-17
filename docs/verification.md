# Verification and implementation record

## Completed work

The Vercel deployment refactor, shared member access, static synthetic demo, frontend redesign, current-index privacy cleanup, and documentation are implemented. Local verification covers the real PDF processing pipeline against a local fake AI provider. **No real document was sent to an external model during any of these checks.**

The original parser and validator algorithms remain intact, including the deliberately disabled signature-role/position validation and the Meeting Result rule that warns below three points while accepting more than three. A parser docstring's real personal example was replaced with a generic explanation; no parser execution logic was changed for the security, UI, or Vercel work. Existing owner edits to parser, schema, and validator files were preserved.

Nothing has been deployed. See the [phase status](phase-status.md) for the split between finished local work and hosted verification left to the owner.

## Results

Backend suite, run from the application root:

```powershell
$env:RUN_MODEL_TESTS = "1"
python -m unittest discover -s tests -v
```

| Check | Observed result |
| --- | --- |
| Backend suite | **30 tests passed**, including the model-enabled integration test |
| Dependency discovery | Root `requirements.txt` carries the pinned dependencies directly, with no include directive and no byte-order mark, and is asserted identical to `backend/requirements.txt`. Fixed after a real Vercel build failed to parse an include at the root |
| Real pipeline with synthetic PDF | PDF parser → deterministic validator → ONNX retrieval → structured prompt → local fake AI server → original response schema |
| Both runtime paths | Local single-process worker and serverless single-thread worker both exercised end to end |
| Serverless configuration | `APP_RUNTIME=vercel` selects serverless mode, and `APP_ENV=production` Secure cookies, with `model_assets` model directory, temporary bundle path, and a 4 MiB upload clamp even when `MAX_UPLOAD_MB` is larger. `VERCEL`, `VERCEL_ENV`, `VERCEL_URL`, and `VERCEL_DEPLOYMENT_ID` are each accepted as hosting markers, and `VERCEL=0` is not |
| Blank environment values | A variable present but empty or whitespace-only is treated as unset for `APP_RUNTIME`, `APP_ENV`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `MAX_UPLOAD_MB`, and the path settings. Added after a real Vercel deployment crashed on import with `APP_RUNTIME must be local or vercel`; genuinely invalid values still fail |
| Cross-instance sessions | A cookie issued by one application instance validates on a separate instance, surviving simulated cold starts |
| Cookie rejection | Tampered signature, malformed token, expired token, rotated password, and unconfigured password all rejected |
| Browser logout | Logout over HTTP clears the cookie at the correct domain/path; the following `/review` returns 401 |
| Auth (local mode) | Wrong/correct password, fabricated token, expiry, logout, throttle, and production cookie flags passed |
| Unauthorized upload | 401 before any request body is read or worker invoked |
| Request protection | Cross-site origins rejected, validation errors do not echo password inputs, declared and streamed body limits enforced |
| Upload rejection | Non-PDF, empty file, invalid/locked PDF, over-limit size, and PDFs beyond 50 pages rejected with fixed messages |
| Cleanup | Success, invalid PDF, provider failure, size rejection, and client disconnect cleanup passed |
| Reference privacy | Synthetic secret sentinels never cross the fixed structural-guidance boundary; raw retrieved text absent from the provider prompt |
| Provider output | Invalid structured response rejected with a fixed safe error |
| Provider reply shapes | Bare, markdown-fenced, and prose-prefixed JSON all accepted; empty, fence-only, non-JSON, and wrongly typed replies still rejected as unavailable |
| Static exposure | Environment, Git, reference bundle, database, output, API schema, and backend source paths return 404 |
| Private bundle bootstrap (real remote) | With the local cache renamed away, the local runtime downloaded the bundle from the real private GitHub repository using a fine-grained read-only token and a pinned commit ref; SHA-256 matched and `/ready` returned 200. Verified on the local runtime only, not on Vercel |
| Provider compatibility (real Gemini) | `scripts/check_provider.py` against `https://generativelanguage.googleapis.com/v1beta/openai/` with `gemini-2.5-flash`: the request was accepted with `response_format`, `temperature`, and `max_completion_tokens` intact, the reply was bare JSON with no markdown fence, and it validated against the required review schema. Small synthetic prompt only |
| Packaging config | `render.yaml` absent; `index.py` imports successfully; `vercel.json` framework, build command, `maxDuration`, and private `excludeFiles` entries asserted; `.python-version` is 3.12 |
| Browser | Installed Edge via Playwright: no JavaScript errors; member login/logout, invalid/empty PDF selection, loading, retry, and result rendering passed in serverless simulation |
| Anonymous demo | Zero `/auth` or `/review` API calls during the demo flow |
| Upload limit in UI | The 4 MiB effective limit is displayed after login, sourced from the session response |
| Responsive layout | Result layout checked at 320, 375, 768, 1440 px; access and upload inspected at desktop and mobile widths |
| HTML injection | Synthetic HTML in a finding is displayed as text, with no injected element |
| Private regression corpus | All 41 local PDFs parse and validate without exceptions; aggregate findings unchanged |
| Original retrieval parity | All 41 queries retain identical top-five identities; maximum embedding difference approximately 1.94×10⁻⁷; the original Chroma collection unchanged |
| Git index | Zero tracked files under `data/` and `output/`; all 41 original PDFs retained locally |
| Public release | Source-only export with no `.git` or private artifacts, plus a SHA-256 manifest per file |
| Export leak guard | The exporter refuses to run if `.env.example` assigns a sensitive key, or if any published file contains a password, key, token, checksum, repository name, or pinned commit taken from the local `.env`. Added after a filled-in template was caught before publication; covered by unit test, and error messages name the variable without printing its value |

Private regression totals remain three Signature Block errors, two Signature Block warnings, and two Photo Documentation warnings. No filenames or real findings appear in this report.

## Vercel packaging and sizing

Measured locally, without deploying:

| Measurement | Value |
| --- | --- |
| Runtime dependency wheels for Linux CPython 3.12 | 36 available |
| Dependencies unpacked | 221,681,907 bytes |
| Public embedding model | 90,871,461 bytes |
| Combined estimate | approximately 298.07 MiB |
| Report | `data/vercel-size-report.json` |

The largest contributors are PyMuPDF, NumPy, and ONNX Runtime. Torch, Transformers, Sentence Transformers, and Chroma are excluded from the runtime path entirely.

**This is not the final Vercel bundle size.** It omits the platform adapter, bytecode, and application source. It is under Vercel's 500 MB uncompressed limit for Python functions with margin, but the real figure must be read from the deployed build log.

`vercel.json` passes instance-level validation against Vercel's official published schema using `jsonschema.Draft7Validator`. Full schema self-validation failed on a public meta-schema incompatibility; that is a tooling artifact and is **not** evidence of a successful cloud build. `.vercelignore` was checked with the npm `ignore` package: 11 required paths included, 10 private or unneeded paths excluded.

ONNX startup measured about 218 MiB combined API/worker RSS and 6.5 seconds locally on Windows during the deployment phase. That is not a Linux peak-memory measurement and not a Vercel cold-start measurement.

## Environment caveats for these results

- Tests ran on Windows with local Python 3.14. Vercel and the optional container target Python 3.12; only wheel availability was confirmed for Linux CPython 3.12, not execution.
- Browser tests used the installed Edge browser through Playwright from `data/browser-tools/`. Set `BROWSER_PATH` for a different Chromium build.
- Browser review responses are synthetic. The Python integration test is what exercises the real processing pipeline.
- Docker is not installed in this environment, so no container image was built. Vercel does not require one.

## Files introduced or updated

No confidential source document was deleted. Legacy diagnostic copies remain only in ignored local output. The historical Render-targeted phase report stays in the private workspace and is excluded from the public export.

| Files | Purpose |
| --- | --- |
| `.gitignore`, `.dockerignore`, `.vercelignore` | Exclude private artifacts from Git additions, Docker contexts, and Vercel source uploads |
| `index.py`, `requirements.txt`, `.python-version`, `vercel.json` | Vercel FastAPI entrypoint, root dependency pins mirroring `backend/requirements.txt`, Python 3.12 target, and build/function/packaging configuration |
| `.env.example` | Server-side configuration template matching what the code reads |
| `Dockerfile`, `start.sh` | Optional non-root local container on Python 3.12; not used by Vercel |
| `README.md`, `README_hf.md` | Current setup guide and retirement of the old hosting instructions |
| `docs/deployment.md`, `docs/phase-status.md`, `docs/privacy.md`, `docs/verification.md`, `docs/images/access.png`, `docs/images/demo-result.png` | Vercel deployment guide, phase checklist, confidentiality guide, this record, and synthetic-only screenshots |
| `backend/requirements.txt`, `backend/requirements-ingest.txt` | Separate lightweight runtime and private migration dependencies |
| `backend/app/config.py`, `main.py`, `auth.py`, `security.py`, `errors.py`, `worker.py` | Serverless-aware configuration, lifecycle and executor selection, member gates, request protection, safe failures, worker ownership |
| `backend/app/routers/review.py` | Protected, bounded upload, validation, original result serialization, cleanup |
| `backend/app/rag/model_spec.py`, `embedding.py`, `store.py`, `bootstrap.py`, `query.py`, `ingest.py` | Pinned public ONNX model, safe private bundle handling, runtime retrieval, offline preparation |
| `backend/app/rag/guidance.py` | Fixed structural descriptions that keep source text out of generation |
| `backend/app/llm_review/pipeline.py`, `prompt_builder.py`, `reviewer.py` | Same pipeline with private guidance, separated instructions and data, bounded and validated provider responses |
| `backend/app/parsers/pdf_parser.py` | Generic replacement of a personal example in documentation only |
| `frontend/index.html`, `styles.css`, `app.js`, `demo.js` | Access, password, upload, loading, error, and result views plus the static fictional demo |
| `scripts/prepare_model.py`, `run_ingest.py`, `run_review.py`, `verify_retrieval.py` | Public model setup, private export, local review, migration parity verification |
| `scripts/check_local_documents.py`, `export_public_source.py` | Aggregate-only local checks, and a clean source release that fails closed when a published file would leak real credentials or private identifiers |
| `scripts/check_provider.py` | Owner-run provider compatibility check using synthetic text and no key echo |
| `scripts/debug_single_doc.py`, `debug_signature_block.py`, `find_process_no_bullets.py`, `test_parser_batch.py`, `test_validator_batch.py` | Retired raw diagnostic output; redirect to safe local checks |
| `setup_parser.ps1`, `check_progress.ps1` | Stop scaffold overwrites and private filename/report dumps |
| `tests/test_infrastructure.py`, `test_review_integration.py`, `test_security.py`, `test_vercel.py`, `browser_smoke.cjs` | Synthetic infrastructure, API pipeline, access/privacy, serverless/packaging, and browser regression checks |

`render.yaml` was deleted when the target changed from Render to Vercel.

## Remaining verification, deferred to the owner

- No Vercel project, deployment, or public URL exists. The cloud build has never run, so bundle size, cold-start duration, and peak memory are unmeasured.
- The hosting account, private reference repository, read-only token, member secret, and approved provider credential are not configured. None was requested.
- Remote authenticated bundle bootstrap **was verified against the real private repository and a real read-only token** on the local runtime: the pinned Contents API URL, fine-grained token, commit ref, SHA-256 verification, and atomic replacement all worked, and `/ready` returned 200. What remains unverified is the same path **on Vercel**, where the bundle goes to `/tmp` and every cold instance re-downloads it.
- Review generation is exercised in the test suite only against a local fake server; **no real document has been sent to any provider.** Provider *compatibility* was confirmed separately with `scripts/check_provider.py` using `gemini-2.5-flash` and synthetic text. Review *quality* on real documents is still unassessed.
- That compatibility check used a small synthetic prompt. The real prompt is far larger — the pipeline rejects anything above 120,000 characters — so token limits, latency, and free-tier rate limits under realistic document sizes remain unmeasured.
- The provider reply parser tolerates markdown-fenced and prose-wrapped JSON, added because OpenAI-compatible layers vary in honoring `response_format`. In the observed check `gemini-2.5-flash` returned bare JSON, so that tolerance was not needed for this model; it remains unit-tested insurance rather than a path exercised in production.
- Gemini's free tier operates under Unpaid Services terms that permit Google to use submitted content and have humans review it. This is an accepted product decision, not a resolved privacy control; see [privacy.md](privacy.md).
- Cross-instance cookie validation passed against separately constructed application instances locally; it has not been observed across real Vercel instances.
- Per-instance rate limiting and review admission control were tested per instance by design. Fleet-wide behavior under Fluid compute scaling is untested and is not claimed.
- Serverless shutdown cleanup is best effort. Vercel documents roughly 500 ms after SIGTERM, so temporary-file removal under abrupt termination is not a forensic guarantee.
- Maximum-size document handling, sustained load, and restart recovery require hosted measurement.
- The original Git history remains sensitive. Only the fresh source export is intended for publication; no commits were rewritten.

Follow the hosted checks in [deployment.md](deployment.md) using synthetic documents only. Until they pass, describe this as locally verified and prepared for deployment — not a deployed or production-verified service.
