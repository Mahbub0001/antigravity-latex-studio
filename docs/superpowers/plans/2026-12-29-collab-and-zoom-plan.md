# LaTeX Studio Collaboration, Offline-Owner Sync & Smooth PDF Zoom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Overleaf-style username/password collaboration (Owner/Editor/Viewer RBAC, Supabase Auth + Private Realtime Yjs sync, offline-owner cloud editing + bi-directional local workspace sync, Koyeb Free Tectonic worker with SHA-256 PDF cache, and Vercel web deployment) plus pointer-anchored smooth PDF zoom in `build_ui.py`.

**Architecture:** One shared frontend (`build_ui.py`) compiles both local `latex_studio.html` (solo offline + hybrid cloud sync via `server.py`/`cloud_sync.py`) and Vercel `public/index.html` (`--web`). Supabase project `vfbjagcjbtplpnvwzzav` provides Postgres, Storage (`latex-assets`, `latex-compile-cache`), Auth (synthetic `@users.latexstudio.local` hidden behind pure `username + password`), Private Realtime (`realtime.messages` RLS), and the `collab-api` Edge Function proxying `compile-worker` on Koyeb Free.

**Tech Stack:** Python 3.14 / FastAPI (`server.py`, `compile_server.py`), Deno / TypeScript (Supabase Edge Function `collab-api`), PostgreSQL + Supabase Storage & Realtime (`Yjs` CRDT over private broadcast), Vanilla JS + PDF.js (`build_ui.py`), Vercel static + rewrites (`vercel.json`), Docker (`compile-worker/Dockerfile`), `pytest` & Node `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-29-collab-and-zoom-design.md`

## Global Constraints

- Username validation: normalized lowercase `^[a-z0-9_.-]{3,32}$`; minimum password length `8` characters; zero third-party OAuth or visible email required.
- Supabase project: `latex-studio-collab` (`vfbjagcjbtplpnvwzzav`, `https://vfbjagcjbtplpnvwzzav.supabase.co`, region `ap-southeast-1`).
- Zero secrets in browser bundle (`public/index.html`, `latex_studio.html`) or `vercel.json`; browser holds only Supabase URL + publishable/anon key + user JWT.
- Server-enforced RBAC (`owner` > `editor` > `viewer`) on every Edge Function endpoint AND `realtime.messages` RLS (`SELECT` for `owner|editor|viewer`, `INSERT` ONLY for `owner|editor`).
- Uncloned shared cloud projects open in pure-cloud browser mode (`2.A`), with an explicit `"Save Local Copy"` button; local deletions propagate safely into `<project>/.trash/`.
- Koyeb Free 512 MB RAM safety: single-concurrency Tectonic semaphore (`Semaphore(1)`) + SHA-256 content-addressed PDF cache + pre-warmed Tectonic packages in Docker image.
- Maintain WCAG AA+ contrast across Dark/Light themes, focus-trapped accessible dialogs, `Esc` dismiss, and exact pointer-anchored zoom without breaking existing offline/sidecar workflows.

## Review Focus

1. **Viewer privilege escalation via WebSocket or API:** A `viewer` (or non-member) sending `POST /files/snapshot`, `POST /compile`, `POST /members`, or broadcasting `yjs-update` on `realtime.messages` must be rejected `403` at Edge Function and blocked by `realtime.messages` `INSERT` RLS (tested in Task 1 & Task 2).
2. **Concurrent local + cloud modify or delete-vs-modify collision:** Editing or deleting a file in cloud while owner edited/modified it locally must trigger `409` conflict reporting without silent overwrite, and one-sided deletions must move local files to `.trash/` instead of deleting permanently or resurrecting (tested in Task 4).
3. **Antigravity MCP (`compile_latex_project`) & CLI (`compile.py`) when offline or JWT expired vs conflicting cloud edits:** Offline/expired session must allow local compile to succeed with a non-fatal warning, while online cloud conflicts must block silent overwrite before writing to disk (tested in Task 4).
4. **Cross-platform path traversal & dangerous file uploads (`../`, `.exe`, `.html`, `0-byte`/oversized):** Both `collab-api` (`Edge Function`) and `compile-worker` (`compile_server.py`) must reject unsafe paths, disallowed extensions, and oversized payloads (tested in Task 2 & Task 3).
5. **PDF zoom edge cases (boundary clamps `20%`/`300%`, pointer over page margin vs centered page smaller than viewport, non-uniform portrait/landscape aspect ratios, rapid pinch events):** `computeAnchoredZoomScroll` must clamp safely, preserve cursor coordinates when scrollable, avoid `NaN`/`Infinity` on zero-rect elements, and coalesce renders smoothly (tested in Task 5).

