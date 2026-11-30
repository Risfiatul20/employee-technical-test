# AI-Powered Work Report Analyzer

An operations workbench that turns free-text technician reports into four structured buckets —
**completed**, **in progress**, **pending**, **blockers** — plus the project code. It is built to
be fact-faithful: it never invents a project ID or a blocker, and a causal sentence becomes both
a pending task and its blocker.

| | |
| --- | --- |
| **Live demo** | `https://your-domain.example` (placeholder — deploy with `deploy/nginx.vps.conf`) |
| **Stack** | Python 3.11 · FastAPI · SQLite · Vite · React 18 · TypeScript |
| **LLM** | Gemini (Vertex AI Express `AQ.` keys and AI Studio `AIza` keys) with an offline mock engine |
| **Tests** | 41 backend tests (`pytest`) · production build with `tsc` + Vite |

### Demo credentials

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@halcom.local` | `Admin123!` |
| Technician | `tech@halcom.local` | `Tech123!` |

Both accounts and two baseline reports (`CIT-30`, `NET-14`) are seeded on first start. Disable or
change them before exposing the app publicly — they exist for evaluation only.

---

## 1. Core contract

`POST /api/analyze` is **public**: no token is required, and an invalid token is treated as a
guest instead of returning `401`. The response body contains exactly five root keys; metadata
travels in headers.

```bash
curl -s -X POST http://127.0.0.1:8000/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"report_text":"Project: CIT-30. Instalasi access point selesai. Pengujian koneksi jaringan belum dilakukan karena akses ke switch utama belum diberikan oleh tim terkait."}'
```

```json
{
  "project": "CIT-30",
  "completed": ["Instalasi access point"],
  "in_progress": ["Konfigurasi VLAN"],
  "pending": ["Pengujian koneksi jaringan", "Dokumentasi pekerjaan"],
  "blockers": ["Akses ke switch utama belum diberikan"]
}
```

Headers: `X-Report-Id`, `X-LLM-Mode` (`live` / `mock`), and `X-Session-Id` for guest scopes.

| Condition | Status | `code` |
| --- | --- | --- |
| Valid report | `200` | — |
| Malformed JSON, missing/empty/non-string `report_text`, > 25,000 chars | `400` | `INVALID_INPUT` |
| Upstream timeout, network error, provider `429`/`5xx` | `503` | `LLM_UNAVAILABLE` |
| Unparseable or schema-invalid model output | `502` | `LLM_INVALID_RESPONSE` |

`report_text` is trimmed, list items are trimmed / deduplicated case-insensitively, and `project`
is `null` when the report does not state one. `project` is always present as a key.

---

## 2. Coverage matrix

| Requirement | Where | Status |
| --- | --- | --- |
| Core `/api/analyze` contract, guest access | `app/main.py` | Done |
| Compound sentence → `pending` + `blockers` | `app/llm.py` (prompt + mock rules) | Done |
| **1. SQLite persistence** (WAL, FK, seed) | `app/db.py`, `app/seed.py` | Done |
| **2. JWT authentication** | `app/auth.py` | Done |
| **3. RBAC** (admin / technician / guest) | `app/auth.py`, `app/db.py` | Done |
| **4. PDF upload + extraction** | `app/pdf_utils.py` | Done |
| **5. Persistent vector store + RAG** | `app/rag.py` | Done |
| **6. Persistent chat history** | `app/rag.py`, `app/db.py` | Done |
| **7. Health endpoint** | `app/main.py` | Done |
| **8. Docker, compose and VPS nginx** | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `deploy/` | Done |
| Frontend workbench (3 views, no login wall) | `frontend/src` | Done |

---

## 3. API reference

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/analyze` | optional | Analyze report text, persist, index |
| `POST` | `/api/analyze/pdf` | optional | Analyze an uploaded PDF (`multipart/form-data`, field `file`) |
| `POST` | `/api/extract-pdf` | — | Extract PDF text for the preview textarea |
| `POST` | `/api/auth/register` | — | Create a `technician` account |
| `POST` | `/api/auth/login` | — | `{access_token, token_type, user}` |
| `GET` | `/api/auth/me` | required | Current user (`401` when missing/invalid) |
| `GET` | `/api/reports` | optional | Scoped list + summary counts |
| `GET` | `/api/reports/{id}` | optional | Report detail, including source text |
| `DELETE` | `/api/reports/{id}` | required | Admin: any · Technician: own only · Guest: `401` |
| `GET` | `/api/admin/overview` | admin | Totals, completion ratio, blockers by project, counts per user |
| `POST` | `/api/rag/chat` | optional | Grounded answer with citations |
| `GET` | `/api/rag/history` | optional | Ordered conversation history |
| `DELETE` | `/api/rag/history` | optional | Clear the caller's history |
| `GET` | `/api/health` | — | `{status, database, llm_mode, provider, reports_count}` |

Scoping rules: `admin` sees everything, `technician` sees own reports plus the seeded baseline,
guests see their `X-Session-Id` reports plus the baseline (seeded reports are never deletable by
technicians).

RAG retrieval is scoped by the same rules, returns at most four reports, and answers only from
those chunks. Citations look like `[Report #1 · CIT-30]`; when nothing relevant is found the
assistant says so and returns no citations.

---

## 4. Engine modes and key security

- `LLM_MODE=auto` (default) — uses Gemini when `GEMINI_API_KEY` is set, otherwise the
  deterministic mock engine. The app is fully functional offline.
