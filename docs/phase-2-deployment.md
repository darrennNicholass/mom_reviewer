# Phase 2: deployment infrastructure

Historical intermediate report. The current target is Vercel; see README.md,
docs/deployment.md, and docs/phase-status.md. The hosting and session choices
below have been superseded. This report is excluded from the public export.

This is an intermediate implementation, not a public-release approval. Member
authentication and stronger review-output privacy controls belong to Phase 3;
Git history cleanup belongs to Phase 6. Do not deploy the unprotected review API
publicly yet. No hosting account, public repository, or remote reference store
has been created by this phase.

## Architecture

One Render Free Docker web service serves the existing HTML frontend and API.
Uvicorn runs one API process. A single spawned worker owns PDF parsing, ONNX
query embeddings, exact vector retrieval, and the LLM call. Additional reviews
receive a busy response instead of consuming another model instance. The worker
deletes its temporary PDF even when the HTTP client disconnects.

The image contains application code and a checksum-pinned public MiniLM model.
It contains no reference PDFs, Chroma database, private bundle, reports, or
environment secrets. `.dockerignore` uses an allowlist. Runtime reference data
is downloaded from a private GitHub Contents API URL using a read-only token and
an expected SHA-256. The token is sent only to `api.github.com`, with redirects
disabled. The downloaded bundle is bounded in size and atomically replaced.

There is no startup PDF ingestion, writable vector database, ngrok dependency,
or requirement for the developer's computer to stay online. Ephemeral disk is
sufficient: a restart downloads the same private bundle again. Changing the
reference version requires a process restart; loaded references are immutable.

## What is preserved

- `pdf_parser.py`, parser schema, validator code and schema are unchanged.
- Signature-role validation remains disabled. The current result-point rule
  still accepts more than three points.
- Existing section/agenda chunking and top-five semantic retrieval remain.
- The model is `sentence-transformers/all-MiniLM-L6-v2`, revision
  `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, using 256-token truncation,
  attention-mask mean pooling and L2 normalization.
- The existing Chroma collection uses squared L2 distance. The replacement
  performs exact squared L2 search over its 384-dimensional vectors. Equal
  distance ties can have a different ordering from Chroma's approximate index.
- Existing request/result fields and the LLM's factual-review instructions remain.

Source filenames and arbitrary source metadata are omitted from the bundle and
prompt. Reference text remains confidential and is still used internally by the
LLM. Removing filenames is **not** a complete defense against generated-content
leakage. Reference-guidance sanitization and adversarial output checks remain
Phase 3 work; do not claim the current intermediate app prevents all RAG leaks.

## Local setup

Run commands from the inner project directory (where this Dockerfile lives).
Use Python 3.11 for parity with the deployment image.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
python scripts/prepare_model.py
```

Edit `.env` locally; it is never served to the browser. Select an LLM provider
approved for the documents' confidentiality requirements. Free hosting does
not make arbitrary LLM API use free or suitable for confidential data. The
existing unpaid-Gemini recommendation has been removed from the CLI.

Prepare the private reference bundle using either route below, not both:

```powershell
# Preserve the existing Chroma vectors without re-embedding (one-time migration).
python -m pip install -r backend/requirements-ingest.txt
python scripts/run_ingest.py --from-chroma data/chroma_db

# OR rebuild the bundle locally from the current PDFs using ONNX.
python scripts/run_ingest.py
```

The exporter opens a disposable copy of Chroma and leaves the original database
and source PDFs intact. It prints counts and the bundle checksum, not document
names or text. The generated `data/reference/reference.zip` is private and
ignored by Git. Keep original documents outside the public deployment image.
An empty/failed ingestion does not replace an existing bundle.

```powershell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
python scripts/run_review.py path/to/example.pdf
```

The frontend is served at the same URL. `/health` checks the API process;
`/ready` returns 200 only after reference/model initialization and LLM key
configuration. Readiness does not contact or establish availability of the LLM
provider. Missing resources produce 503 for reviews, not a silent RAG-free review.

## Environment

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Server-side credential for the selected compatible provider |
| `LLM_BASE_URL` | Optional provider endpoint |
| `LLM_MODEL` | Provider model identifier |
| `LLM_TIMEOUT_SECONDS` | Request timeout; SDK retries disabled to bound work |
| `EMBEDDING_MODEL_DIR` | Prepared public ONNX/tokenizer directory |
| `REFERENCE_BUNDLE_PATH` | Private local/runtime bundle path |
| `REFERENCE_BUNDLE_URL` | Optional private GitHub Contents API URL |
| `REFERENCE_BUNDLE_TOKEN` | Fine-grained Contents:read credential for that repo only |
| `REFERENCE_BUNDLE_SHA256` | Expected full bundle digest; required for remote download |
| `MAX_UPLOAD_MB` | Processing size cap, default 10 MiB |
| `FRONTEND_ORIGIN` | Empty for same-origin hosting; explicit origins otherwise |
| `PORT` | Listening port supplied by the hosting platform |