---

### Task 1: Repo Test Harness, Supabase Schema & Private Realtime RLS Migration

**Files:**
- Modify: `.gitignore`
- Create: `supabase/migrations/20261229_collab_schema.sql`
- Create: `tests/test_schema_and_setup.py`

**Interfaces:**
- Produces: Postgres tables `collab_profiles`, `collab_projects`, `collab_members`, `collab_files`, `collab_compile_cache`; Storage buckets `latex-assets`, `latex-compile-cache`; helper function `is_project_member(uuid, uuid, text[])`; `realtime.messages` RLS policies `collab_realtime_select` and `collab_realtime_insert`.

- [ ] **Step 1: Add scratch/test ignores to `.gitignore` and write failing migration verification test**

In `tests/test_schema_and_setup.py`, assert `supabase/migrations/20261229_collab_schema.sql` exists and declares RLS + all 5 tables + `realtime.messages` policies + both storage buckets.

- [ ] **Step 2: Run pytest to verify test fails**

Run: `python -m pytest tests/test_schema_and_setup.py -v`
Expected: FAIL (`AssertionError` / missing migration file).

- [ ] **Step 3: Write `supabase/migrations/20261229_collab_schema.sql` and apply to Supabase (`vfbjagcjbtplpnvwzzav`)**

Define tables, indexes, `is_project_member(p_project_id uuid, p_user_id uuid, p_roles text[])`, `ENABLE ROW LEVEL SECURITY` on all 5 tables + `realtime.messages` policies extracting project UUID from `collab:proj:<uuid>`, and private Storage buckets `latex-assets` & `latex-compile-cache`. Apply with `supabase:apply_migration`, then verify schema + `get_advisors(security)` cleanly.

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m pytest tests/test_schema_and_setup.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add .gitignore supabase/migrations/20261229_collab_schema.sql tests/test_schema_and_setup.py
git commit -m "feat(db): add Supabase collaboration schema, storage buckets, and private realtime RLS"
```

---

### Task 2: `collab-api` Edge Function (Username Auth, RBAC, Files, Members, Compile Cache)

**Files:**
- Create: `supabase/functions/collab-api/validators.mjs` (pure testable JS/TS-compatible validation, path guard, role & hash helpers shared/verified by Node tests and Edge Function)
- Create: `supabase/functions/collab-api/index.ts`
- Create: `tests/test_collab_api_logic.mjs`

**Interfaces:**
- Consumes: Task 1 tables & buckets (`collab_profiles`, `collab_projects`, `collab_members`, `collab_files`, `collab_compile_cache`, `latex-assets`, `latex-compile-cache`).
- Produces: Deployed Supabase Edge Function `https://vfbjagcjbtplpnvwzzav.supabase.co/functions/v1/collab-api` with routes `/health`, `/auth/{signup,login,refresh,me}`, `/projects`, `/projects/:id/{manifest,files/snapshot,files/upload,entries/create,entries/rename,entries/move,entries/delete,assets,members,compile,cache-pdf,synctex}` and pure helpers `normalizeUsername`, `isValidUsername`, `isSafeRelativePath`, `hasRole`, `computeSourceManifestHash`.

- [ ] **Step 1: Write failing unit tests in `tests/test_collab_api_logic.mjs`**

Test `normalizeUsername`/`isValidUsername` (valid `jinar_01`, invalid spaces/`@`/`ab`/33-char), `isSafeRelativePath` (allows `sections/intro.tex`, `figures/fig1.png`; rejects `../secret`, `.git/config`, `foo.exe`, `latex_studio.html`), `hasRole` (`owner > editor > viewer`), and `computeSourceManifestHash` (order-independent deterministic SHA-256).

- [ ] **Step 2: Run Node test to verify it fails**

Run: `node --test tests/test_collab_api_logic.mjs`
Expected: FAIL (`Cannot find module .../validators.mjs`).

- [ ] **Step 3: Implement `validators.mjs` and `supabase/functions/collab-api/index.ts`**

