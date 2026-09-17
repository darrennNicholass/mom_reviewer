# Private data and safe publication

## Access and document processing

Only a valid member session can invoke `/review`. The shared password is checked server-side using a timing-safe comparison of fixed-length digests. Cookies are HttpOnly, SameSite=Strict, and Secure on Vercel/production HTTPS. This is a shared access gate, not individual accounts or proof of membership.

Vercel uses a four-hour HMAC-signed cookie so authentication survives cold starts and instance changes. The signing key is domain-separated from the server-only member password. Set a strong randomly generated member password. Neither the password nor signing key is sent to the browser. Tampered, expired, and previous-password cookies are rejected. Logout deletes the browser cookie; stateless sessions cannot revoke a copied token individually. Rotate `MEMBER_PASSWORD` and apply it to all active deployments to invalidate all sessions.

Local process mode keeps opaque token digests in bounded memory and revokes them on logout/restart. Serverless failed-login limits and review admission limits are per instance, not global across Vercel's fleet. They reduce ordinary repeated attempts but are not a distributed abuse-control guarantee. Use the hosting firewall's available controls when deploying, without adding accounts or a session database to this application.

Wrong-password attempts are limited per client address and per running instance. Unauthorized uploads are rejected before reading their body. Origin checks, explicit CORS, bounded request bodies, PDF signatures, native PDF preflight, and a 50-page processing limit protect the review route. Only one review runs per warm instance at a time; Vercel may scale to additional instances. The effective PDF limit on Vercel is 4 MiB, below its 4.5 MB request-body cap. There is no OCR: use unlocked, text-based PDFs.

The app serves only `frontend/`; private data, source files, environment files, Git metadata, and reports have no download routes. The browser renders findings as text, with a restrictive Content Security Policy and no external scripts/fonts/analytics. Responses are marked no-store. Browser memory still contains the current review until cleared, navigation, or page closure.

Uploaded PDFs use temporary files. Normal success, parser errors, provider errors, and client disconnects trigger cleanup; after a disconnect the worker completes before the file and processing slot are released, while the process remains alive. A crashed worker also triggers parent cleanup. Abrupt termination of the entire host can prevent application cleanup; serverless shutdown can interrupt cleanup, and warm scratch storage can persist between invocations until the instance is discarded. Do not treat deletion as a forensic secure-erase guarantee. No uploads or reviews are intentionally persisted by the application.

Parsed content of the submitted document goes to the configured AI provider. Provider retention and organization authorization are external configuration, not guarantees made by this app. See [deployment.md](deployment.md). The AI receives fixed structural descriptions derived from retrieval, never private source chunks, filenames, attendee details, or reference-specific facts. Prompt instructions are separated from untrusted document text; no tools or document-download functions are provided to the model.

### Provider exposure: an accepted, deliberate tradeoff

The configured provider is Gemini on its **free tier**. Google's Gemini API Additional Terms state that for Unpaid Services it uses submitted content and responses to improve its products, that human reviewers may read and annotate API input and output, and that sensitive, confidential, or personal information should not be submitted to Unpaid Services.

Because this application sends the parsed text of the uploaded MoM — including attendee names and meeting content — **the document under review is exposed to that handling.** The owner has accepted this knowingly. Do not read the rest of this document as implying the uploaded document is confidential end to end.

The protections described here are real but narrower than they may appear:

- Confidential **reference** material never reaches the model. That boundary is enforced in code and tested.
- The **uploaded** document does reach the model, and on the free tier it falls under the Unpaid Services terms above.

Switching the key to a billing-enabled Cloud project makes it a Paid Service, where Google does not use prompts to improve products. That was considered and declined on cost grounds. Anyone reusing this project should make this decision themselves rather than inheriting it, and should not upload documents whose confidentiality obligations conflict with the free-tier terms.

## Original repository audit

The original Git repository tracked 41 confidential PDFs, 41 parser reports, and five Chroma artifacts. Those 87 files have been removed from the index while keeping their local files. Their content remains in old commits and potentially remote copies. `.gitignore` alone cannot remove committed history.

Do **not** change the original repository's visibility to public. Its current remote visibility has not been verified. If it was ever public or shared, review exposure with the repository owner; removing files does not retract previous downloads or forks. The audit found no common credential patterns in the examined historical text blobs, which is not proof that all possible secret formats are absent.

No Git history has been rewritten, no force-push performed, and no private local PDF deleted. The original raw-output diagnostic scripts are retained locally under ignored `output/legacy-tools/`; the source entry points now direct developers to aggregate-only checks. The obsolete scaffold no longer overwrites parser fixes.

## Publish a new, clean source repository

The Vercel source export uses an explicit list of application files and selected source directories. `.vercelignore` separately limits CLI source uploads, and `vercel.json` excludes private/local artifacts from function packaging. Only public model weights are generated during the build. It excludes `.git`, PDFs, Chroma, reference bundles, local reports, logs, environment files, models, caches, obsolete tools, and the old audit narrative. The selected README screenshots show only the synthetic interface.

```powershell
python scripts/export_public_source.py
Set-Location output/public-release-vercel
git init -b main
git add .
git diff --cached --stat
# Inspect this source-only staging area before the first commit.
git commit -m "Initial public MoM Reviewer source"
```

Create a new empty repository under your account and connect that destination from inside the exported directory. Do not copy `.git`, push `--mirror`, use the old remote, or fork the original repository. Push only the new source history. Git author configuration, repository creation, and remote publication are left to the hosting account setup; none has been fabricated here.

The export writes `release-manifest.json` with SHA-256 per included file and refuses to overwrite an existing destination. It also **refuses to run at all** if a published file would leak private data: a `.env.example` that assigns a sensitive key, or any release input containing the password, provider key, bundle token, checksum, private repository name, or pinned commit found in the local `.env`. Note that `.env.example` is deliberately not ignored by Git because it ships with the release — never put real values in it. The guard names the offending file and variable without printing the value.

For a later release, use `--output output/public-release-vercel-next`. Inspect newly added source for credentials and confidential comments before every publication; automated checks cannot detect every possible secret format embedded in otherwise valid source code.

If preserving the old Git history is mandatory, repository-wide history cleanup and remote coordination are a separate operation requiring explicit authorization. Keep the repository private until that operation and independent verification are complete. The new source-only repository avoids rewriting or destroying the user's existing history.

## Keep private

- Raw references, vectors, private bundles, source filenames, and parser reports.
- Uploaded PDFs, screenshots of real reviews, prompts, responses, and diagnostic transcripts containing real content.
- `.env`, member password, provider credential, private download token, and host account credentials.
- The original repository and all of its branches, tags, backups, and remote copies containing confidential history.

Use `python scripts/check_local_documents.py` for aggregate-only local parser/validator checks. The explicitly invoked CLI `scripts/run_review.py` prints the user's own review for local use; keep that output private. No background workflow sends diagnostic content to chat or another service.