Environment variables override `.env`. Relative data/model paths resolve from
the project root. Application settings stay out of frontend code. Upload parsing
at the ASGI/multipart boundary will receive additional limits in Phase 3; the
current size check bounds processing but is not a complete network-body limit.

## Eventual Render setup (after security and publication phases)

1. Use the sanitized application repository, without confidential history.
2. Store only the private reference bundle in a **separate private** repository.
   Do not upload private reference data as part of the public application repo.
3. Configure a fine-grained token restricted to Contents:read for that private
   repository. Set the Contents API URL using a full commit SHA:
   `https://api.github.com/repos/OWNER/PRIVATE_REPO/contents/reference.zip?ref=COMMIT_SHA`.
4. Create the service from `render.yaml`; explicitly retain `plan: free`.
   It uses the project-root Dockerfile and `/ready` health check. Automatic
   deployment is disabled until explicitly enabled by the owner.
5. Set the LLM and reference secrets listed in the Blueprint. Select a suitable
   provider/model; no live provider credentials are included in this project.
6. For the default same-origin frontend/API, leave `FRONTEND_ORIGIN` empty.
7. Verify health, readiness, authenticated review, and synthetic demo using
   the later-phase verification procedure before sharing the URL.

The current Render Free plan has 512 MB RAM, ephemeral storage, idle spin-down,
and free-usage limits. Linux peak memory and an actual image build must be checked
before claiming this deployment is verified. The local environment does not
provide Docker or an installed WSL distribution. No cloud deployment has run.

## Verification commands

```powershell
python -m unittest discover -s tests -v
$env:RUN_MODEL_TESTS = '1'
python -m unittest discover -s tests -v
python scripts/verify_retrieval.py
```

The model integration test creates an entirely synthetic PDF and private bundle,
runs the real parser/validator/retrieval/SDK through the API subprocess, and
uses a local fake LLM HTTP server. It checks the result contract, success/error
cleanup, malformed PDFs, and upload size handling. It consumes no API credits.

`verify_retrieval.py` is explicitly a private local test. It uses the real local
PDF collection, a cached original model, and a temporary copy of the old index.
It checks embedding parity, top-five retrieval, validator counts, and hashes
of the untouched original database. Only aggregate numbers are printed.

On Windows, a restricted sandbox can deny access to directories created by
Python's `TemporaryDirectory`. Run these tests in a normal local terminal if
that occurs; do not weaken application file permissions to work around it.

## Sources checked during the architecture audit

