# AI-Powered Work Report Analyzer

An operations workbench that turns free-text technician reports into four structured buckets —
**completed**, **in progress**, **pending**, **blockers** — plus the project code. It is built to
be fact-faithful: it never invents a project ID or a blocker, and a causal sentence becomes both
a pending task and its blocker.

| | |
| --- | --- |
| **Live demo** | `https://your-domain.example` (placeholder — deploy with `deploy/nginx.vps.conf`) |
| **Stack** | Python 3.11 · FastAPI · SQLite · Vite · React 18 · TypeScript |
| **LLM** | **Gemini 3.1 Flash Lite** (primary) + **Gemini 3 Flash Preview** (fallback) via Vertex AI Express (`AQ.` keys) & AI Studio (`AIza` keys), with offline mock engine |
| **Tests** | 41 backend tests (`pytest`) · production build with `tsc` + Vite |

### Demo credentials

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@halcom.local` | `Admin123!` |
| Technician | `tech@halcom.local` | `Tech123!` |

Both accounts and two baseline reports (`CIT-30`, `NET-14`) are seeded on first start. Disable or
change them before exposing the app publicly — they exist for evaluation only.

---

## 1. Fitur dan Teknologi Utama

### 1.1 Analisis Laporan dengan AI (LLM)

Sistem menggunakan **Google Gemini** untuk menganalisis laporan kerja teknisi dalam format teks bebas dan mengekstraksi informasi menjadi 4 kategori terstruktur:

- **Completed**: Pekerjaan yang sudah selesai
- **In Progress**: Pekerjaan yang sedang dikerjakan
- **Pending**: Pekerjaan yang tertunda
- **Blockers**: Hambatan/kendala yang dihadapi
- **Project Code**: Kode proyek yang disebutkan dalam laporan

**Teknologi:**
- **Google Gemini 3.1 Flash Lite** (primary model) - lightweight, fast classification
- **Gemini 3 Flash Preview** (fallback model) - automatic fallback jika primary unavailable  
- **Dual endpoint routing**: Vertex AI Express (`AQ.` prefix) & AI Studio (`AIza` prefix)
- **Fallback chain**: Primary → Fallback → `gemini-flash-latest` alias
- **Mock engine** untuk mode offline (rule-based, tidak perlu API key)
- **Prompt engineering** dengan structured output untuk hasil konsisten
- **Bilingual support**: bahasa Indonesia dan Inggris
- **Thinking budget**: 0 (classification tidak perlu chain-of-thought)

**Contoh:**
Input: *"Project: CIT-30. Instalasi access point selesai. Pengujian koneksi jaringan belum dilakukan karena akses ke switch utama belum diberikan."*

Output:
```json
{
  "project": "CIT-30",
  "completed": ["Instalasi access point"],
  "pending": ["Pengujian koneksi jaringan"],
  "blockers": ["Akses ke switch utama belum diberikan"]
}
```

---

### 1.2 RAG (Retrieval-Augmented Generation)

**RAG** memungkinkan sistem menjawab pertanyaan berdasarkan laporan yang sudah dianalisis sebelumnya, bukan dari "imajinasi" model AI.

**Cara kerja:**
1. Setiap laporan yang dianalisis diubah menjadi **vector embedding** (representasi numerik)
2. Vector disimpan di **vector store** (persistent SQLite)
3. Saat user bertanya, sistem:
   - Mencari laporan yang **relevan** dengan pertanyaan (similarity search)
   - Mengambil maksimal **4 laporan** paling relevan
   - Memberikan laporan tersebut sebagai **context** ke Gemini
   - Gemini menjawab **hanya berdasarkan context** yang diberikan

**Teknologi:**
- **TF-IDF weighted vectors** (keyword-based retrieval)
- **Gemini embeddings** (gemini-embedding-001, 3072 dimensi) - bukan text-embedding-004
- **Hybrid retrieval**: 70% TF-IDF + 30% semantic embeddings
- **Scoped retrieval**: admin lihat semua, technician lihat miliknya, guest lihat session-nya
- **Citations**: setiap jawaban menyertakan sumber laporan `[Report #1 · CIT-30]`
- **Fallback chain**: Jika embedding model unavailable, otomatis fallback ke TF-IDF only

**Contoh:**
Pertanyaan: *"Apa saja kendala di project CIT-30?"*
Jawaban: *"Kendala yang dihadapi adalah akses ke switch utama belum diberikan [Report #1 · CIT-30]"*

---

### 1.3 Authentication & Authorization (JWT + RBAC)

**JWT (JSON Web Token):**
- Token berbasis standar JWT (RFC 7519)
- Signed dengan `JWT_SECRET_KEY` (HMAC-SHA256)
- Expire setelah `JWT_TTL_MINUTES` (default: 720 menit / 12 jam)
- Stateless: tidak perlu session storage di server

**RBAC (Role-Based Access Control):**
- **Admin**: akses penuh (lihat semua laporan, delete any, dashboard overview)
- **Technician**: lihat laporan sendiri + baseline seeded reports, delete milik sendiri
- **Guest**: lihat laporan session sendiri + baseline, tidak bisa delete

**Security:**
- Password di-hash dengan **PBKDF2-SHA256** + per-user salt (100,000 iterations)
- Input validation ketat (email format, password strength)
- Token auto-parsed dari header `Authorization: Bearer <token>`

---

### 1.4 PDF Processing

**Upload PDF → Extract text → Analyze**

**Teknologi:**
- **pypdf** library untuk extract text dari PDF
- Validasi file: max 5 MB, file extension `.pdf`
- Mendukung PDF dengan text layer (bukan scanned image)
- Text hasil extract langsung di-feed ke LLM untuk analisis

**Flow:**
1. User upload PDF via `/api/analyze/pdf`
2. Backend extract text dengan `pypdf`
3. Text dianalisis oleh Gemini (sama seperti text input)
4. Hasil disimpan dengan metadata `source_type: "pdf"` dan `source_filename`

---

### 1.5 Database (SQLite + WAL)

**Teknologi:**
- **SQLite** sebagai database (lightweight, serverless, embedded)
- **WAL mode** (Write-Ahead Logging): concurrent reads saat write, faster performance
- **Foreign Key constraints** untuk data integrity
- **Schema versioning** dengan `PRAGMA user_version = 1` untuk future migrations

**Tables:**
- `users`: data user (id, name, email, password_hash, role, created_at)
- `reports`: laporan yang sudah dianalisis (id, user_id, session_id, report_text, analysis JSON, llm_mode, created_at)
- `report_vectors`: vector embeddings untuk RAG (report_id, tfidf_vector, gemini_embedding)
- `chat_messages`: history chat RAG (id, user_id, session_id, role, content, created_at)

**Seeding:**
- 2 demo users (admin & technician) dengan password default
- 2 baseline reports (CIT-30 & NET-14) untuk testing
- Hanya seed jika database kosong (idempotent)

---

### 1.6 Frontend (React + TypeScript + Vite)

**Stack:**
- **React 18** (UI library dengan hooks)
- **TypeScript** (type-safe JavaScript)
- **Vite** (fast build tool, HMR)
- **No UI framework**: custom CSS, clean dan minimal

**3 Views:**
1. **Analyzer**: input text/PDF → analyze → show result
2. **Reports**: list semua laporan dengan filter & detail
3. **Ops Assistant**: RAG chat interface dengan citation

**Features:**
- **Guest mode**: tidak perlu login, session di localStorage
- **Keyboard shortcuts**: `Ctrl+Enter` atau `Cmd+Enter` untuk analyze
- **Copy result**: 1-click copy JSON result
- **Loading states**: skeleton loading tanpa layout shift
- **Error handling**: retry button, error message jelas
- **Responsive**: desktop (split layout) & mobile (stacked)

---

### 1.7 Deployment (Docker + Nginx)

**Docker Compose:**
- **Backend container**: Python 3.11, uvicorn, FastAPI
- **Frontend container**: Nginx serve static files (Vite build output)
- **Named volume**: `app-data` untuk SQLite persistence
- Port mapping: backend `:8000`, frontend `:8080`

**Nginx (VPS):**
- Serve SPA dari `/var/www/work-report-analyzer`
- Proxy `/api/*` ke backend `127.0.0.1:8000`
- Max upload 10 MB (untuk PDF)
- Read timeout 60s (untuk LLM processing)
- TLS termination dengan certbot (Let's Encrypt)

---

### 1.8 Testing

**Backend Testing (pytest):**
- **41 test cases** mencakup:
  - API endpoints (analyze, auth, reports, RAG, admin)
  - LLM mock engine (offline testing)
  - PDF extraction
  - Database operations (CRUD, scoping)
  - Error handling (400, 401, 403, 404, 502, 503)
  - RBAC authorization

**Coverage:**
- Happy path & edge cases
- Input validation
- Authentication & authorization
- LLM failure scenarios (timeout, invalid response)

---

### 1.9 Monitoring & Health Check

**Health Endpoint** (`/api/health`):
```json
{
  "status": "ok",
  "database": "ok",
  "llm_mode": "live",
  "provider": "gemini",
  "reports_count": 15
}
```

**Checks:**
- Database connectivity
- LLM mode (live/mock/auto)
- Total reports count
- Status: `ok` atau `degraded`

---

## 2. Core contract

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

## 3. Coverage matrix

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

## 4. API reference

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

## 5. Engine modes and key security

- `LLM_MODE=auto` (default) — uses Gemini when `GEMINI_API_KEY` is set, otherwise the
  deterministic mock engine. The app is fully functional offline.
- `LLM_MODE=mock` — always offline. Rule based, handles Indonesian and English phrasing, and
  splits causal clauses (`karena`, `terkendala`, `menunggu`, `blocked by`) into `pending` +
  `blockers`.
- `LLM_MODE=live` — requires a key. Timeouts, network errors and provider `429/5xx` become `503`;
  malformed output becomes `502`. Failures are never disguised as success.

**Model Configuration:**
- **Primary Model**: `GEMINI_MODEL=gemini-3.1-flash-lite` (default, fast & efficient)
- **Fallback Model**: `GEMINI_FALLBACK_MODEL=gemini-3-flash-preview` (auto-retry on 404)
- **Embedding Model**: `GEMINI_EMBEDDING_MODEL=gemini-embedding-001` (3072 dimensions for RAG)
- **Fallback Chain**: Primary → Fallback → `gemini-flash-latest` alias
- **Thinking Config**: `thinkingBudget: 0` (classification task, no chain-of-thought needed)
- **Timeout**: `LLM_TIMEOUT_SECONDS=25` (total budget across all retry attempts)

**Endpoint routing** is automatic from the key prefix:

| Key prefix | Endpoint |
| --- | --- |
| `AQ.` (Vertex AI Express) | `https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key=…` |
| `AIza` (AI Studio) | `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key=…` |

The client works inside one total timeout budget and tries, in order: `GEMINI_MODEL`, then
`GEMINI_FALLBACK_MODEL`, then the `gemini-flash-latest` alias — each on the preferred host and then on
the other host. `thinkingConfig.thinkingBudget` is set to `0` (classification needs no
chain-of-thought) and is dropped automatically for models that reject the field. 

**Performance:**
- Classification typically completes in **1.5–3 seconds** with flash-lite family
- Embedding generation (RAG indexing) uses `gemini-embedding-001` (3072 dimensions)
- Graceful fallback to TF-IDF-only retrieval if embedding model unavailable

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

## 6. Run locally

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

## 7. Docker

```bash
cp backend/.env.example backend/.env     # optional
docker compose up --build                # UI on http://localhost:8080, API on :8000
```

The stack uses a named volume (`app-data`) for SQLite. A named volume inherits the image's
`/app/data` ownership, which keeps the non-root container able to write; bind-mounting a host
folder instead would require matching UID/GID.

---

## 8. VPS deployment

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

## 9. Design and engineering notes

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