Write clean CORS headers, username→synthetic email mapping (`${username}@users.latexstudio.local` via `supabaseAdmin.auth.admin.createUser` with `email_confirm: true`), strict RBAC checks on every route, safe Storage asset upload/download, `collab_compile_cache` lookup & `KOYEB_COMPILE_URL` proxy (with friendly `503` message if worker URL not configured yet), and deploy to `vfbjagcjbtplpnvwzzav` via `supabase:deploy_edge_function` (`verify_jwt: false` so `/health`, `/auth/signup`, `/auth/login`, `/auth/refresh` work while protected routes enforce `supabaseAdmin.auth.getUser(token)`).

- [ ] **Step 4: Run unit tests AND live integration checks against deployed Edge Function**

Run: `node --test tests/test_collab_api_logic.mjs` -> PASS.
Verify live against `https://vfbjagcjbtplpnvwzzav.supabase.co/functions/v1/collab-api`: signup `qa_owner_...` + `qa_viewer_...`, create project, add viewer, confirm viewer `POST /files/snapshot` returns `403`, promote to `editor` and confirm `200`, confirm path traversal returns `400`, then clean up test users/projects via `execute_sql`.

- [ ] **Step 5: Commit**

```bash
git add supabase/functions/collab-api/index.ts supabase/functions/collab-api/validators.mjs tests/test_collab_api_logic.mjs
git commit -m "feat(api): add and deploy collab-api Edge Function with username auth and server RBAC"
```

---

### Task 3: Koyeb Free Compile Worker (`compile-worker/`) + SHA-256 PDF Cache

**Files:**
- Create: `compile-worker/requirements.txt`
- Create: `compile-worker/compile_server.py`
- Create: `compile-worker/Dockerfile`
- Create: `compile-worker/README.md`
- Create: `tests/test_compile_worker.py`

**Interfaces:**
- Consumes: Request JSON `{ source_hash, main_file, files: [{ path, kind, content_text?, data_base64? }] }` with optional header `X-Worker-Secret`.
- Produces: HTTP endpoints `GET /health` and `POST /compile` returning `{ success, cached, page_count, compile_time, pdf_base64, synctex_gz_b64, error }`, plus `LruPdfCache`, `safe_rel_path`, `apply_bengali_hook_if_needed`, and `compile_semaphore` (`Semaphore(1)`).

- [ ] **Step 1: Write failing tests in `tests/test_compile_worker.py`**

Using FastAPI `TestClient`, test:
- `X-Worker-Secret` rejection (`401`) when `WORKER_SECRET` env is set.
- Unsafe relative paths (`../x.tex`, `.git/x`, `evil.exe`) rejected (`400`).
- Deterministic cache hit (`POST /compile` second call with same `source_hash` returns `cached=True` without invoking Tectonic subprocess).
- Real compile test using host `tectonic` binary (via `runtime_utils.find_tectonic_bin()` fallback for local verification) compiling a minimal `.tex` + Bengali Unicode snippet (`বাংলা`) cleanly into PDF + SyncTeX.

- [ ] **Step 2: Run pytest to verify it fails**

Run: `python -m pytest tests/test_compile_worker.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'compile_server'`).

- [ ] **Step 3: Implement `compile_server.py`, `requirements.txt`, `Dockerfile`, and `compile-worker/README.md`**

Keep `compile_server.py` self-contained (zero external plugin dependency so Docker build context is strictly `compile-worker/`), include pure-XeTeX Bengali font detection (`fc-list :lang=bn`), `/tmp/pdf_cache` 150 MB LRU eviction, `threading.Semaphore(1)`, and `Dockerfile` that pre-warms Tectonic's `IEEEtran` + `article` cache during `docker build`.

- [ ] **Step 4: Run pytest to verify all compile worker tests pass**

Run: `python -m pytest tests/test_compile_worker.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add compile-worker/ tests/test_compile_worker.py
git commit -m "feat(worker): add Koyeb Free Tectonic compile worker with SHA-256 LRU PDF cache"
```

---

### Task 4: Local↔Cloud Reconciliation (`cloud_sync.py`) + `server.py`, `mcp_server.py` & `compile.py` Integration