- [Render free services](https://render.com/docs/free)
- [Render compute plans](https://render.com/docs/compute-plans)
- [Sentence Transformers ONNX behavior](https://www.sbert.net/docs/sentence_transformer/usage/efficiency.html)
- [PyMuPDF process/thread guidance](https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html)
- [GitHub private repositories](https://docs.github.com/en/get-started/learning-about-github/githubs-plans)
- [Groq data controls](https://console.groq.com/docs/your-data)

This document will be incorporated into the final README in Phase 7.

## Phase 2 verification results (17 September 2026)

| Check | Observed result |
| --- | --- |
| Local parser and validator baseline | All 41 private PDFs completed; unchanged aggregate findings: 3 signature-location errors, 2 signature warnings, 2 photo warnings |
| Retrieval comparison | Top-five reference identities matched for all 41 queries; no tie substitutions needed |
| Embedding comparison | Maximum absolute difference from original Sentence Transformers: 1.9371509552001953e-7 |
| Original Chroma files | Hash comparison confirmed no changes by migration verification |
| Private bundle | 236 reference chunks; 306,554 bytes; no source filename metadata |
| Infrastructure tests | 11 passed, including checksum failures, bad migrations, unavailable references, request cancellation and busy-worker handling |
| Model integration test | Passed: fresh synthetic PDF ingestion, real parser/validator/ONNX/retrieval/SDK/subprocess API, local fake LLM, and success/error upload cleanup |
| Startup probe | About 6.52 seconds; about 217.6 MiB combined API/worker RSS after readiness |
| API process imports | No PyTorch, Transformers, Sentence Transformers, Chroma, or ONNX Runtime imported into the API process |
| Production dependency resolution | Linux x86-64/Python 3.11 wheel resolution succeeded; no PyTorch, Transformers, Sentence Transformers, or Chroma in the resolved production set |
| Render configuration | YAML parsed and core deployment settings checked; automatic deployment explicitly disabled |

The startup measurement is a local Windows observation, not a Linux peak-memory
benchmark. The earlier application's import probe took about 115 seconds and
507 MiB before loading its embedding model, under the earlier local conditions.
Neither figure proves production capacity. Docker image build, Linux runtime
measurement, remote private-bundle download with real credentials, browser
interaction, live LLM-provider quality, and cloud deployment remain unverified.

No API credits were used in these checks. The original parser, validator,
frontend, confidential source PDFs, and database were not edited in this phase.
Their pre-existing Git modifications must not be confused with Phase 2 edits.

## Complete Phase 2 file inventory

Paths below are relative to the inner project root. Files that existed before
this phase but were untracked (Dockerfile, startup script, old hosting notes)
are listed as updated. No existing project file was permanently deleted or moved.

| File | Action and reason |
| --- | --- |
| `.gitignore` | Updated: exclude newly generated private data and local artifacts; historical untracking deferred to Phase 6 |
| `.dockerignore` | Created: allowlist build inputs and exclude private data, environments, and caches |
| `.env.example` | Created: document server configuration without credentials |
| `Dockerfile` | Updated: lightweight runtime, public pinned model only, frontend included, non-root user |
| `start.sh` | Updated: platform port, one API process, no startup ingestion |
| `render.yaml` | Created: explicit free-service configuration and readiness check |
| `README_hf.md` | Updated: retire the obsolete Hugging Face deployment instructions |
| `backend/requirements.txt` | Updated: ONNX-based production dependencies |
| `backend/requirements-ingest.txt` | Created: isolate old Chroma/Sentence Transformers migration dependencies |
| `backend/app/config.py` | Created: central server-only environment and path handling |
| `backend/app/main.py` | Updated: resource initialization, worker lifecycle, readiness, explicit CORS origins |
| `backend/app/worker.py` | Created: process ownership, bounded concurrency, native-handle cleanup, safe worker errors |
| `backend/app/routers/review.py` | Updated: bounded processing upload, worker dispatch, disconnect-safe cleanup, unchanged success response fields |
| `backend/app/rag/model_spec.py` | Created: immutable model identity, checksums and embedding dimensions |
| `backend/app/rag/embedding.py` | Created: ONNX tokenizer/pooling/normalization equivalent to the original model |
| `backend/app/rag/store.py` | Created: versioned private bundle, safe loading, exact squared-L2 search |
| `backend/app/rag/bootstrap.py` | Created: authenticated, checksum-verified private runtime download |
| `backend/app/rag/ingest.py` | Updated: offline bundle preparation instead of a persistent server database |
| `backend/app/rag/query.py` | Updated: cached local ONNX retrieval without Chroma |
| `backend/app/llm_review/pipeline.py` | Updated: use the reference bundle path in the same review flow |
| `backend/app/llm_review/prompt_builder.py` | Updated: omit reference source filenames; retain existing factual-review instructions |
| `backend/app/llm_review/reviewer.py` | Updated: central configuration, bounded provider timeout, explicit client closure |
| `scripts/prepare_model.py` | Created: download and verify the pinned public model assets |
| `scripts/run_ingest.py` | Updated: private preparation/export CLI; original database opened through a disposable copy |
| `scripts/run_review.py` | Updated: configured bundle and arbitrary local PDF paths; previous filename-only convention retained |
| `scripts/verify_retrieval.py` | Created: private offline parity and parser/validator regression checks |
| `tests/test_infrastructure.py` | Created: synthetic bundle, download and worker-lifecycle tests |
| `tests/test_review_integration.py` | Created: synthetic end-to-end pipeline against a local fake LLM |
| `docs/phase-2-deployment.md` | Created: intermediate setup, architecture, verification and remaining release work |

Generated local files, all ignored by Git and excluded from Docker:

- `data/models/all-MiniLM-L6-v2/model.onnx`: pinned public model.
- `data/models/all-MiniLM-L6-v2/tokenizer.json`: pinned public tokenizer.
- `data/reference/reference.zip`: **private** exported reference bundle.
- `data/phase2-linux-resolution.json`: dependency-resolution report.

Temporary synthetic fixtures and disposable database copies were cleaned up,
including scratch directories left by the interrupted Windows sandbox runs.
