# LaTeX Studio Collaboration, Offline-Owner Sync & Smooth PDF Zoom Design

**Date:** 2026-12-29  
**Repo:** `Mahbub0001/antigravity-latex-studio`  
**Selected Approach:** Approach 2 — Minimal Zero-Bloat Free Stack (`Vercel` + `Supabase` + `Koyeb Free` + `SHA-256 PDF Cache` + `Yjs Debounced Realtime`)

---

## 1. Intent & Goals

Enable multi-user Overleaf-style collaboration directly inside LaTeX Studio while keeping the existing solo local Antigravity/MCP/CLI workflow 100% intact, fast, and offline-capable:

1. **Dual-Mode Seamless Experience:** Works standalone locally (Antigravity sidecar, Claude Code, Codex, Cursor, OpenCode via MCP/CLI, zero cloud required) AND supports Cloud Collaboration per project when shared.
2. **Simple Username/Password Auth (No OAuth):** Unique case-insensitive `username` + `password` signup/login. No Google OAuth or email verification required.
3. **Username-Based Access Control:** Project Owner adds collaborators by `username` with `editor` or `viewer` role, changes roles inline, or revokes access immediately. Permissions are strictly enforced server-side.
4. **Offline-Owner Collaboration + Bi-Directional Sync:** Invited editors can edit, upload figures, and compile PDFs 24/7 via the Vercel web studio + Koyeb Free compile worker even when the Owner's PC is powered off. When the Owner later opens LaTeX Studio or uses Antigravity MCP locally, cloud changes sync safely to local disk (with conflict protection), and local AI/manual edits sync back up to collaborators.
5. **Pointer-Anchored Smooth PDF Zoom:** Fix `Ctrl/Cmd + Wheel` (and pinch-to-zoom) in `build_ui.py` so zooming scales directly around the cursor position with zero scroll jump or canvas flicker.

### Non-Goals / Anti-Goals
- **No Cloudflare R2 / extra storage account:** Uses Supabase Storage (1 GB free) strictly for binary assets (`figures/`, PDFs inside projects) and Postgres for `.tex`/`.bib` text files + metadata. Compiled `main.pdf` stays out of permanent Storage (`shortcut: swap storage adapter to Cloudflare R2/S3 if total uploaded assets approach 1GB`).
- **No third-party OAuth / email server dependency.**
- **No feature bloat:** No comment threads, git diff viewer, or separate React rewrite — reuse `build_ui.py`'s existing Academic TeX Teal studio & accessible modal/theme/tree components.

---

## 2. Constraints & Environment Facts

- **Supabase:** Free Tier (500 MB Postgres, 1 GB Storage, 200 concurrent Realtime connections, 2 GB/mo egress, Edge Functions 150s wall time). Organization: `Mahbub0001's Org` (`qnnvnuwrdoihwabmojqw`). Project choice (`latex-studio-collab` new $0 project vs restoring paused project) must be confirmed with the user before provisioning.
- **Vercel:** GitHub-connected deploy from `main`. Serving pre-built `public/index.html` + `vercel.json` SPA/API rewrites requires zero manual Vercel secret configuration.
- **Koyeb Free:** 1 instance, 0.1 vCPU, 512 MB RAM, no sleep, Docker deploy from `compile-worker/`. Must guard Tectonic concurrency (1 compile at a time, queued) and use SHA-256 content-addressed PDF caching so repeated compiles hit cache in <50ms without running Tectonic.
- **Accessibility & Simplicity:** Maintain WCAG AA+ contrast across Dark/Light themes, `role="dialog"`, `aria-modal="true"`, focus trapping, `Esc` dismiss, keyboard focus rings, and read-only enforcement for Viewers.

---

## 3. Architecture Overview

### 3.1 Approach Chosen (vs Alternatives)
- *Rejected — Local + Cloudflare Tunnel only:* Fails when Owner's laptop is off.
- *Rejected — Vercel + Supabase + Cloudflare R2:* Adds extra Cloudflare account/S3 keys/CORS setup when Supabase Storage 1 GB easily holds 100–500 academic papers once compiled PDFs live in cache.
- *Chosen — Vercel (Static Web UI + Rewrites) + Supabase (Postgres, Storage, Edge Function `collab-api`, Realtime Broadcast/Presence) + Koyeb Free (`compile-worker`):*
  - **Single Shared Frontend (`build_ui.py`):** Generates both local `latex_studio.html` and Vercel `public/index.html` (`--web`). Every UI improvement (themes, file tree, SyncTeX, smooth zoom) works identically everywhere.
  - **Zero Secrets in Client/Vercel:** Browser holds only Supabase URL + publishable/anon key + user's JWT. All DB/Storage/RBAC/Compile-worker calls route through the Supabase Edge Function `collab-api` (which natively receives `SUPABASE_URL` & `SUPABASE_SERVICE_ROLE_KEY`).

