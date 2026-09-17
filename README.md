# MoM Reviewer

A focused Meeting Minutes checker for AIESEC members. Upload a MoM PDF, check its structure and factual consistency, and read the findings before submission to Legal.

**Member access:** shared password → PDF upload → document checks and AI review.  
**Anonymous access:** a completely fictional document and static example review. No upload, AI usage, or reference retrieval.

![MoM Reviewer access screen, containing no private data](docs/images/access.png)

## What the application checks

The existing PDF parser extracts the header, abstract, attendance, location, countdown, meeting process, results, signature area, and photo documentation. The existing deterministic validator produces section findings; the AI review checks factual inconsistencies and proposes corrections. Results show these separately using the original response fields.

Known parser fixes and rule behavior are preserved. Signature-role/position validation remains disabled; the existing signature-location check remains active. Meeting Result currently warns for fewer than three points and accepts more than three. AI output can vary and still needs human review.

There are no accounts, review history, dashboards, scores, or document library. Uploaded documents are not added to the reference collection.

## Architecture

```mermaid
flowchart LR
    Browser[Browser: HTML, CSS, JavaScript] --> API[FastAPI: member gate]
    API --> Worker[One review worker]
    Worker --> Parser[Existing PDF parser and validator]
    Parser --> Retrieval[ONNX embeddings and private reference bundle]
    Retrieval --> Guidance[Allowlisted structural guidance]
    Guidance --> LLM[Configured AI provider]
    LLM --> Result[Original ReviewReport fields]
    Result --> Browser
    Private[Private GitHub repository] -->|Runtime download with secret token| Retrieval
```

The API serves the frontend and review endpoint from one origin. On Vercel, one worker thread per warm instance owns PDF parsing, ONNX inference, retrieval, and AI calls. A second simultaneous review in that instance receives a retryable busy response; Vercel can start additional instances. Local execution uses a spawned worker process. There is no persistent runtime database and no reference ingestion on startup.

The private bundle contains precomputed vectors and private chunks. Retrieval retains the original embedding model, query selection, top-five results, and squared-L2 metric. **Raw reference text never enters the AI prompt:** retrieved examples contribute only fixed descriptions of document structure. This protects reference confidentiality but deliberately removes reference-specific factual comparisons. The uploaded document's parsed text is sent to the configured AI provider — currently Gemini's free tier, whose terms allow Google to use submitted content and have humans review it. That exposure is an accepted tradeoff, not a solved problem; read [privacy and publication](docs/privacy.md) before uploading a confidential document.

## Run locally

Use Python 3.12 for parity with the Vercel target and optional container. Run commands from the directory containing this README, `Dockerfile`, and `backend/`.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python scripts/prepare_model.py
```

Set `MEMBER_PASSWORD` (at least 12 characters) and your approved provider settings in `.env`. Never commit that file. Prepare private references as described below, then start:

```powershell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --no-access-log
```

Open `http://127.0.0.1:8000`. Without reference resources or provider credentials, the static demo still works and real review is unavailable. `/health` checks the web process; `/ready` reports whether required review resources and credentials are configured. It does not make a paid AI request or prove provider availability.

On macOS/Linux, activate with `source .venv/bin/activate` and copy the environment template with `cp .env.example .env`.

## Prepare the private reference bundle

Keep reference PDFs in ignored `data/knowledge_base/raw_pdf/` on a trusted machine. Preparation happens locally, never on the hosting service:

```powershell
python scripts/run_ingest.py
```

This writes ignored `data/reference/reference.zip` and prints its SHA-256 and aggregate counts. To migrate the original Chroma collection without re-embedding, install the separate preparation dependencies and export:

```powershell
python -m pip install -r backend/requirements-ingest.txt
python scripts/run_ingest.py --from-chroma data/chroma_db
```

The migration reads a temporary copy of the original database. Keep the resulting bundle private: it still contains confidential text and vectors. The deployment guide explains the private runtime download.

## Server configuration

All settings are server-side; none is embedded in frontend assets.