- `LLM_MODE=mock` — always offline. Rule based, handles Indonesian and English phrasing, and
  splits causal clauses (`karena`, `terkendala`, `menunggu`, `blocked by`) into `pending` +
  `blockers`.
- `LLM_MODE=live` — requires a key. Timeouts, network errors and provider `429/5xx` become `503`;
  malformed output becomes `502`. Failures are never disguised as success.

**Endpoint routing** is automatic from the key prefix:

| Key prefix | Endpoint |
| --- | --- |
| `AQ.` (Vertex AI Express) | `https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key=…` |
| `AIza` (AI Studio) | `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key=…` |

The client works inside one total timeout budget and tries, in order: `GEMINI_MODEL`, then
`GEMINI_FALLBACK_MODEL`, then the `gemini-flash-latest` alias — each on the preferred host and then on
the other host. `thinkingConfig.thinkingBudget` is set to `0` (classification needs no
chain-of-thought) and is dropped automatically for models that reject the field. With the flash-lite
family a report is classified in roughly 1.5–3 seconds; the default embedding model is
`gemini-embedding-001` (3072 dimensions).

**Security posture**

- API keys live only in `backend/.env` (git-ignored) or the platform secret manager. Nothing is
  exposed to the frontend: the browser only talks to relative `/api/...` paths.
- No `VITE_*` secret exists, and `dist/` is scanned for keys before release.
- JWTs are signed with `JWT_SECRET_KEY` (replace the placeholder in production) and expire after
  `JWT_TTL_MINUTES`; passwords use PBKDF2-SHA256 with a per-user salt.
- Report text is wrapped in `<work_report>` and retrieved chunks in `<report>`; both are declared
  untrusted data in the system instruction, so embedded instructions are ignored.
- Never commit `.env`, `data/` or `*.db`. `.gitignore` already covers them.

---

## 5. Run locally

```bash
# Backend
cd backend
python -m venv .venv
source .venv/Scripts/activate        # Windows (Git Bash); use .venv/bin/activate elsewhere
pip install -r requirements.txt
cp .env.example .env                 # optional: add GEMINI_API_KEY for live mode
uvicorn main:app --reload --port 8000
```

```bash
# Frontend
cd frontend
npm install
npm run dev                          # http://localhost:5173, proxies /api to 127.0.0.1:8000
```

```bash
# Tests and production build
cd backend && pytest -v
cd frontend && npm run build
```

If port `8000` is already taken by another app on your machine, run the API on another port and point
the dev proxy at it:

```bash
cd backend && uvicorn main:app --port 8010
cd frontend && API_PROXY_TARGET=http://127.0.0.1:8010 npm run dev
```

Open `http://localhost:5173`. The header shows `Mock Engine` or `Live · Gemini` based on
`/api/health`. `Ctrl+Enter` (or `Cmd+Enter`) runs the analysis; guest session IDs and chat history
persist in `localStorage` and SQLite.

---

## 6. Docker

```bash
cp backend/.env.example backend/.env     # optional
docker compose up --build                # UI on http://localhost:8080, API on :8000
```

The stack uses a named volume (`app-data`) for SQLite. A named volume inherits the image's
`/app/data` ownership, which keeps the non-root container able to write; bind-mounting a host
folder instead would require matching UID/GID.

---

## 7. VPS deployment

1. Build and upload the SPA:
   ```bash
   cd frontend && npm ci && npm run build
   sudo mkdir -p /var/www/work-report-analyzer
   sudo cp -r dist/* /var/www/work-report-analyzer/
   ```
2. Run the API on loopback (systemd + uvicorn, or `docker compose up -d backend`), with a real
   `.env` containing `JWT_SECRET_KEY` and the Gemini key.
3. Install the nginx site:
   ```bash
   sudo cp deploy/nginx.vps.conf /etc/nginx/sites-available/work-report-analyzer
   sudo ln -s /etc/nginx/sites-available/work-report-analyzer /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```
   The config serves `index.html` for SPA routes, proxies `/api/` to `127.0.0.1:8000`, allows
   `10M` uploads (5 MB PDF limit plus multipart overhead) and sets a 60 s read timeout.
4. Terminate TLS with certbot and set `CORS_ORIGINS` to your real origin if the UI is served from a
   different host than the API.

---

## 8. Design and engineering notes

- **Layout** — three focused views (Analyzer, Reports, Ops Assistant) behind a 56 px hairline
  header. The analyzer is a 42/58 split on desktop and stacked on mobile.
- **Visual system** — light canvas `#F7F8FA`, white surfaces, 1 px `#E4E7EC` hairlines, slate-black
  primary action, 8 px cards and 6 px controls. Status colors are muted tints with a 2 px top
  accent bar; counts and timestamps use tabular numerals in JetBrains Mono.
- **Motion** — 150–200 ms transitions on `cubic-bezier(0.23, 1, 0.32, 1)`, `active:scale(0.98)` on
  buttons, copy buttons that flip to “Copied” for 1.8 s, and reduced-motion support.
- **Resilience** — loading uses matched 2×2 skeletons (no layout shift), errors keep the report
  text and offer Retry.
- **Retrieval** — TF-IDF weighted term vectors stored per report plus a coverage score, blended
  70/30 with Gemini embeddings when available. Chunks are single documents per report; if report
  volume grows, add chunking and FTS5 before raising `k`.
- **Schema** — `PRAGMA user_version = 1` is recorded for future migrations; tables are created with
  `IF NOT EXISTS` and seeding runs only when the database is empty.