---

## 4. Database Schema & Server-Enforced Access Control

### 4.1 Postgres Tables (Supabase Migration)
- `private_config (key text primary key, value text not null)` — RLS enabled with zero public policies; stores auto-generated `jwt_secret` (256-bit random hex) so user never configures one manually.
- `collab_users`:
  - `id uuid primary key default gen_random_uuid()`
  - `username text unique not null` (stored lowercase; validated `^[a-z0-9_.-]{3,32}$`)
  - `password_hash text not null` (`pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>`)
  - `created_at timestamptz default now()`
- `collab_projects`:
  - `id uuid primary key default gen_random_uuid()`
  - `slug text not null`
  - `title text not null`
  - `owner_id uuid not null references collab_users(id) on delete cascade`
  - `doc_class text default 'article'`
  - `cloud_revision bigint not null default 1`
  - `updated_at timestamptz not null default now()`
- `collab_members`:
  - `project_id uuid not null references collab_projects(id) on delete cascade`
  - `user_id uuid not null references collab_users(id) on delete cascade`
  - `role text not null check (role in ('owner','editor','viewer'))`
  - `added_by uuid references collab_users(id)`
  - `created_at timestamptz not null default now()`
  - `primary key (project_id, user_id)`
- `collab_files`:
  - `id uuid primary key default gen_random_uuid()`
  - `project_id uuid not null references collab_projects(id) on delete cascade`
  - `path text not null` (POSIX relative path, validated against traversal / dangerous extensions)
  - `kind text not null check (kind in ('text','binary'))`
  - `content_text text` (editable files up to 1 MB)
  - `yjs_state_b64 text` (base64 Yjs encoded doc state for CRDT join recovery)
  - `storage_path text` (path inside private Storage bucket `latex-assets` for binaries)
  - `sha256 text not null`
  - `size_bytes integer not null default 0`
  - `updated_by uuid references collab_users(id)`
  - `updated_at timestamptz not null default now()`
  - `unique (project_id, path)`
- `collab_compile_cache`:
  - `source_hash text primary key` (SHA-256 of sorted `(path, sha256)` across all project files)
  - `storage_pdf_path text not null` (short-lived cached PDF in `latex-compile-cache` bucket or Koyeb disk cache)
  - `synctex_gz_b64 text` (cached SyncTeX data for instant cloud inverse search)
  - `page_count integer not null default 0`
  - `compile_time_s numeric(6,2) not null default 0`
  - `created_at timestamptz not null default now()`