| Variable | Purpose / default |
| --- | --- |
| `APP_ENV` | `development` locally; set `production` on any HTTPS deployment to enable Secure cookies |
| `APP_RUNTIME` | `local` by default; set `vercel` on Vercel and for local serverless simulation. Vercel's `VERCEL=1` is also detected, but it is opt-in per project, so set this explicitly |
| `MEMBER_PASSWORD` | Shared member secret; at least 12 characters, no default password |
| `OPENAI_API_KEY` | Credential for the configured OpenAI-compatible provider; currently a Gemini API key |
| `LLM_BASE_URL` | Provider endpoint; HTTPS required in production; Gemini uses `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `LLM_MODEL` | Provider model identifier; confirm the id available to your key with `scripts/check_provider.py` |
| `LLM_TIMEOUT_SECONDS` | Provider request timeout; default 90, allowed 1–300 |
| `MAX_UPLOAD_MB` | Upload limit in MiB; accepts 1–25; default 10 locally and 4 on Vercel, where it is always clamped to 4; processing also limits PDFs to 50 pages |
| `EMBEDDING_MODEL_DIR` | Local default `data/models/all-MiniLM-L6-v2`; Vercel default `model_assets` generated at build time |
| `REFERENCE_BUNDLE_PATH` | Local default `data/reference/reference.zip`; serverless always uses temporary scratch storage |
| `REFERENCE_BUNDLE_URL` | Optional GitHub Contents API URL with a pinned commit reference |
| `REFERENCE_BUNDLE_TOKEN` | Read-only token scoped to the separate private reference repository |
| `REFERENCE_BUNDLE_SHA256` | SHA-256 printed by preparation; mandatory for remote bundles |
| `FRONTEND_ORIGIN` | Empty for the recommended same-origin deployment; otherwise explicit origins, never `*` |
| `PORT` | Hosting port used by `start.sh`; default 8000 |

## Vercel project structure

The primary target is **one Vercel FastAPI project** serving frontend and backend together. `index.py` exports the application, root `requirements.txt` exposes runtime dependencies, `.python-version` selects Python 3.12, and `vercel.json` sets the public model build step and 300-second function duration. `.vercelignore` excludes private/local files from source uploads. No Render service is required.

The build downloads only the pinned public embedding model into `model_assets/`. At runtime, the private bundle is fetched using a server-side credential into `/tmp/mom-reviewer/reference.zip`. It never enters the build or public assets. Uploads also use temporary storage.

Vercel accepts function request bodies up to 4.5 MB, so this app limits a PDF to **4 MiB**, leaving room for multipart overhead. The UI obtains the effective limit after login. Vercel Hobby is for personal, non-commercial use; check eligibility before using an organization workload. AI provider allowances are separate. [Vercel function limits](https://vercel.com/docs/functions/limitations), [Hobby conditions](https://vercel.com/docs/plans/hobby).

**Deployment is intentionally deferred to the owner.** No hosting account, credentials, or public URL is needed to finish local implementation. Follow the [Vercel deployment guide](docs/deployment.md) when ready. Actual cloud build, cold-start duration, live-provider quality, and usage must be checked then; local tests do not certify the hosted service.

## Privacy and public Git

Member authentication uses a server-validated shared password and HttpOnly session cookies. Vercel uses HMAC-signed cookies valid across instances for four hours; rotating the member password invalidates all sessions. Logout clears the browser cookie, but a copied cookie remains valid until expiry or password rotation. Local process mode uses revocable in-memory sessions that disappear on restart. Review requests are rejected before multipart parsing when unauthenticated. Login attempts, upload size, processing concurrency, and provider timeouts are bounded. Static serving exposes only `frontend/`.

**The original repository has confidential documents in its old commits. Do not make that repository public or push its history to a public remote.** Untracking private files does not remove old commits. Create a fresh source-only release:

```powershell
python scripts/export_public_source.py
```

The export is in `output/public-release-vercel/`, including a checksum manifest and excluding `.git`, private data, uploads, logs, environment files, and obsolete diagnostic tools. Use a new destination with `--output` for subsequent exports. Publish that reviewed directory as a **new repository**, never a fork or mirror of the private original. See [privacy and publication](docs/privacy.md).

## Verification

```powershell
python -m unittest discover -s tests -v
# Includes the real parser, ONNX retrieval, worker, and a local fake AI server:
$env:RUN_MODEL_TESTS = "1"
python -m unittest discover -s tests -v
# Local private-document checks print aggregate counts only:
python scripts/check_local_documents.py
# Optional: verify the configured AI provider with synthetic text only.
# Sends one real request to your provider; never point it at a real document.
python scripts/check_provider.py
```

Optional browser verification uses Playwright and the installed Edge browser on Windows:

```powershell
npm.cmd install --prefix data/browser-tools playwright --no-audit --no-fund
node tests/browser_smoke.cjs
```

Set `BROWSER_PATH` to a compatible Chromium executable on other platforms. Browser review responses are synthetic; the Python integration test exercises the actual processing pipeline. Screenshots are written to ignored `output/browser/`.

See the [eight-phase completion checklist](docs/phase-status.md) and [verification results and limitations](docs/verification.md). The final suite exercises local-process and serverless-thread review paths. Linux Python 3.12 wheel availability and uncompressed dependency/model size were checked without deployment. The private bundle download was verified against the real private repository on the local runtime. Hosted resource usage, the same bootstrap on Vercel, and live-provider quality remain for the deployment account.

## Project layout

```text
backend/app/       API, access gate, original parser/validator, RAG and AI review
frontend/          Access, password, upload, loading, results, synthetic demo
scripts/           Local preparation, review, privacy-safe checks, source export
tests/             Synthetic backend and browser verification
docs/              Deployment, phase status, privacy, and verification guides
data/              Private local references and model artifacts (ignored)
output/            Local artifacts and release exports (ignored)
index.py           FastAPI entrypoint recognized by Vercel
requirements.txt   Root dependency entrypoint
vercel.json        Vercel build, function duration, and packaging exclusions
.vercelignore      Source upload allowlist
.python-version    Python 3.12 target
Dockerfile         Optional local container; not required by Vercel
```