**Files:**
- Create: `skills/latex-studio/scripts/cloud_sync.py`
- Modify: `skills/latex-studio/scripts/server.py`
- Modify: `skills/latex-studio/scripts/mcp_server.py`
- Modify: `skills/latex-studio/scripts/compile.py`
- Create: `tests/test_cloud_sync.py`

**Interfaces:**
- Consumes: `runtime_utils.py`, `collab-api` endpoints via `urllib.request`, `metadata.json["cloud"]`, `runtime_state.json["cloud_auth"]`.
- Produces: `cloud_sync.py` (`reconcile_local_with_cloud(p_dir, cloud_client, resolution=None)`, `CloudClient`, `save_cloud_auth`, `load_cloud_auth`, `clear_cloud_auth`, `link_project_to_cloud`, `clone_cloud_project`, `sync_before_compile`); `server.py` routes `/api/cloud/session` (GET/POST/DELETE), `/api/cloud/projects/{id}/link`, `/api/cloud/projects/{id}/sync`, `/api/cloud/clone`; pre-write cloud check in `mcp_server.compile_latex_project` and `compile.py`.

- [ ] **Step 1: Write failing tests in `tests/test_cloud_sync.py`**

Using `tmp_path` + an in-memory mock `CloudClient` transport, test all 6 scenarios:
1. Cloud modified while local unchanged -> local file updated cleanly and `synced_hashes` updated.
2. Local modified while cloud unchanged -> pushed via snapshot/upload and `synced_hashes` updated.
3. Both modified same file -> returns `conflicts` (`status="conflict"`) without overwriting local or cloud.
4. One-sided cloud deletion (file in `synced_hashes`, missing in cloud, unchanged locally) -> local file moved to `.trash/` safely (never lost!).
5. Delete-vs-modify collision (deleted in cloud, modified locally) -> returns `conflicts` (`kind="delete_vs_modify"`), preserves local file.
6. Offline / expired JWT during `sync_before_compile` -> returns `{"ok": True, "skipped": True, "reason": ...}` so local `compile_latex_project` and `compile.py` still succeed locally.

- [ ] **Step 2: Run pytest to verify it fails**

Run: `python -m pytest tests/test_cloud_sync.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'cloud_sync'`).

- [ ] **Step 3: Implement `cloud_sync.py` and integrate into `server.py`, `mcp_server.py`, and `compile.py`**

Wire `/api/cloud/*` routes into `server.py`, hook non-blocking cloud sync into `get_project_status` (throttled ~6s so local polling stays fast) & `compile_project`, add pre-write cloud sync guard to `mcp_server.compile_latex_project` (refusing silent overwrite only when online conflict exists and `force=False` — wait: check `mcp_server.py` default `force: bool = True`: run `sync_before_compile` BEFORE writing `req.code` so if cloud had newer edits and `main.tex` differs from expected synced state, return a clear conflict message unless resolved, while keeping offline/unlinked local compiles working cleanly!), and wire `compile.py` pre-compile sync.

- [ ] **Step 4: Run pytest on `tests/test_cloud_sync.py` + server integration tests**

Run: `python -m pytest tests/test_cloud_sync.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/latex-studio/scripts/cloud_sync.py skills/latex-studio/scripts/server.py skills/latex-studio/scripts/mcp_server.py skills/latex-studio/scripts/compile.py tests/test_cloud_sync.py
git commit -m "feat(sync): add bidirectional local-cloud sync engine, safe trash deletes, and MCP/CLI guards"
```

---

### Task 5: Pointer-Anchored Smooth PDF Zoom + Unified Auth/Share/Yjs Collab UI (`build_ui.py`) + Vercel Deploy Assets

**Files:**
- Modify: `skills/latex-studio/scripts/build_ui.py`
- Create: `vercel.json`
- Create: `public/index.html` (generated via `python skills/latex-studio/scripts/build_ui.py --web --output public/index.html`)
- Create: `tests/test_zoom_and_ui.mjs` & `tests/test_build_ui.py`

**Interfaces:**
- Consumes: `collab-api` (`https://vfbjagcjbtplpnvwzzav.supabase.co/functions/v1/collab-api` or `/api/cloud` on Vercel), Supabase Realtime (`private: true` channel `collab:proj:<uuid>`), local `server.py` `/api/cloud/*`.
- Produces: Pure testable `computeAnchoredZoomScroll` + `normalizeWheelZoomDelta` helpers extracted/inlined in `build_ui.py`; accessible Auth Modal, Share & Collaborators Modal, Presence Strip, Read-Only Viewer Lockdown, Yjs 120ms-debounced Realtime sync, Pure-Cloud mode + `"Save Local Copy"`, `--web` build CLI option, `vercel.json`, and `public/index.html`.

