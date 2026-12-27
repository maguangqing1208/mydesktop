# MyDesktop V2 · Open Agent Registry & Personal Knowledge Workbench

A standalone local reference implementation of the MyDesktop interchange format and a user-defined knowledge workbench. No personal topics, notebooks, or examples are seeded. The web UI is the primary interface; a browser extension and CLI support capture and automation. This repository is not intended to overwrite any existing production application.

## Local development

Python 3.10+ and a modern browser. For basic notes and agents, no external packages are required; install dependencies to enable PDF import and the optional PostgreSQL/Supabase backend.

```bash
python -m pip install -r requirements.txt
export MYDESKTOP_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python app.py
```

Windows PowerShell:

```powershell
python -m pip install -r requirements.txt
$env:MYDESKTOP_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
python app.py
```

Open http://127.0.0.1:8000 and sign in with the generated key. Keep it in a safe place; do not commit your database or keys. Local mode uses SQLite; existing V1 databases are migrated in place, so back them up before running. Store data in `mydesktop.sqlite3`.

## Feature overview

- **Bot / Agent registry:** private manifests, tags, classification, source links, immutable versions, explicitly published and revocable share links, JSON import/download. The same agent can be associated with notes and appear in the knowledge network.
- **Knowledge workbench:** user-defined folders and subfolders (slash-separated paths), Markdown preview, wiki links `[[Note title]]` or `[[Folder/Note title]]`, agent links `[[agent:Name]]`, backlinks, relationship graph, note search and explicit asset associations. Duplicate titles require an unambiguous folder path.
- **Compressed archives:** gzip lossless storage for attachments (up to 10 MB per file), original-byte download, PDF text extraction with pypdf (up to 150 pages; scanned documents require OCR), folder/all-vault ZIP export with Markdown, JSON manifests, attachments, and metadata. Already-compressed files may not shrink. Markdown links within the exported folder are mapped to portable note paths. Export is a backup/interchange package, not automated full restore.
- **AI retrieval:** local keyword retrieval works without API keys. Optional OpenAI-compatible embedding and chat providers enable consent-based semantic indexing, cosine similarity and grounded RAG with excerpts. Content is not sent to a model unless explicitly requested. The operator must disclose which provider is configured. Semantic search currently uses exact similarity, not an approximate index.
- **Import profiles:** standard MyDesktop manifest, user-authorized OpenAI Assistant-style JSON, and Dify app-style JSON metadata. These are partial configuration adapters, not official export/download APIs. Dify YAML and executable workflow migration are not supported.
- **Browser extension:** in Chrome/Edge extensions settings, enable developer mode, load the unpacked `browser-extension` directory, configure the HTTPS origin (or localhost), select text and right-click to capture to a user-reviewed draft; right-click Bot/Agent page/link to register source metadata. The in-app bookmarklet provides a fallback. Selected text is conveyed in a URL fragment, which may briefly be visible in browser history; no automatic complete chat capture.

## Optional cloud/test configuration

Use the web app with a user-selected hosting platform and HTTPS. For this Python reference app, run behind a reverse proxy or Cloudflare Tunnel targeting a container/local service. No domain or third-party database is automatically modified. `Dockerfile` includes optional dependencies; mount `/data` for SQLite. Do **not** directly expose the standard-library HTTP server on the public internet; before production, add hardened application hosting, request-rate and resource limits, backup/monitoring, vulnerability review and browser tests.

Set server-side environment variables using your hosting platform's secure settings (see `.env.example`):

- `DATABASE_URL`: Supabase PostgreSQL connection string (prefer dedicated test project; use session pooler if the host is IPv4 only). The app creates a separate `mydesktop_private` schema and enables pgvector in `extensions` if necessary; it does not touch other app tables. Ensure this schema is **not** exposed through Supabase Data API. Configure a least-privilege runtime database role after migration. PostgreSQL integration not live-tested here.
- `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`: configure both for multi-user email sign-up and login; calls Supabase Auth to validate bearer/access tokens, scopes all workspace queries to the verified owner ID. Requires DATABASE_URL. Browser access cookie expires with the access token; sign in again after expiry. Configure email confirmation and landing URL in Supabase Auth. Do not expose the database password.
- `AI_BASE_URL` (include /v1), `AI_API_KEY`, `AI_EMBEDDING_MODEL` and `AI_CHAT_MODEL`: optional model configuration. Without these, local search works and AI-only controls remain disabled. API key stays on server.

For Cloudflare Tunnel, configure a staging hostname pointing to an always-on service, set `--secure-cookie` for HTTPS, and test owner isolation, share revocation, attachment upload, AI calls and browser behavior before promotion. The user's production stack can instead integrate the interchange protocol directly into its existing web app.

## Open exchange and API

The project's portable JSON schema is **mydesktop.agent/v1** (not an official universal vendor standard):

```json
{"schema":"mydesktop.agent/v1","kind":"agent","name":"Example Agent","version":"1.0.0","source_platform":"Custom","source_url":"https://example.org/agent","instructions":"Explain the supplied material.","model":"your-model","tools":["search"],"tags":[],"collection":""}
```

Only using authorized config; do not copy secrets or protected third-party runtime components. Normal share URLs cannot recover private instructions or install a closed platform bot by themselves.

| Method | API |
|---|---|
| GET/POST | /api/assets |
| POST | /api/import (payload + profile) |
| POST | /api/assets/{id}/versions |
| POST/DELETE | /api/assets/{id}/share |
| GET | /api/public/{token}/download (public manifest) |
| GET/POST | /api/notes |
| PUT/DELETE | /api/notes/{id} |
| GET/POST/DELETE | /api/collections |
| POST | /api/pdf |
| POST | /api/notes/{id}/attachments |
| GET/DELETE | /api/attachments/{id} |
| GET | /api/vault/export |
| POST | /api/knowledge/search, /index, /ask |

Private endpoints require local access key or Supabase user JWT as Bearer token; no credentials in URLs. Public manifest shares only the selected release and can be revoked (downloaded copies cannot be recalled). Browser private writes also require the custom header. URL fragment drafts: `/#clip=<encoded JSON>`, `/#agent=<encoded JSON>`, `/#import=<encoded share URL>`.

Optional CLI:

```bash
# Uses MYDESKTOP_KEY locally or MYDESKTOP_TOKEN (access token) for remote.
python mdctl.py list-agents
python mdctl.py push-agent agent.json
python mdctl.py push-note note.json
python mdctl.py download 'https://example.org/s/share-token' agent.json
python mdctl.py export vault.zip
```

## Verification and current limitations

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

The local integration tests cover V1 behavior, owner isolation, migration, compressed archives, PDF extraction, keyword search and mocked model calls; real Supabase, AI services, and full browser tests need staging. No account or private data is created on your behalf. Browser extension capture and PWA manifest are supplied; native mobile app packaging/offline sync are not part of this reference app. The platform is not a full executable Agent runtime, enterprise-grade hosting, or public marketplace.
