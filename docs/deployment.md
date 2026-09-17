# Deployment: Vercel

**Nothing has been deployed.** This guide is written for the owner to run later with their own Vercel account. No hosting account, provider credential, or public URL was created while preparing it, and none is needed to finish local work. Local tests do not certify a hosted service; treat every claim below as configuration guidance, not verified cloud behavior.

The previous Render guide has been retired and `render.yaml` was deleted. `Dockerfile` and `start.sh` remain only as an optional local/container path and are **not** used by Vercel.

## Why this architecture fits Vercel

The application is one FastAPI app serving the frontend and the API from a single origin, so it maps onto a single Vercel Function. Vercel uses [Fluid compute](https://vercel.com/docs/fluid-compute) by default, so that function scales with traffic instead of running as one persistent server. Three consequences shape the design:

- **The filesystem is not durable.** Only temporary scratch space is writable, so the private reference bundle is downloaded at runtime into `/tmp/mom-reviewer/reference.zip` and re-downloaded after the instance is discarded.
- **There is no single process to hold state.** Member sessions therefore use HMAC-signed cookies that any instance can validate, instead of an in-memory session table.
- **Instance count is not fixed.** Rate limiting and review admission control are per instance, not fleet-wide.

Do not assume Vercel behaves like a persistent server. Reference: [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [Python runtime](https://vercel.com/docs/functions/runtimes/python), [function limits](https://vercel.com/docs/functions/limitations).

## Plan and cost expectations

The intended usage is a personal tool used by its owner a few times a month, not a service offered to an entity's members. **Vercel Hobby fits that and no paid plan is needed.** Hobby's monthly allowances are 1,000,000 function invocations, 4 CPU-hours of Active CPU, and 360 GB-hours of provisioned memory; a handful of reviews per week sits far below all three. Active CPU excludes time spent waiting on I/O, so waiting for the AI provider's response does not consume the CPU allowance. [Hobby plan](https://vercel.com/docs/plans/hobby).

Hobby is restricted to non-commercial, personal use under Vercel's [fair use guidelines](https://vercel.com/docs/limits/fair-use-guidelines#commercial-usage). That restriction only becomes worth revisiting if this later turns into an official entity-wide service with many members using it — at that point re-check eligibility rather than assuming the free plan still covers it. Do not add a payment method for the current usage.

**AI credits are separate from hosting.** No Vercel plan includes an AI provider allowance. The AI review needs your own provider key with its own free quota or billing, and that is where any real cost would appear. Prefer a provider with a free allowance, and enable spending controls if you want a hard guarantee of zero spend.

## 1. Publish clean application source

Run `python scripts/export_public_source.py` in the private original project and publish only the reviewed `output/public-release-vercel/` directory as a **new** repository. Read [privacy.md](privacy.md) first.

**The original Git history still contains confidential documents.** Do not make that repository public, push its history to a public remote, or import it as a mirror or fork.

## 2. Project settings

Import the new source repository in Vercel, then confirm:

| Setting | Value |
| --- | --- |
| Root Directory | the directory containing `vercel.json`, `index.py`, `requirements.txt`, `.python-version`, `backend/`, `frontend/`, `scripts/` |
| Framework Preset | FastAPI (already set by `"framework": "fastapi"` in `vercel.json`) |
| Build Command | leave as configured; `vercel.json` supplies it |
| Python version | resolved from `.python-version` (`3.12`) |

In the exported release, that root directory is the repository root, so Root Directory stays `./`. If you instead import a repository where the application is nested one level deeper, set Root Directory to that inner folder; otherwise Vercel will not find `index.py` or `requirements.txt`.

`index.py` exports the FastAPI instance as `app`, which is one of Vercel's supported entrypoint filenames. Root `requirements.txt` lists the pinned runtime dependencies directly; Vercel's dependency discovery cannot follow an include directive pointing at `backend/requirements.txt`, so the pins are duplicated and `tests/test_vercel.py` asserts the two files stay identical. `.vercelignore` limits what the CLI uploads, and `vercel.json`'s `excludeFiles` keeps private and local paths out of the function bundle.

If you change a dependency version, change it in **both** `backend/requirements.txt` and root `requirements.txt`. The test suite fails if they diverge.

Local Python here is 3.14, while Vercel and the optional container target 3.12. Linux CPython 3.12 wheel availability was checked for all runtime dependencies; the hosted install itself has not been run.

## 3. Build step: public model only

`vercel.json` sets:

```json
"buildCommand": "python scripts/prepare_model.py --output model_assets"
```

This downloads **only public** model files — the pinned `all-MiniLM-L6-v2` ONNX graph and tokenizer — from Hugging Face at a pinned revision, verifies SHA-256 for each file, rejects anything over 100 MB, and writes them to `model_assets/`. `EMBEDDING_MODEL_DIR` defaults to `model_assets` whenever the serverless runtime is detected, so no extra variable is required.

A Build Command in `vercel.json` takes precedence over a `pyproject.toml` build script. No private ingestion, no reference data, and no confidential document ever takes part in the build.

## 4. Prepare the private reference bundle

Preparation happens on your trusted machine, never on the hosting service.

1. Build the bundle locally with `python scripts/run_ingest.py`, or migrate existing vectors with `python scripts/run_ingest.py --from-chroma data/chroma_db`.
2. Commit **only the bundle** to a **separate private** GitHub repository. Keep raw reference PDFs off that repository entirely.
3. Record the commit SHA and the SHA-256 that preparation prints.
4. Create a fine-grained token scoped to that one private repository with **Contents: read** only. Set an expiry and rotate it in Vercel before it lapses.

Use a Contents API URL of exactly this shape:

```text
https://api.github.com/repos/OWNER/PRIVATE_REFERENCE_REPO/contents/reference.zip?ref=COMMIT_SHA
```

No token goes in the URL. The runtime bootstrap enforces HTTPS, requires the host to be `api.github.com`, requires this `/repos/OWNER/REPO/contents/...` path shape, rejects embedded credentials, refuses redirects so the token cannot be forwarded elsewhere, caps the download, requires a configured checksum, verifies SHA-256, and replaces the cached file atomically. A checksum mismatch or malformed archive fails rather than serving degraded results. [GitHub repository contents](https://docs.github.com/en/rest/repos/contents#get-repository-content).

The bundle is written to `/tmp/mom-reviewer/reference.zip` on serverless runtimes. It is never baked into the function bundle, the build output, public assets, or the source repository. A warm instance reuses the cached copy; a new instance downloads it again, which adds cold-start latency that has not been measured on Vercel.

## 5. Environment variables

Set these as server-side Environment Variables in Project Settings. Do not upload your local `.env`, and do not copy local filesystem paths into Vercel.

| Variable | Value |
| --- | --- |
| `APP_RUNTIME` | `vercel` — **required**, see the warning below |
| `APP_ENV` | `production` — **required**, see the warning below |
| `MEMBER_PASSWORD` | unique strong shared password, minimum 12 characters |
| `OPENAI_API_KEY` | credential for the approved OpenAI-compatible provider |
| `LLM_BASE_URL` | provider endpoint; HTTPS is enforced in production |
| `LLM_MODEL` | model identifier; the `gpt-4o-mini` default is **not** free |
| `REFERENCE_BUNDLE_URL` | the pinned Contents API URL above |
| `REFERENCE_BUNDLE_TOKEN` | the read-only fine-grained token |
| `REFERENCE_BUNDLE_SHA256` | the checksum printed by preparation |

### Set `APP_RUNTIME` and `APP_ENV` explicitly; do not rely on auto-detection

`VERCEL` and `VERCEL_ENV` are **system environment variables, and they are opt-in per project.** They only exist if "Enable access to System Environment Variables" is checked in the project's Environment Variables settings. Vercel's own documentation describes `VERCEL=1` as an indicator that system variables *have been exposed*.

If that setting is off, the application sees no hosting marker and falls back to local mode. The consequences are serious: a child-process worker the serverless runtime cannot spawn, a reference bundle path on a read-only filesystem, in-memory sessions that do not survive an instance change, and session cookies **without the `Secure` flag**.

Setting both variables explicitly removes that dependency entirely. Auto-detection still works when the system variables are exposed, so the explicit values make the deployment correct either way. A blank value is treated as unset rather than as an error.

Leave these alone unless you have a specific reason:

- `EMBEDDING_MODEL_DIR` — the serverless default `model_assets` is already correct. If you set it, your value wins and the build's model will not be found.
- `REFERENCE_BUNDLE_PATH` — ignored on serverless; the bundle is always cached in temporary storage.
- `FRONTEND_ORIGIN` — keep empty for same-origin hosting. It never accepts `*`.
- `MAX_UPLOAD_MB` — serverless clamps it to 4 MiB regardless.
- `PORT` — used only by `start.sh` outside Vercel.

Never send credentials through chat, tickets, or logs. Configure them directly in the Vercel dashboard or CLI.

## 6. Limits that matter for this app

| Limit | Value | Source |
| --- | --- | --- |
| PDF upload | **4 MiB** enforced by the app | serverless config clamps `MAX_UPLOAD_MB` to 4 |
| Platform request body | 4.5 MB, then `413 FUNCTION_PAYLOAD_TOO_LARGE` | Vercel |
| Function max duration | **300 s**, set in `vercel.json` | Hobby default and maximum; Pro can exceed it |
| Page limit | 50 pages per PDF | application |
| Provider timeout | `LLM_TIMEOUT_SECONDS`, default 90, max 300 | application |
| Function memory | Hobby 2 GB / 1 vCPU | Vercel |
| Python bundle size | 500 MB uncompressed for the Python runtime | Vercel |

The 4 MiB app limit sits deliberately below the 4.5 MB platform cap to leave room for multipart overhead, so an oversized file gets the app's own readable error instead of a platform 413. The UI reads the effective limit from the login/session response rather than hardcoding it.

Local sizing measured 36 Linux CPython 3.12 wheels at 221,681,907 bytes unpacked plus a 90,871,461-byte public model, about 298.07 MiB combined (`data/vercel-size-report.json`). That fits under the 500 MB Python limit with margin, **but it is not the final Vercel bundle size** — it excludes the platform adapter, bytecode, and application source. Confirm the real figure in the build log.

`maxDuration: 300` is valid on Hobby, but a request that actually runs 300 seconds is a bad experience. Cold start plus bundle download plus parsing plus ONNX inference plus the AI call all share that budget.

## 7. Sessions, rate limits, and concurrency — honest boundaries

On Vercel the app uses `SignedMemberGate`:

- The cookie is an HMAC-signed token with a **four-hour** expiry, valid across instances and cold starts.
- The signing key is derived from the server-side member password with domain separation. Neither the password nor the key is sent to the browser.
- Tampered, expired, and previous-password cookies are rejected.
- **Logout clears the browser cookie but cannot revoke a copied token.** A stolen cookie stays valid until it expires or you rotate `MEMBER_PASSWORD` across all deployments. There is deliberately no session database.
- **Failed-login throttling is per instance** and resets on cold starts. It slows ordinary repeated guessing; it is not distributed abuse control. Use a strong random password, and add Vercel firewall rules if you need more.

Review admission is also per instance: one review at a time per warm instance, with a retryable busy response otherwise. Fluid compute can serve concurrent invocations on one instance and can start more instances, so **this is not a global concurrency cap for the deployment**. Parsing, model inference, and the AI call run serially within each instance.

Because a top-level security middleware is registered, Vercel's FastAPI integration is documented to keep mounted static files in the function instead of promoting them to the CDN — which is what this app needs, since the security headers and CSP come from that middleware. Verify in the deployed response headers that CSP and `no-store` are present on frontend responses. Do not add a `public/` directory; it would be served by the CDN and bypass the function entirely.

FastAPI lifespan events are supported, so startup bootstrap runs per instance. Vercel documents shutdown cleanup as capped at roughly 500 ms after SIGTERM, so treat temporary-file cleanup as best effort rather than a guarantee.

## 8. Configure the AI provider (Gemini)

The chosen provider is Google Gemini through its OpenAI-compatible endpoint, which the application's OpenAI SDK client can use without code changes:

```text
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=<a model id available to your key>
OPENAI_API_KEY=<your Gemini API key>
```

Confirm the model id and compatibility before deploying, using synthetic text only:

```powershell
python scripts/check_provider.py
```

That script issues one request with the same shape the application uses — including `response_format`, `max_completion_tokens`, and the required JSON schema — and reports whether the provider accepted it. Gemini's OpenAI compatibility layer is documented as beta and can silently ignore parameters, so this is worth checking rather than assuming. If the reply arrives wrapped in a markdown fence, the application unwraps it; if the schema is wrong, the review fails safely with an "AI review unavailable" message instead of returning a wrong result.

`gemini-2.5-flash` has been confirmed against this call shape locally: the request was accepted and the reply was bare JSON matching the schema. That was a small synthetic prompt, so token limits, latency, and free-tier rate limits under real document sizes are still unknown — the pipeline rejects prompts above 120,000 characters.

### Free-tier data handling — accepted risk

Under Gemini's Additional Terms, for **Unpaid Services** (the free Gemini API quota) Google uses submitted content and generated responses to improve its products, and human reviewers may read, annotate, and process API input and output. The terms state directly: *"Do not submit sensitive, confidential, or personal information to the Unpaid Services."*

This application sends the **parsed text of the uploaded MoM** to the provider, which includes attendee names and meeting content. The project owner has reviewed this and accepted it for the free tier. Record that decision consciously rather than treating the free tier as private:

- Reference material is still protected — retrieval contributes only fixed structural descriptions, never private reference chunks — but that protection does **not** extend to the document being reviewed.
- To remove this exposure, attach the API key to a Cloud project with active billing so it becomes a Paid Service, where Google does not use prompts to improve products. That is a paid path and was explicitly not chosen.
- Anyone reusing this project should make their own decision here instead of inheriting this one.

Gemini's terms also require Paid Services when making the client available to users in the European Economic Area, Switzerland, or the United Kingdom. Keep that in mind if access ever widens beyond the owner.

A provider quota failure returns a safe retry message and never falls back to the demo result. Review quality for the selected model still needs a judgement call on real output; compatibility is not quality.

## 9. Deploy, later, yourself

1. Finish the local checks in [verification.md](verification.md) and the [phase status](phase-status.md).
2. Export and publish the clean source repository (step 1).
3. Create the Vercel project, confirm Root Directory and framework preset (step 2).
4. Add all environment variables (step 5) before the first production deployment, so the first build has its model and the first boot has its bundle.
5. Deploy from Git, or run `vercel deploy` from the exported directory.
6. Watch the build log for model preparation and the final bundle size.
7. Run the hosted smoke checks below.
8. Record the URL, provider/model, observed cold-start and review durations, and the date in your own deployment notes.

## 10. Hosted smoke checks — synthetic documents only

**Use only a newly created synthetic MoM PDF.** Never upload a real AIESEC document for these first checks, and never paste real content into a hosted test.

1. Open the URL and run Anonymous → example review. Confirm in browser Network that the demo triggers no `/review`, `/auth`, AI, or retrieval request.
2. Confirm unauthenticated `POST /review` returns 401.
3. Confirm a wrong password is rejected, then log in. Inspect the cookie for `Secure`, `HttpOnly`, `SameSite=Strict`.
4. Log in, then reload repeatedly to land on different instances and confirm the session still validates. Log out and confirm the cookie is gone.
5. Upload the synthetic PDF. Confirm rule findings and AI output both render. Then test a non-PDF, an empty file, and a file over 4 MiB.
6. Confirm `/.env`, `/.git/config`, `/data/reference/reference.zip`, and `/output/` return 404, and that runtime logs contain no document text, reference names, tokens, or prompts. Hobby retains about one hour of runtime logs.
7. Confirm the private bootstrap works with the preparation computer powered off, and that a cold instance recovers after idling.
8. Check `/ready`. It reports whether resources and credentials are configured; it does not make a paid AI request or prove provider availability.

Only after these pass may the service be described as deployed — and even then, describe live quality as checked for the specific model and documents you tested.

## Troubleshooting

- **Build fails on model preparation:** network or Hugging Face availability, or a checksum mismatch. The script fails closed rather than shipping an unverified model.
- **Bundle too large:** check the build log against the 500 MB Python limit. Tighten `excludeFiles`; do not add heavy dependencies. Large functions are a separate beta.
- **`/ready` returns 503:** member password, model directory, reference bundle, or provider key is missing. It intentionally does not reveal which.
- **Private download failed:** verify token scope and expiry, repository path, commit ref, and checksum. The URL must be `api.github.com` with the `/repos/OWNER/REPO/contents/...` shape. Never paste the token into logs or issues.
- **413 from the platform instead of the app:** the request exceeded 4.5 MB before the app saw it. Keep the app limit at 4 MiB.
- **504 `FUNCTION_INVOCATION_TIMEOUT`:** the review exceeded 300 seconds. Reduce document size or provider timeout.
- **Busy response:** that instance is already processing a review. Retry shortly; work is not queued.
- **Session expired:** cookies last four hours. Re-enter the shared password.
- **Reference update:** prepare a new bundle offline, commit it privately, update the commit ref **and** checksum together, then redeploy. Keep the previous private revision for rollback.
- **Suspected leaked cookie or password:** rotate `MEMBER_PASSWORD` in every deployment. That invalidates all outstanding tokens.

Docker is unavailable in the current development environment, so no image was built here — and none is required for Vercel. The hosted build, cold-start behavior, peak memory, live-provider quality, and real usage remain unverified until the owner completes the checks above.