- [ ] **Step 1: Write failing tests in `tests/test_zoom_and_ui.mjs` and `tests/test_build_ui.py`**

Test zoom math:
- `computeAnchoredZoomScroll({ rectBefore, rectAfter, anchorX, anchorY, scrollLeft, scrollTop })` keeps the cursor point `(u, v)` pixel-exact (`delta <= 1px`) when zooming in/out, handles zero-sized rects without `NaN`, and clamps zoom cleanly `[20, 300]`.
- `normalizeWheelZoomDelta(deltaY)` gives smooth proportional deltas for touchpad pinch (`|deltaY| < 40`) and crisp `±6` steps for mouse wheels.
Test `build_ui.py --web`:
- Generates standalone `public/index.html` with `CLOUD_CONFIG` (`vfbjagcjbtplpnvwzzav`), zero `SUPABASE_SERVICE_ROLE_KEY` leaks, both `authModal` & `shareModal` (`role="dialog"`, `aria-modal="true"`), and valid HTML/JS syntax (`node --check` on extracted `<script>` blocks).

- [ ] **Step 2: Run Node & pytest tests to verify they fail**

Run: `node --test tests/test_zoom_and_ui.mjs` and `python -m pytest tests/test_build_ui.py -v`
Expected: FAIL

- [ ] **Step 3: Implement pointer-anchored PDF zoom + Auth/Share/Realtime UI in `build_ui.py`, build `public/index.html`, and create `vercel.json`**

Ensure:
- `pagesViewport` wheel handler anchors exact `(e.clientX, e.clientY)` on `.page-wrapper` with synchronous dimension updates + `120ms` debounced crisp PDF.js re-render.
- Toolbar `+`/`-`/`Fit`/`100%` anchor at viewport center cleanly.
- `pageAspectRatios` caches per-page heights.
- Minimal header Account pill, Share button, Presence strip, Viewer lock badge.
- Pure-cloud mode switches cleanly for Vercel (`--web`) AND uncloned shared projects in Local Studio Dashboard (`Save Local Copy` optional).
- Build `public/index.html` + configure `vercel.json` (`/api/cloud/:path*` rewrite + SPA fallback).

- [ ] **Step 4: Run Node JS checks, `node --check` syntax validation on generated script blocks, and `pytest`**

Run: `node --test tests/test_zoom_and_ui.mjs && python -m pytest tests/test_build_ui.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add skills/latex-studio/scripts/build_ui.py vercel.json public/index.html tests/test_zoom_and_ui.mjs tests/test_build_ui.py
git commit -m "feat(ui,zoom): add pointer-anchored smooth PDF zoom, auth/share UI, Yjs realtime, and Vercel web build"
```

---

### Task 6: Docs Update, Full Verification, Fresh Whole-Branch Review & Push

**Files:**
- Modify: `README.md`, `skills/latex-studio/SKILL.md`, `rules/AGENTS.md`

- [ ] **Step 1: Update `README.md`, `SKILL.md`, and `rules/AGENTS.md`**

Document username/password collaboration, Owner/Editor/Viewer RBAC, Offline-owner bi-directional sync, pointer-anchored PDF zoom, Vercel + Supabase integration, and the exact copy-paste 3-step Koyeb Free deploy instructions (`compile-worker/` + `KOYEB_COMPILE_URL` + `WORKER_SECRET` + optional UptimeRobot monitor).

- [ ] **Step 2: Run full end-to-end verification suite**

Run:
1. `python -m pytest tests/ -v`
2. `node --test tests/*.mjs`
3. Re-generate `latex_studio.html` & `public/index.html` via `build_ui.py` and verify `compile.py` on an existing project.
4. Check `git status` and ensure zero secrets/tokens exist in tracked files.

- [ ] **Step 3: Commit docs & dispatch whole-branch code review**

Commit docs, run a fresh reviewer pass against the spec & Review Focus, fix any Critical/Important findings with RED→GREEN TDD, re-verify entire test suite passes, and push `main` to `origin`.