All tables enable RLS (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY`) with zero direct `anon` write access — all mutations flow through `collab-api` Edge Function using `service_role` + verified JWT + explicit role check.

### 4.2 Role Matrix (Enforced by `collab-api` on Every Endpoint)

| Action | Owner | Editor | Viewer |
| :--- | :---: | :---: | :---: |
| List/Open project, read files, view PDF, SyncTeX, ZIP/PDF export | ✅ | ✅ | ✅ |
| Edit `.tex`/`.bib`, create/rename/move/delete/upload files, Compile PDF | ✅ | ✅ | ❌ (`403`) |
| Add collaborator by username, change role (`editor` ↔ `viewer`), remove member | ✅ | ❌ (`403`) | ❌ (`403`) |
| Rename/delete cloud project | ✅ | ❌ (`403`) | ❌ (`403`) |

---

## 5. Edge Function API (`supabase/functions/collab-api/index.ts`)

Routes under `/collab-api/*` (accessible via Vercel rewrite `/api/cloud/*` and directly from local `server.py`):
- `GET  /health` — returns status + whether Koyeb compile worker URL is configured.
- `POST /auth/signup` — validates username (`^[a-z0-9_.-]{3,32}$`) & password (len >= 8), creates Supabase Auth user (`${username}@users.latexstudio.local`, `email_confirm: true`), inserts `collab_profiles`, signs in and returns `{ access_token, refresh_token, user: { id, username } }`.
- `POST /auth/login` — resolves `username` -> Supabase Auth `signInWithPassword`, returns `{ access_token, refresh_token, user: { id, username } }`.
- `POST /auth/refresh` — exchanges `refresh_token` for fresh session.
- `GET  /auth/me` — validates Supabase Auth JWT, returns `{ user: { id, username } }`.
- `GET  /projects` — lists cloud projects where user is a member, including `role`, `owner_username`, `updated_at`.
- `POST /projects` — creates cloud project + inserts owner in `collab_members`, optionally uploads initial files manifest.
- `GET  /projects/:id` — returns project metadata, current user `role`, file tree/contents/hashes, member list, latest cached PDF (if available).
- `GET  /projects/:id/manifest` — lightweight `{ cloud_revision, files: [{ path, kind, sha256, updated_at }] }` for fast local↔cloud sync checks.
- `POST /projects/:id/files/snapshot` — (`owner|editor`) batch-upserts modified text files (`path`, `content_text`, optional `yjs_state_b64`, `expected_sha256` optimistic guard), increments `cloud_revision`.
- `POST /projects/:id/files/upload` — (`owner|editor`) uploads binary asset (`figures/*` up to 10 MB) to `latex-assets` Storage + updates `collab_files`, increments `cloud_revision`.
- `POST /projects/:id/entries/create|rename|move|delete` — (`owner|editor`) mirrors studio tree actions safely on `collab_files` + Storage.
- `GET  /projects/:id/assets?path=...` — (`owner|editor|viewer`) streams signed/authenticated binary asset for in-pane Figure Preview & PDF compilation.
- `POST /projects/:id/members` — (`owner`) looks up target `username` (case-insensitive, rejects self-overwrite of owner), upserts `{ project_id, user_id, role }` (`editor` | `viewer`). Returns `404` if username doesn't exist.
- `PATCH /projects/:id/members/:userId` — (`owner`) updates role (`editor` | `viewer`).
- `DELETE /projects/:id/members/:userId` — (`owner`) removes collaborator (`userId != owner_id`).
- `POST /projects/:id/compile` — (`owner|editor`) computes `source_hash`:
  1. Checks `collab_compile_cache` (cache hit returns cached PDF + SyncTeX immediately!).
  2. Otherwise calls `KOYEB_COMPILE_URL/compile` with `X-Worker-Secret` and project files bundle -> saves result in cache -> returns `{ success, pdf_base64, synctex_gz_b64, page_count, compile_time, cached }`.
- `POST /projects/:id/cache-pdf` — (`owner`) lets Owner's local Tectonic upload freshly compiled PDF + SyncTeX to `collab_compile_cache` (gives instant previews even before/without Koyeb!).
- `POST /projects/:id/synctex` — (`owner|editor|viewer`) inverse search against cached SyncTeX (or client uses existing context-weighted offline text matcher).

---

## 6. Realtime Sync & Offline-Owner Bi-Directional Sync

### 6.1 Browser Multi-User Editing (Yjs + Supabase Realtime)
- When a cloud project is open:
  - Subscribe to Supabase Realtime channel `collab:proj:<project_id>` (`Broadcast` + `Presence`).
  - **Presence** broadcasts `{ username, role, activeFile }` → header shows compact online pills (`@jinar · Editing main.tex`).
  - **CRDT Document Sync (Yjs):** Maintain one `Y.Doc` (`Y.Map` of `path -> Y.Text`) loaded lazily/bundled via ES module (`esm.sh/yjs@13` with clean fallback to revision-based polling/HTTP 409 if CDN unreachable).
  - **120ms Debounce:** Local typing applies to `Y.Text` and batches binary updates every `120ms` before emitting over Realtime Broadcast (`event: 'yjs-update'`).
  - **Security guard on receive:** Client only applies `yjs-update` broadcasts whose claimed `senderId` belongs to the project's known `owner`/`editor` member IDs; server persistence endpoints enforce JWT + `role IN ('owner','editor')` independently.
  - **Viewers:** `<textarea>` set `readOnly`, file-tree mutating buttons hidden, no `yjs-update` emitted; incoming `yjs-update` and Presence updates stream live into the viewer's screen in real time!
  - **Snapshot Persistence:** Active editors flush dirty text files (`POST /projects/:id/files/snapshot`) 1.2s after typing pauses and on `beforeunload` (`keepalive: true`), ensuring edits persist to Postgres even if the Owner's PC is offline and all collaborators close their tabs.

### 6.2 Local Antigravity Plugin ↔ Cloud Sync (`skills/latex-studio/scripts/cloud_sync.py` + `server.py`)
- Cloud credentials (`api_base`, `token`, `username`) stored in `runtime_state.json["cloud_auth"]` when owner signs in from local Studio.
- Each synced local project records `cloud` state in `<project_dir>/metadata.json`:
  `{ "cloud": { "project_id": "<uuid>", "last_revision": N, "synced_hashes": { "main.tex": "..." } } }`
- **When Owner opens Studio / `checkDiskSync()` polls / MCP `compile` runs:**
  - `server.py` exposes local bridge endpoints (`/api/cloud/session`, `/api/cloud/projects/{id}/link`, `/api/cloud/projects/{id}/sync`).
  - Sync algorithm (`reconcile_local_with_cloud`):
    1. Compare local files' SHA-256 against `synced_hashes`, and cloud `files[].sha256` against `synced_hashes`.
    2. **Cloud changed only** (e.g. collaborators edited while Owner's laptop was off) → download updated files & binaries safely into local `<project_dir>` -> existing `checkDiskSync()` refreshes open editor + PDF!
    3. **Local changed only** (e.g. Owner or Antigravity MCP edited locally) → push changed `.tex`/figures to Cloud (`POST /files/snapshot` / `/files/upload`) + push compiled PDF hash cache (`POST /cache-pdf`) so remote collaborators see Antigravity's AI edits immediately!
    4. **Both changed on the same file** → return `409` conflict list so the Studio shows the Conflict Banner (`Keep Cloud Version` / `Keep Local Version`) without ever silently overwriting either side!

---

## 7. Koyeb Free Compile Worker (`compile-worker/`)

- **Files:**
  - `compile-worker/Dockerfile`: Based on `python:3.11-slim`, installs `tectonic` binary (pinned release), `fontconfig`, `fonts-noto-core`, `fonts-lohit-beng` (Bengali Unicode support), and pre-warms Tectonic's cache during `docker build` with a small dummy `IEEEtran`/`article` XeTeX compile so first cold compile stays fast and well inside 512 MB RAM.
  - `compile-worker/compile_server.py`: FastAPI service:
    - Auth middleware checks `X-Worker-Secret` (if configured).
    - `GET /health` → `{ "status": "ok", "engine": "Tectonic ...", "cache_entries": N }` (UptimeRobot-compatible).
    - `POST /compile` → accepts `{ source_hash, files: [{ path, kind, content_text | data_base64 }], main_file }`:
      - **LRU Disk/Memory Cache (`/tmp/pdf_cache`, max ~150 MB):** Cache hit returns immediately without spawning Tectonic.
      - **Concurrency Guard (`threading.Semaphore(1)` + queue timeout):** Ensures only 1 Tectonic process runs at once inside Koyeb's 512 MB RAM limit, preventing OOM crashes.
      - Automatically applies the same pure-XeTeX Bengali HarfBuzz hook when Bengali Unicode chars are detected.
      - Returns `{ success, pdf_base64, synctex_gz_b64, page_count, compile_time, error, cached }`.

---

## 8. UI/UX & Accessibility Design (`build_ui.py`)

1. **Minimal Top-Bar Additions (No Clutter):**
   - Left/Right status area adds:
     - **Collaborator Presence Strip** (hidden when solo/local): up to 3 compact initial avatars + count tooltip (`@jinar (Editor)`).
     - **Viewer Badge** (only when `role === 'viewer'`): crisp pill `View Only` (`aria-live="polite"`).
     - **Share / Collab Button** (`Share` icon + label on desktop): opens Share Modal; shows green sync dot when Cloud Sync is active.
     - **Account Pill** (`Sign In` / `@username`): opens compact Sign In / Create Account modal.
2. **Accessible Modals (using existing `.ls-modal-backdrop` + `trapModalFocus` + `Esc`):**
   - **Auth Modal (`authModal`):** Toggle tab (`Sign In` / `Create Account`), `username` (`autocomplete="username"`), `password` (`autocomplete="current-password"` / `"new-password"`), inline accessible validation (`role="alert"`), zero email/OAuth clutter.
   - **Share & Permissions Modal (`shareModal`):**
     - When project is local-only: single primary button **"Enable Cloud Sync & Share"** (explains clearly: *"Syncs source files to cloud so teammates can edit even when your PC is off"*).
     - When Cloud-linked:
       - **Invite Form** (Owner only): Username input + Role select (`Editor` / `Viewer`) + `Add` button.
       - **Share Link Row**: Copyable project link (`https://<vercel-url>/?cloud=<uuid>`) with `Copy Link` button.
       - **Collaborators List**: Each member shows `@username`, role badge/dropdown (`Editor` / `Viewer` — Owner can change inline with `aria-label="Change role for @username"`), and `Remove` icon button (Owner only).
       - **Manual Sync / Status Footer**: Shows `Cloud Synced (rev #N)` + `Sync Now` button (in local mode) or `Disconnect Cloud` option.
3. **Dashboard Integration:**
   - Cloud projects appear in the Projects Dashboard with a clean role pill (`Owner` / `Shared · Editor` / `Shared · Viewer`) and search/filter support alongside local workspace projects.

---

## 9. Pointer-Anchored Smooth PDF Zoom (`build_ui.py`)

Root causes in current code (`pagesViewport` wheel listener + `renderAllPages()`):
1. `stepZoom(±5)` ignores pointer `(clientX, clientY)` and never adjusts `scrollLeft`/`scrollTop`.
2. Every wheel tick invokes `renderAllPages()`, immediately destroying/re-rendering PDF.js canvases and text layers.
3. `estHeight` uses page 1's aspect ratio for all pages.

**Fix Design:**
1. Cache `pageAspectRatios[pageNum] = vp.height / vp.width` in `renderSinglePage()` and `renderPdfFromBase64()`.
2. New `applyZoom(newPercent, opts)`:
   - Finds target `.page-wrapper` under `(anchorClientX, anchorClientY)` (or nearest visible `.page-wrapper` / viewport center for toolbar button clicks).
   - Computes normalized `(u, v)` coordinates inside `anchorWrapper.getBoundingClientRect()` BEFORE resizing (`u = (anchorX - r0.left) / r0.width`, `v = (anchorY - r0.top) / r0.height`).
   - Updates `currentZoom` (clamped `[20, 300]`, smooth decimal precision internally or 1%-rounded display in `zoomInput`), updates every `.page-wrapper`'s `width` and `height` synchronously (`canvas` scales smoothly at 100% width/height with zero flicker).
   - Reads `r1 = anchorWrapper.getBoundingClientRect()` synchronously and adjusts:
     ```js
     viewport.scrollLeft += (r1.left + u * r1.width) - anchorX;
     viewport.scrollTop  += (r1.top  + v * r1.height) - anchorY;
     ```
   - Debounces `renderAllPages()` by `120ms` when `opts.deferRender === true` (during `Ctrl/Cmd + Wheel` / pinch), or runs immediately on button clicks (`+`, `-`, `100%`, `Fit`).
3. Wheel handler normalizes trackpad pinch (`|deltaY| < 40` -> proportional smooth delta `clamp(-deltaY * 0.35, -15, 15)`) vs coarse mouse wheel (`±6%`), passing `anchorClientX: e.clientX, anchorClientY: e.clientY, deferRender: true`.

---

## 10. File Decomposition

| File | Responsibility |
| :--- | :--- |
| `supabase/migrations/20261229_collab_schema.sql` | Postgres schema (`collab_profiles`, `collab_projects`, `collab_members`, `collab_files`, `collab_compile_cache`), RLS + `realtime.messages` private-channel policies, Storage buckets (`latex-assets`, `latex-compile-cache`) |
| `supabase/functions/collab-api/index.ts` | Username/password Auth via Supabase Auth (`@users.latexstudio.local`), RBAC, project/file/member API, compile cache + Koyeb proxy |
| `compile-worker/Dockerfile` & `compile_server.py` | Koyeb Free Tectonic XeTeX + Bengali font Docker service + SHA-256 LRU PDF cache |
| `skills/latex-studio/scripts/cloud_sync.py` | Local↔Cloud reconciliation engine (including `.trash/` safe deletion sync & 409 conflicts) + HTTP client |
| `skills/latex-studio/scripts/server.py` | Local FastAPI endpoints for cloud auth/link/sync/clone bridge |
| `skills/latex-studio/scripts/mcp_server.py` & `compile.py` | Pre-write cloud sync guard (auto-pull non-conflicting cloud edits, warn on conflict/offline) |
| `skills/latex-studio/scripts/build_ui.py` | Pointer-anchored PDF zoom + Auth/Share UI + pure-cloud mode + Yjs/Supabase Realtime private-channel collab + `--web` build flag |
| `public/index.html` & `vercel.json` | Pre-built Vercel web studio (`vfbjagcjbtplpnvwzzav` config) + `/api/cloud/*` & SPA rewrites |
| `tests/test_zoom_and_sync.py` | Automated unit & integration tests (RBAC, path safety, sync conflict/delete/merge, Koyeb cache/compile, zoom math) |
| `README.md`, `skills/latex-studio/SKILL.md`, `rules/AGENTS.md` | Updated collaboration + Koyeb deploy guide & docs |
