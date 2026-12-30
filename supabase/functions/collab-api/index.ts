import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "@supabase/supabase-js";
import {
  UUID_RE,
  SHA256_RE,
  normalizeUsername,
  isValidUsername,
  usernameToInternalEmail,
  isSafeRelativePath,
  isTextEditablePath,
  hasRole,
  canMutateMember,
  sha256Hex,
  computeSourceManifestHash,
} from "./validators.mjs";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL") ?? "";
const SUPABASE_ANON_KEY = Deno.env.get("SUPABASE_ANON_KEY") ?? "";
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";

const MAX_TEXT_BYTES = 1_000_000;
const MAX_BINARY_BYTES = 15 * 1024 * 1024;
const MAX_TOTAL_COMPILE_BYTES = 35 * 1024 * 1024;
const MAX_PDF_CACHE_BYTES = 35 * 1024 * 1024;
const MAX_SYNCTEX_DECOMPRESSED_BYTES = 10 * 1024 * 1024;
const MAX_YJS_STATE_B64_CHARS = 2_500_000;
const WORKER_FETCH_TIMEOUT_MS = 55_000;
const UTF8_ENCODER = new TextEncoder();

const ALLOWED_ORIGINS = [
  "https://antigravity-latex-studio-henna.vercel.app",
  "http://localhost:17357",
  "http://127.0.0.1:17357",
];

// Fallback headers when no request origin is available (e.g. dummy Request)
const DEFAULT_CORS_HEADERS: Record<string, string> = {
  "Access-Control-Allow-Origin": "null",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
  "Access-Control-Allow-Credentials": "true",
  "Vary": "Origin",
};

function corsHeadersForRequest(req: Request): Record<string, string> {
  const origin = req.headers.get("origin") || "";
  const allowed = ALLOWED_ORIGINS.some((o) => origin === o) || origin.startsWith("http://localhost:") || origin.startsWith("http://127.0.0.1:");
  if (!allowed) {
    // Return 403 for unauthorized origins instead of echoing the first allowed origin
    return { ...DEFAULT_CORS_HEADERS };
  }
  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
    "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
    "Access-Control-Allow-Credentials": "true",
    "Vary": "Origin",
  };
}

function json(data: unknown, status = 200, req?: Request): Response {
  const headers = corsHeadersForRequest(req || new Request("dummy"));
  return new Response(JSON.stringify(data), {
    status,
    headers: { ...headers, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

function getAdminClient() {
  return createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

function getAnonClient() {
  return createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

function decodeBase64Safe(b64: string, maxBytes: number): Uint8Array | null {
  try {
    const clean = b64.includes(",") && b64.startsWith("data:") ? b64.split(",", 2)[1] : b64;
    if ((clean.length * 3) / 4 > maxBytes + 8) return null;
    const bin = atob(clean);
    if (bin.length > maxBytes) return null;
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  } catch {
    return null;
  }
}

function decodeBase64(b64: string): Uint8Array {
  const bytes = decodeBase64Safe(b64, MAX_PDF_CACHE_BYTES);
  if (!bytes) throw new Error("Invalid or oversized base64 payload");
  return bytes;
}

function encodeBase64(bytes: Uint8Array): string {
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

function guessMime(path: string): string {
  const ext = path.slice(path.lastIndexOf(".")).toLowerCase();
  const map: Record<string, string> = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".tex": "text/plain; charset=utf-8",
    ".bib": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".csv": "text/csv; charset=utf-8",
  };
  return map[ext] || "application/octet-stream";
}

async function readJson(req: Request): Promise<Record<string, unknown>> {
  try {
    const val = await req.json();
    return val && typeof val === "object" ? (val as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

async function requireUser(req: Request, admin: ReturnType<typeof getAdminClient>) {
  const auth = req.headers.get("authorization") || "";
  if (!auth.toLowerCase().startsWith("bearer ")) return null;
  const token = auth.slice(7).trim();
  if (!token) return null;
  const { data, error } = await admin.auth.getUser(token);
  if (error || !data?.user) return null;
  const { data: profile } = await admin
    .from("collab_profiles")
    .select("id, username")
    .eq("id", data.user.id)
    .maybeSingle();
  if (!profile) return null;
  return { id: profile.id as string, username: profile.username as string };
}

async function requireMember(
  admin: ReturnType<typeof getAdminClient>,
  projectId: string,
  userId: string,
  allowedRoles: string[],
) {
  if (!UUID_RE.test(projectId)) {
    return { error: json({ error: "Invalid project ID" }, 400) };
  }
  const { data: member } = await admin
    .from("collab_members")
    .select("role")
    .eq("project_id", projectId)
    .eq("user_id", userId)
    .maybeSingle();
  if (!member) {
    return { error: json({ error: "Project not found or access denied" }, 403) };
  }
  if (!hasRole(member.role, allowedRoles)) {
    return { error: json({ error: `Permission denied for role '${member.role}'` }, 403) };
  }
  return { role: member.role as string };
}

async function bumpProjectRevision(admin: ReturnType<typeof getAdminClient>, projectId: string) {
  const { data, error } = await admin.rpc("bump_project_revision", { p_project_id: projectId });
  if (!error && typeof data === "number") return data;
  // Safe fallback if RPC hasn't propagated yet
  const { data: proj } = await admin
    .from("collab_projects")
    .select("cloud_revision")
    .eq("id", projectId)
    .single();
  const nextRev = ((proj?.cloud_revision as number) || 0) + 1;
  await admin
    .from("collab_projects")
    .update({ cloud_revision: nextRev, updated_at: new Date().toISOString() })
    .eq("id", projectId);
  return nextRev;
}

async function fetchMembers(admin: ReturnType<typeof getAdminClient>, projectId: string) {
  const { data } = await admin
    .from("collab_members")
    .select("user_id, role, created_at, collab_profiles!collab_members_user_id_fkey(username)")
    .eq("project_id", projectId)
    .order("created_at", { ascending: true });
  return (data || []).map((row: Record<string, unknown>) => {
    const prof = row.collab_profiles as { username?: string } | null;
    return {
      user_id: row.user_id,
      username: prof?.username || "user",
      role: row.role,
    };
  });
}

async function resolveSynctexFromB64(synctexGzB64: string, page: number, xBp: number, yBp: number) {
  if (!synctexGzB64 || page < 1) return null;
  try {
    const gzBytes = decodeBase64Safe(synctexGzB64, 5 * 1024 * 1024);
    if (!gzBytes) return null;
    const ds = new DecompressionStream("gzip");
    const reader = new Blob([gzBytes]).stream().pipeThrough(ds).getReader();
    const chunks: Uint8Array[] = [];
    let total = 0;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (!value) continue;
      total += value.byteLength;
      if (total > MAX_SYNCTEX_DECOMPRESSED_BYTES) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
    const merged = new Uint8Array(total);
    let offset = 0;
    for (const ch of chunks) { merged.set(ch, offset); offset += ch.byteLength; }
    const raw = new TextDecoder().decode(merged);
    const inputs: Record<string, string> = {};
    let mag = 1000;
    let unit = 1;
    let xOff = 0;
    let yOff = 0;
    let inPage = false;
    const openMarker = `{${page}`;
    const closeMarker = `}${page}`;
    const bpFactor = (72.0 / 72.27) / 65536.0;
    const recRe = /^([\[\(hvkxg$])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+)(?:,(-?\d+))?)?/;
    let best: { prio: number; score: number; file: string; line: number; kind: string } | null = null;

    for (const line of raw.split(/\r?\n/)) {
      if (!inPage) {
        if (line.startsWith("Input:")) {
          const idx1 = line.indexOf(":");
          const idx2 = line.indexOf(":", idx1 + 1);
          if (idx2 > idx1) {
            const tag = line.slice(idx1 + 1, idx2).trim();
            let fpath = line.slice(idx2 + 1).trim().replace(/\\/g, "/");
            const marker = fpath.lastIndexOf("/./");
            if (marker >= 0) fpath = fpath.slice(marker + 3);
            else if (fpath.startsWith("./")) fpath = fpath.slice(2);
            else {
              const tmpMatch = fpath.match(/\/ls_compile_[^/]+\/(.+)$/);
              if (tmpMatch) fpath = tmpMatch[1];
            }
            if (fpath && isTextEditablePath(fpath)) inputs[tag] = fpath;
          }
        } else if (line.startsWith("Magnification:")) {
          mag = parseFloat(line.split(":")[1] || "1000") || 1000;
        } else if (line.startsWith("Unit:")) {
          unit = parseFloat(line.split(":")[1] || "1") || 1;
        } else if (line.startsWith("X Offset:")) {
          xOff = parseFloat(line.split(":")[1] || "0") || 0;
        } else if (line.startsWith("Y Offset:")) {
          yOff = parseFloat(line.split(":")[1] || "0") || 0;
        } else if (line === openMarker) {
          inPage = true;
        }
        continue;
      }
      if (line === closeMarker) break;
      const m = recRe.exec(line);
      if (!m) continue;
      const [, kind, tag, lnoS, xs, ys, ws, hs, dsStr] = m;
      const file = inputs[tag];
      const lno = parseInt(lnoS, 10);
      if (!file || !lno || lno <= 0) continue;
      const scale = unit * (mag / 1000) * bpFactor;
      const rx = (parseInt(xs, 10) + xOff) * scale;
      const ry = (parseInt(ys, 10) + yOff) * scale;
      const rw = ws ? parseInt(ws, 10) * scale : 0;
      const rh = hs ? parseInt(hs, 10) * scale : 0;
      const rd = dsStr ? parseInt(dsStr, 10) * scale : 0;
      let cand: typeof best = null;
      if ((kind === "(" || kind === "h") && rw > 0 && rh + rd >= 0) {
        const top = ry - Math.max(rh, 1) - 2.5;
        const bot = ry + Math.max(rd, 2) + 2.5;
        const left = rx - 2.5;
        const right = rx + rw + 2.5;
        if (left <= xBp && xBp <= right && top <= yBp && yBp <= bot) {
          cand = { prio: 0, score: Math.max(rw, 1) * Math.max(rh + rd, 1), file, line: lno, kind: "box" };
        } else {
          const dx = Math.max(left - xBp, 0, xBp - right);
          const dy = Math.max(top - yBp, 0, yBp - bot);
          const dist = Math.hypot(dx, dy);
          if (dist <= 36) cand = { prio: 1, score: dist, file, line: lno, kind: "near" };
        }
      } else if ("xkg$v".includes(kind)) {
        const dist = Math.hypot(rx - xBp, (ry - yBp) * 2);
        if (dist <= 48) cand = { prio: 1, score: dist, file, line: lno, kind: "near" };
      } else if (kind === "[" && rw > 0 && rh + rd > 0) {
        if (rx <= xBp && xBp <= rx + rw && ry - rh <= yBp && yBp <= ry + rd) {
          cand = { prio: 2, score: rw * (rh + rd), file, line: lno, kind: "vbox" };
        }
      }
      if (cand && (!best || cand.prio < best.prio || (cand.prio === best.prio && cand.score < best.score))) {
        best = cand;
      }
    }
    return best ? { found: true, file: best.file, line: best.line, match_kind: best.kind } : null;
  } catch {
    return null;
  }
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: corsHeadersForRequest(req) });
  }

  const url = new URL(req.url);
  const path = url.pathname.replace(/^\/(?:functions\/v1\/)?collab-api(?=\/|$)/, "") || "/";
  const admin = getAdminClient();

  try {
    // Health
    if (req.method === "GET" && path === "/health") {
      return json({
        status: "ok",
        compile_worker_configured: Boolean((Deno.env.get("KOYEB_COMPILE_URL") || "").trim()),
      });
    }

    // Auth endpoints (public)
    if (req.method === "POST" && path === "/auth/signup") {
      const body = await readJson(req);
      const username = normalizeUsername(body.username);
      const password = String(body.password ?? "");
      if (!isValidUsername(username)) {
        return json({ error: "Username must be 3-32 chars (a-z, 0-9, _, ., -)" }, 400);
      }
      if (password.length < 8 || password.length > 128) {
        return json({ error: "Password must be 8-128 characters" }, 400);
      }
      const { data: existing } = await admin
        .from("collab_profiles")
        .select("id")
        .eq("username", username)
        .maybeSingle();
      if (existing) {
        return json({ error: "Username is already taken" }, 409);
      }
      const email = usernameToInternalEmail(username);
      const { data: created, error: createErr } = await admin.auth.admin.createUser({
        email,
        password,
        email_confirm: true,
        user_metadata: { username },
      });
      if (createErr || !created.user) {
        return json({ error: createErr?.message || "Could not create account" }, 400);
      }
      const { error: profErr } = await admin
        .from("collab_profiles")
        .insert({ id: created.user.id, username });
      if (profErr) {
        await admin.auth.admin.deleteUser(created.user.id);
        return json({ error: "Username already exists" }, 409);
      }
      const anon = getAnonClient();
      const { data: signInData, error: signErr } = await anon.auth.signInWithPassword({ email, password });
      if (signErr || !signInData.session) {
        return json({ error: signErr?.message || "Sign-in after signup failed" }, 500);
      }
      return json({
        access_token: signInData.session.access_token,
        refresh_token: signInData.session.refresh_token,
        expires_at: signInData.session.expires_at,
        user: { id: created.user.id, username },
      }, 201);
    }

    if (req.method === "POST" && path === "/auth/login") {
      const body = await readJson(req);
      const username = normalizeUsername(body.username);
      const password = String(body.password ?? "");
      if (!isValidUsername(username) || !password) {
        return json({ error: "Invalid username or password" }, 400);
      }
      const { data: prof } = await admin
        .from("collab_profiles")
        .select("id, username")
        .eq("username", username)
        .maybeSingle();
      if (!prof) {
        return json({ error: "Invalid username or password" }, 401);
      }
      const anon = getAnonClient();
      const { data: signInData, error: signErr } = await anon.auth.signInWithPassword({
        email: usernameToInternalEmail(username),
        password,
      });
      if (signErr || !signInData.session) {
        return json({ error: "Invalid username or password" }, 401);
      }
      return json({
        access_token: signInData.session.access_token,
        refresh_token: signInData.session.refresh_token,
        expires_at: signInData.session.expires_at,
        user: { id: prof.id, username: prof.username },
      });
    }

    if (req.method === "POST" && path === "/auth/refresh") {
      const body = await readJson(req);
      const refreshToken = String(body.refresh_token ?? "");
      if (!refreshToken) return json({ error: "Missing refresh_token" }, 400);
      const anon = getAnonClient();
      const { data, error } = await anon.auth.refreshSession({ refresh_token: refreshToken });
      if (error || !data.session || !data.user) {
        return json({ error: "Session expired; please sign in again" }, 401);
      }
      const { data: prof } = await admin
        .from("collab_profiles")
        .select("id, username")
        .eq("id", data.user.id)
        .maybeSingle();
      return json({
        access_token: data.session.access_token,
        refresh_token: data.session.refresh_token,
        expires_at: data.session.expires_at,
        user: { id: data.user.id, username: prof?.username || data.user.user_metadata?.username || "user" },
      });
    }

    // All endpoints below require authenticated user
    const user = await requireUser(req, admin);
    if (!user) return json({ error: "Authentication required" }, 401);

    if (req.method === "GET" && path === "/auth/me") {
      return json({ user });
    }

    // List user's cloud projects
    if (req.method === "GET" && path === "/projects") {
      const { data: rows } = await admin
        .from("collab_members")
        .select(
          "role, collab_projects!inner(id, slug, title, owner_id, doc_class, cloud_revision, updated_at, collab_profiles!collab_projects_owner_id_fkey(username))",
        )
        .eq("user_id", user.id);
      const projects = (rows || [])
        .map((r: Record<string, unknown>) => {
          const p = r.collab_projects as Record<string, unknown>;
          const ownerProf = p.collab_profiles as { username?: string } | null;
          return {
            id: p.id,
            slug: p.slug,
            title: p.title,
            doc_class: p.doc_class,
            cloud_revision: p.cloud_revision,
            updated_at: p.updated_at,
            role: r.role,
            owner_username: ownerProf?.username || "",
          };
        })
        .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
      return json({ projects });
    }

    // Create cloud project
    if (req.method === "POST" && path === "/projects") {
      const body = await readJson(req);
      const title = String(body.title ?? "Untitled Project").trim().slice(0, 120) || "Untitled Project";
      const slugRaw = String(body.slug ?? title)
        .toLowerCase()
        .replace(/[^a-z0-9_]+/g, "_")
        .replace(/^_+|_+$/g, "");
      const slug = slugRaw || `project_${Date.now()}`;
      const docClass = String(body.doc_class ?? "article").slice(0, 40) || "article";

      const { data: proj, error: projErr } = await admin
        .from("collab_projects")
        .insert({ title, slug, doc_class: docClass, owner_id: user.id })
        .select("*")
        .single();
      if (projErr || !proj) {
        return json({ error: projErr?.message || "Could not create cloud project" }, 500);
      }

      const { error: memErr } = await admin.from("collab_members").insert({
        project_id: proj.id,
        user_id: user.id,
        role: "owner",
        added_by: user.id,
      });
      if (memErr) {
        await admin.from("collab_projects").delete().eq("id", proj.id);
        return json({ error: memErr.message || "Could not assign project owner" }, 500);
      }

      const incomingFiles = Array.isArray(body.files) ? (body.files as Array<Record<string, unknown>>) : [];
      if (incomingFiles.length === 0) {
        const starterTex =
          "\\documentclass[11pt]{article}\n\\usepackage{amsmath,amssymb}\n\\title{" +
          title.replace(/[\\{}]/g, "") +
          "}\n\\author{" +
          user.username +
          "}\n\\begin{document}\n\\maketitle\nStart writing...\n\\end{document}\n";
        await admin.from("collab_files").insert({
          project_id: proj.id,
          path: "main.tex",
          kind: "text",
          content_text: starterTex,
          sha256: await sha256Hex(starterTex),
          size_bytes: UTF8_ENCODER.encode(starterTex).length,
          updated_by: user.id,
        });
      } else {
        for (const f of incomingFiles) {
          const rel = String(f.path ?? "");
          if (!isSafeRelativePath(rel)) continue;
          if (f.kind === "text" || (f.kind !== "binary" && isTextEditablePath(rel))) {
            const text = String(f.content_text ?? "");
            const byteLen = UTF8_ENCODER.encode(text).length;
            if (byteLen > MAX_TEXT_BYTES) continue;
            await admin.from("collab_files").upsert({
              project_id: proj.id,
              path: rel,
              kind: "text",
              content_text: text,
              sha256: await sha256Hex(text),
              size_bytes: byteLen,
              updated_by: user.id,
            }, { onConflict: "project_id,path" });
          } else if (f.data_base64) {
            const bytes = decodeBase64Safe(String(f.data_base64), MAX_BINARY_BYTES);
            if (!bytes) continue;
            const storagePath = `${proj.id}/${rel}`;
            const { error: upErr } = await admin.storage.from("latex-assets").upload(storagePath, bytes, {
              upsert: true,
              contentType: guessMime(rel),
            });
            if (upErr) continue;
            await admin.from("collab_files").upsert({
              project_id: proj.id,
              path: rel,
              kind: "binary",
              storage_path: storagePath,
              sha256: await sha256Hex(bytes),
              size_bytes: bytes.length,
              updated_by: user.id,
            }, { onConflict: "project_id,path" });
          }
        }
      }
      return json({ project: proj, role: "owner" }, 201);
    }

    // Match /projects/:id[/...]
    const projMatch = path.match(/^\/projects\/([^/]+)(\/.*)?$/);
    if (!projMatch) return json({ error: "Not found" }, 404);
    const projectId = projMatch[1];
    const subPath = projMatch[2] || "/";

    // GET /projects/:id
    if (req.method === "GET" && subPath === "/") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor", "viewer"]);
      if (m.error) return m.error;
      const { data: proj } = await admin.from("collab_projects").select("*").eq("id", projectId).single();
      const { data: files } = await admin
        .from("collab_files")
        .select("path, kind, content_text, yjs_state_b64, sha256, size_bytes, updated_at")
        .eq("project_id", projectId)
        .order("path", { ascending: true });
      const members = await fetchMembers(admin, projectId);
      const sourceHash = await computeSourceManifestHash(files || []);
      let pdfBase64 = "";
      let pageCount = 0;
      let compileTime = 0;
      const { data: cacheRow } = await admin
        .from("collab_compile_cache")
        .select("*")
        .eq("source_hash", sourceHash)
        .maybeSingle();
      if (cacheRow?.storage_pdf_path) {
        const { data: blob } = await admin.storage.from("latex-compile-cache").download(cacheRow.storage_pdf_path);
        if (blob) {
          pdfBase64 = encodeBase64(new Uint8Array(await blob.arrayBuffer()));
          pageCount = cacheRow.page_count || 0;
          compileTime = Number(cacheRow.compile_time_s || 0);
        }
      }
      return json({
        project: proj,
        role: m.role,
        members,
        files: files || [],
        source_hash: sourceHash,
        pdf_base64: pdfBase64,
        page_count: pageCount,
        compile_time: compileTime,
      });
    }

    // DELETE /projects/:id (owner only)
    if (req.method === "DELETE" && subPath === "/") {
      const m = await requireMember(admin, projectId, user.id, ["owner"]);
      if (m.error) return m.error;
      const { data: binFiles } = await admin
        .from("collab_files")
        .select("storage_path")
        .eq("project_id", projectId)
        .not("storage_path", "is", null);
      const pathsToRemove = (binFiles || []).map((f) => f.storage_path).filter(Boolean) as string[];
      if (pathsToRemove.length > 0) {
        await admin.storage.from("latex-assets").remove(pathsToRemove);
      }
      const { error: delErr } = await admin.from("collab_projects").delete().eq("id", projectId);
      if (delErr) return json({ error: delErr.message }, 500);
      return json({ deleted: projectId });
    }

    // GET /projects/:id/manifest
    if (req.method === "GET" && subPath === "/manifest") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor", "viewer"]);
      if (m.error) return m.error;
      const { data: proj } = await admin
        .from("collab_projects")
        .select("id, slug, title, doc_class, cloud_revision, updated_at")
        .eq("id", projectId)
        .single();
      const { data: files } = await admin
        .from("collab_files")
        .select("path, kind, sha256, size_bytes, updated_at")
        .eq("project_id", projectId)
        .order("path", { ascending: true });
      const sourceHash = await computeSourceManifestHash(files || []);
      return json({
        ...proj,
        role: m.role,
        source_hash: sourceHash,
        files: files || [],
      });
    }

    // POST /projects/:id/files/snapshot
    if (req.method === "POST" && subPath === "/files/snapshot") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const items = Array.isArray(body.files) ? (body.files as Array<Record<string, unknown>>) : [];
      if (items.length === 0) return json({ error: "No files supplied" }, 400);

      // Phase 1: validate ALL items and pre-check ALL optimistic conflicts BEFORE writing any row
      const stagedRows: Array<{ row: Record<string, unknown>; path: string; sha256: string }> = [];
      for (const item of items) {
        const rel = String(item.path ?? "");
        if (!isTextEditablePath(rel)) {
          return json({ error: `Invalid or non-editable path: ${rel}` }, 400);
        }
        const contentText = String(item.content_text ?? "");
        const byteLen = UTF8_ENCODER.encode(contentText).length;
        if (byteLen > MAX_TEXT_BYTES) {
          return json({ error: `File exceeds 1MB UTF-8 limit: ${rel}` }, 400);
        }
        if (typeof item.yjs_state_b64 === "string" && item.yjs_state_b64.length > MAX_YJS_STATE_B64_CHARS) {
          return json({ error: `Yjs state exceeds limit: ${rel}` }, 400);
        }
        const expectedHash = item.expected_sha256 ? String(item.expected_sha256) : "";
        if (expectedHash && !body.force) {
          const { data: cur } = await admin
            .from("collab_files")
            .select("sha256, content_text")
            .eq("project_id", projectId)
            .eq("path", rel)
            .maybeSingle();
          if (cur && cur.sha256 !== expectedHash) {
            return json({
              conflict: true,
              path: rel,
              disk_hash: cur.sha256,
              disk_code: cur.content_text || "",
              error: `${rel} changed in cloud`,
            }, 409);
          }
        }
        const newHash = await sha256Hex(contentText);
        const row: Record<string, unknown> = {
          project_id: projectId,
          path: rel,
          kind: "text",
          content_text: contentText,
          storage_path: null,
          sha256: newHash,
          size_bytes: byteLen,
          updated_by: user.id,
          updated_at: new Date().toISOString(),
        };
        if (typeof item.yjs_state_b64 === "string") row.yjs_state_b64 = item.yjs_state_b64;
        stagedRows.push({ row, path: rel, sha256: newHash });
      }

      // Phase 2: commit all validated rows atomically enough + single atomic revision bump
      const updated: Array<{ path: string; sha256: string }> = [];
      for (const s of stagedRows) {
        const { error: upErr } = await admin.from("collab_files").upsert(s.row, { onConflict: "project_id,path" });
        if (upErr) return json({ error: upErr.message }, 500);
        updated.push({ path: s.path, sha256: s.sha256 });
      }
      const rev = await bumpProjectRevision(admin, projectId);
      return json({ success: true, cloud_revision: rev, updated });
    }

    // POST /projects/:id/files/upload
    if (req.method === "POST" && subPath === "/files/upload") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const items = Array.isArray(body.files) ? (body.files as Array<Record<string, unknown>>) : [];
      const saved: Array<{ path: string; kind: string; sha256: string }> = [];
      const skipped: string[] = [];

      for (const item of items) {
        const rel = String(item.path ?? "").replace(/\\/g, "/").replace(/^\/+/, "");
        if (!isSafeRelativePath(rel)) {
          skipped.push(rel || "(invalid)");
          continue;
        }
        const bytes = decodeBase64Safe(String(item.data_base64 ?? ""), MAX_BINARY_BYTES);
        if (!bytes) {
          skipped.push(rel);
          continue;
        }
        const hash = await sha256Hex(bytes);
        // Optimistic concurrency for binary files using expected_sha256
        const expectedHash = item.expected_sha256 ? String(item.expected_sha256) : "";
        if (expectedHash && !body.force) {
          const { data: cur } = await admin
            .from("collab_files")
            .select("sha256")
            .eq("project_id", projectId)
            .eq("path", rel)
            .maybeSingle();
          if (cur && cur.sha256 !== expectedHash) {
            return json({
              conflict: true,
              path: rel,
              disk_hash: cur.sha256,
              error: `${rel} changed in cloud`,
            }, 409);
          }
        }
        if (isTextEditablePath(rel) && bytes.length <= MAX_TEXT_BYTES) {
          const text = new TextDecoder().decode(bytes);
          const textHash = await sha256Hex(text);
          // Clean up any prior binary blob if replacing a >1MB file with text
          const { data: prev } = await admin
            .from("collab_files")
            .select("storage_path")
            .eq("project_id", projectId)
            .eq("path", rel)
            .maybeSingle();
          const { error: upErr } = await admin.from("collab_files").upsert({
            project_id: projectId,
            path: rel,
            kind: "text",
            content_text: text,
            storage_path: null,
            sha256: textHash,
            size_bytes: bytes.length,
            updated_by: user.id,
            updated_at: new Date().toISOString(),
          }, { onConflict: "project_id,path" });
          if (upErr) {
            skipped.push(rel);
            continue;
          }
          if (prev?.storage_path) {
            await admin.storage.from("latex-assets").remove([prev.storage_path]);
          }
          saved.push({ path: rel, kind: "text", sha256: textHash });
        } else {
          const storagePath = `${projectId}/${rel}`;
          const { error: stErr } = await admin.storage.from("latex-assets").upload(storagePath, bytes, {
            upsert: true,
            contentType: guessMime(rel),
          });
          if (stErr) {
            skipped.push(rel);
            continue;
          }
          const { error: upErr } = await admin.from("collab_files").upsert({
            project_id: projectId,
            path: rel,
            kind: "binary",
            content_text: null,
            storage_path: storagePath,
            sha256: hash,
            size_bytes: bytes.length,
            updated_by: user.id,
            updated_at: new Date().toISOString(),
          }, { onConflict: "project_id,path" });
          if (upErr) {
            skipped.push(rel);
            continue;
          }
          saved.push({ path: rel, kind: "binary", sha256: hash });
        }
      }
      const rev = saved.length ? await bumpProjectRevision(admin, projectId) : undefined;
      return json({ success: saved.length > 0, saved, skipped, cloud_revision: rev });
    }

    // POST /projects/:id/entries/create
    if (req.method === "POST" && subPath === "/entries/create") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      let rel = String(body.path ?? "").trim().replace(/\\/g, "/").replace(/^\/+/, "");
      if (!rel || rel.endsWith("/")) return json({ error: "Invalid file path" }, 400);
      if (!rel.split("/").pop()?.includes(".")) rel += ".tex";
      if (!isTextEditablePath(rel)) return json({ error: "Invalid or unsupported file path" }, 400);
      const { data: exists } = await admin
        .from("collab_files")
        .select("id")
        .eq("project_id", projectId)
        .eq("path", rel)
        .maybeSingle();
      if (exists) return json({ error: "File already exists" }, 409);
      const contentText = String(body.content_text ?? "");
      const byteLen = UTF8_ENCODER.encode(contentText).length;
      if (byteLen > MAX_TEXT_BYTES) return json({ error: "File exceeds 1MB UTF-8 limit" }, 400);
      const hash = await sha256Hex(contentText);
      const { error: insErr } = await admin.from("collab_files").insert({
        project_id: projectId,
        path: rel,
        kind: "text",
        content_text: contentText,
        sha256: hash,
        size_bytes: byteLen,
        updated_by: user.id,
      });
      if (insErr) return json({ error: insErr.message }, 500);
      const rev = await bumpProjectRevision(admin, projectId);
      return json({ success: true, path: rel, sha256: hash, cloud_revision: rev });
    }

    // POST /projects/:id/entries/rename or /entries/move
    if (req.method === "POST" && (subPath === "/entries/rename" || subPath === "/entries/move")) {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const oldPath = String(body.old_path ?? body.path ?? body.source_path ?? "").trim().replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
      let newPath = "";
      if (subPath === "/entries/rename") {
        const newName = String(body.new_name ?? "").trim().replace(/\\/g, "/");
        if (!oldPath || !newName || newName.includes("/") || newName.startsWith(".") || newName.includes(":")) {
          return json({ error: "Invalid new name" }, 400);
        }
        const parent = oldPath.includes("/") ? oldPath.slice(0, oldPath.lastIndexOf("/")) : "";
        newPath = parent ? `${parent}/${newName}` : newName;
      } else {
        const targetFolder = String(body.target_folder ?? "").trim().replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
        const baseName = oldPath.split("/").pop() || "";
        newPath = targetFolder ? `${targetFolder}/${baseName}` : baseName;
      }
      if (!oldPath || !newPath || newPath.startsWith(oldPath + "/")) {
        return json({ error: "Invalid move/rename path" }, 400);
      }

      const { data: allFiles } = await admin
        .from("collab_files")
        .select("*")
        .eq("project_id", projectId);
      const affected = (allFiles || []).filter((f) => f.path === oldPath || f.path.startsWith(oldPath + "/"));
      if (affected.length === 0) return json({ error: "Entry not found" }, 404);

      const existingSet = new Set((allFiles || []).map((f) => f.path));
      for (const f of affected) {
        const dest = f.path === oldPath ? newPath : newPath + f.path.slice(oldPath.length);
        if (!isSafeRelativePath(dest)) return json({ error: `Invalid destination path: ${dest}` }, 400);
        if (f.kind === "binary" && isTextEditablePath(dest)) {
          return json({ error: `Cannot rename binary asset to text extension: ${dest}` }, 400);
        }
        if (f.kind === "text" && !isTextEditablePath(dest)) {
          return json({ error: `Cannot rename text file to binary extension: ${dest}` }, 400);
        }
        if (dest !== f.path && existingSet.has(dest)) {
          return json({ error: `Destination already exists: ${dest}` }, 409);
        }
      }

      for (const f of affected) {
        const dest = f.path === oldPath ? newPath : newPath + f.path.slice(oldPath.length);
        if (dest === f.path) continue;
        let nextStorage = f.storage_path;
        if (f.kind === "binary" && f.storage_path) {
          nextStorage = `${projectId}/${dest}`;
          const { error: mvErr } = await admin.storage.from("latex-assets").move(f.storage_path, nextStorage);
          if (mvErr) return json({ error: `Storage move failed: ${mvErr.message}` }, 500);
        }
        const { error: updErr } = await admin
          .from("collab_files")
          .update({ path: dest, storage_path: nextStorage, updated_by: user.id, updated_at: new Date().toISOString() })
          .eq("id", f.id);
        if (updErr) {
          if (f.kind === "binary" && f.storage_path && nextStorage !== f.storage_path) {
            await admin.storage.from("latex-assets").move(nextStorage, f.storage_path);
          }
          return json({ error: `Database update failed: ${updErr.message}` }, 500);
        }
      }
      const rev = await bumpProjectRevision(admin, projectId);
      return json({ success: true, old_path: oldPath, new_path: newPath, cloud_revision: rev });
    }

    // POST /projects/:id/entries/delete
    if (req.method === "POST" && subPath === "/entries/delete") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const targetPath = String(body.path ?? "").trim().replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
      if (!targetPath) return json({ error: "Path cannot be empty" }, 400);
      const { data: allFiles } = await admin
        .from("collab_files")
        .select("id, path, storage_path")
        .eq("project_id", projectId);
      const toDelete = (allFiles || []).filter((f) => f.path === targetPath || f.path.startsWith(targetPath + "/"));
      if (toDelete.length === 0) return json({ error: "File or folder not found" }, 404);
      const storageKeys = toDelete.map((f) => f.storage_path).filter(Boolean) as string[];
      if (storageKeys.length > 0) await admin.storage.from("latex-assets").remove(storageKeys);
      const { error: delErr } = await admin.from("collab_files").delete().in("id", toDelete.map((f) => f.id));
      if (delErr) return json({ error: delErr.message }, 500);
      const rev = await bumpProjectRevision(admin, projectId);
      return json({ success: true, deleted: targetPath, cloud_revision: rev });
    }

    // GET /projects/:id/assets?path=...
    if (req.method === "GET" && subPath === "/assets") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor", "viewer"]);
      if (m.error) return m.error;
      const rel = url.searchParams.get("path") || "";
      if (!isSafeRelativePath(rel)) return json({ error: "Invalid asset path" }, 400);
      const { data: row } = await admin
        .from("collab_files")
        .select("kind, content_text, storage_path")
        .eq("project_id", projectId)
        .eq("path", rel)
        .maybeSingle();
      if (!row) return json({ error: "Asset not found" }, 404);
      if (row.kind === "text") {
        return new Response(row.content_text || "", {
          status: 200,
          headers: { ...corsHeadersForRequest(req), "Content-Type": guessMime(rel), "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" },
        });
      }
      if (!row.storage_path) return json({ error: "Asset storage missing" }, 404);
      const { data: blob, error: dlErr } = await admin.storage.from("latex-assets").download(row.storage_path);
      if (dlErr || !blob) return json({ error: "Asset download failed" }, 404);
      const asBase64 = url.searchParams.get("format") === "base64";
      const bytes = new Uint8Array(await blob.arrayBuffer());
      if (asBase64) {
        return json({ path: rel, mime: guessMime(rel), data_base64: encodeBase64(bytes) });
      }
      const assetHeaders: Record<string, string> = {
        ...corsHeadersForRequest(req),
        "Content-Type": guessMime(rel),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
      };
      if (rel.toLowerCase().endsWith(".svg")) {
        assetHeaders["Content-Security-Policy"] = "sandbox";
      }
      return new Response(bytes, { status: 200, headers: assetHeaders });
    }

    // Collaborator management (Owner only)
    if (req.method === "POST" && subPath === "/members") {
      const m = await requireMember(admin, projectId, user.id, ["owner"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const targetUsername = normalizeUsername(body.username);
      const role = String(body.role ?? "viewer").toLowerCase();
      if (!isValidUsername(targetUsername)) return json({ error: "Invalid username" }, 400);
      const { data: targetProf } = await admin
        .from("collab_profiles")
        .select("id, username")
        .eq("username", targetUsername)
        .maybeSingle();
      if (!targetProf) return json({ error: `User '@${targetUsername}' not found. Ask them to sign up first.` }, 404);
      const { data: proj } = await admin.from("collab_projects").select("owner_id").eq("id", projectId).single();
      const check = canMutateMember(m.role, targetProf.id, proj?.owner_id, role);
      if (!check.ok) return json({ error: check.error }, 400);

      const { error: memUpErr } = await admin.from("collab_members").upsert({
        project_id: projectId,
        user_id: targetProf.id,
        role,
        added_by: user.id,
      }, { onConflict: "project_id,user_id" });
      if (memUpErr) return json({ error: memUpErr.message }, 500);
      return json({ success: true, members: await fetchMembers(admin, projectId) });
    }

    const memberMatch = subPath.match(/^\/members\/([^/]+)$/);
    if (memberMatch) {
      const targetUserId = memberMatch[1];
      if (!UUID_RE.test(targetUserId)) return json({ error: "Invalid user ID" }, 400);
      const m = await requireMember(admin, projectId, user.id, ["owner"]);
      if (m.error) return m.error;
      const { data: proj } = await admin.from("collab_projects").select("owner_id").eq("id", projectId).single();

      if (req.method === "PATCH") {
        const body = await readJson(req);
        const role = String(body.role ?? "").toLowerCase();
        const check = canMutateMember(m.role, targetUserId, proj?.owner_id, role);
        if (!check.ok) return json({ error: check.error }, 400);
        const { error: updErr } = await admin
          .from("collab_members")
          .update({ role })
          .eq("project_id", projectId)
          .eq("user_id", targetUserId);
        if (updErr) return json({ error: updErr.message }, 500);
        return json({ success: true, members: await fetchMembers(admin, projectId) });
      }
      if (req.method === "DELETE") {
        const check = canMutateMember(m.role, targetUserId, proj?.owner_id, undefined);
        if (!check.ok) return json({ error: check.error }, 400);
        const { error: delErr } = await admin
          .from("collab_members")
          .delete()
          .eq("project_id", projectId)
          .eq("user_id", targetUserId);
        if (delErr) return json({ error: delErr.message }, 500);
        return json({ success: true, members: await fetchMembers(admin, projectId) });
      }
    }

    // POST /projects/:id/compile (Owner & Editor)
    if (req.method === "POST" && subPath === "/compile") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const { data: files } = await admin
        .from("collab_files")
        .select("path, kind, content_text, storage_path, sha256")
        .eq("project_id", projectId);
      const fileRows = files || [];
      const sourceHash = await computeSourceManifestHash(fileRows);

      const { data: cacheHit } = await admin
        .from("collab_compile_cache")
        .select("*")
        .eq("source_hash", sourceHash)
        .maybeSingle();
      if (cacheHit?.storage_pdf_path) {
        const { data: pdfBlob } = await admin.storage.from("latex-compile-cache").download(cacheHit.storage_pdf_path);
        if (pdfBlob) {
          return json({
            success: true,
            cached: true,
            source_hash: sourceHash,
            pdf_base64: encodeBase64(new Uint8Array(await pdfBlob.arrayBuffer())),
            synctex_gz_b64: cacheHit.synctex_gz_b64 || "",
            page_count: cacheHit.page_count || 0,
            compile_time: Number(cacheHit.compile_time_s || 0),
          });
        }
      }

      const koyebUrl = (Deno.env.get("KOYEB_COMPILE_URL") || "").trim().replace(/\/+$/, "");
      if (!koyebUrl) {
        return json({
          success: false,
          worker_unconfigured: true,
          source_hash: sourceHash,
          error: "Cloud compile worker (KOYEB_COMPILE_URL) is not configured yet. Deploy compile-worker/ on Render Free or compile from Owner's Local Studio.",
        }, 503);
      }

      const workerFiles: Array<Record<string, unknown>> = [];
      let totalBytes = 0;
      for (const f of fileRows) {
        if (f.kind === "text") {
          const txt = f.content_text || "";
          totalBytes += UTF8_ENCODER.encode(txt).length;
          if (totalBytes > MAX_TOTAL_COMPILE_BYTES) {
            return json({ success: false, error: "Project exceeds 35 MB cloud compile limit" }, 413);
          }
          workerFiles.push({ path: f.path, kind: "text", content_text: txt });
        } else if (f.storage_path) {
          const { data: blob, error: dlErr } = await admin.storage.from("latex-assets").download(f.storage_path);
          if (dlErr || !blob) {
            return json({ success: false, error: `Missing binary asset in storage: ${f.path}` }, 502);
          }
          const b = new Uint8Array(await blob.arrayBuffer());
          totalBytes += b.byteLength;
          if (totalBytes > MAX_TOTAL_COMPILE_BYTES) {
            return json({ success: false, error: "Project exceeds 35 MB cloud compile limit" }, 413);
          }
          workerFiles.push({
            path: f.path,
            kind: "binary",
            data_base64: encodeBase64(b),
          });
        }
      }

      const workerSecret = (Deno.env.get("WORKER_SECRET") || "").trim();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (workerSecret) headers["X-Worker-Secret"] = workerSecret;

      const ctrl = new AbortController();
      const tid = setTimeout(() => ctrl.abort(), WORKER_FETCH_TIMEOUT_MS);
      let resp: Response;
      let workerText = "";
      try {
        resp = await fetch(`${koyebUrl}/compile`, {
          method: "POST",
          headers,
          body: JSON.stringify({ source_hash: sourceHash, main_file: "main.tex", files: workerFiles }),
          signal: ctrl.signal,
        });
        workerText = await resp.text();
      } catch (fetchErr) {
        return json({ success: false, source_hash: sourceHash, error: `Compile worker unreachable/timed out: ${(fetchErr as Error)?.message}` }, 504);
      } finally {
        clearTimeout(tid);
      }
      let workerRes: Record<string, unknown> = {};
      try { workerRes = JSON.parse(workerText); } catch {
        return json({ success: false, source_hash: sourceHash, error: `Compile worker returned non-JSON (HTTP ${resp.status})` }, 502);
      }
      if (!resp.ok || !workerRes.success || !workerRes.pdf_base64) {
        return json({
          success: false,
          source_hash: sourceHash,
          compile_time: workerRes.compile_time || 0,
          error: workerRes.error || workerRes.detail || `Compile worker failed (HTTP ${resp.status})`,
        }, resp.ok ? 200 : resp.status);
      }

      const pdfBytes = decodeBase64Safe(String(workerRes.pdf_base64), MAX_PDF_CACHE_BYTES);
      if (pdfBytes) {
        const storagePdfPath = `cache/${sourceHash}.pdf`;
        const { error: upCacheErr } = await admin.storage.from("latex-compile-cache").upload(storagePdfPath, pdfBytes, {
          upsert: true,
          contentType: "application/pdf",
        });
        if (!upCacheErr) {
          await admin.from("collab_compile_cache").upsert({
            source_hash: sourceHash,
            storage_pdf_path: storagePdfPath,
            synctex_gz_b64: String(workerRes.synctex_gz_b64 || ""),
            page_count: Number(workerRes.page_count || 0),
            compile_time_s: Number(workerRes.compile_time || 0),
          });
        }
      }

      return json({
        success: true,
        cached: Boolean(workerRes.cached),
        source_hash: sourceHash,
        pdf_base64: workerRes.pdf_base64,
        synctex_gz_b64: workerRes.synctex_gz_b64 || "",
        page_count: Number(workerRes.page_count || 0),
        compile_time: Number(workerRes.compile_time || 0),
      });
    }

    // POST /projects/:id/cache-pdf (Owner/Editor local Tectonic pushes compiled PDF cache)
    if (req.method === "POST" && subPath === "/cache-pdf") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const sourceHash = String(body.source_hash ?? "");
      const pdfB64 = String(body.pdf_base64 ?? "");
      const syncB64 = String(body.synctex_gz_b64 ?? "");
      if (!SHA256_RE.test(sourceHash)) {
        return json({ error: "source_hash must be 64-char lowercase hex SHA-256" }, 400);
      }
      if (!pdfB64) return json({ error: "pdf_base64 required" }, 400);
      // Verify source_hash matches THIS project's actual files (blocks cross-project cache poisoning!)
      const { data: pFiles } = await admin.from("collab_files").select("path, sha256").eq("project_id", projectId);
      const actualHash = await computeSourceManifestHash(pFiles || []);
      if (sourceHash !== actualHash) {
        return json({ error: "source_hash does not match project manifest" }, 400);
      }
      const pdfBytes = decodeBase64Safe(pdfB64, MAX_PDF_CACHE_BYTES);
      if (!pdfBytes) return json({ error: "Invalid or oversized PDF payload" }, 400);
      if (syncB64 && !decodeBase64Safe(syncB64, 5 * 1024 * 1024)) {
        return json({ error: "Invalid or oversized SyncTeX payload" }, 400);
      }
      const storagePdfPath = `cache/${sourceHash}.pdf`;
      const { error: stErr } = await admin.storage.from("latex-compile-cache").upload(storagePdfPath, pdfBytes, {
        upsert: true,
        contentType: "application/pdf",
      });
      if (stErr) return json({ error: `Cache upload failed: ${stErr.message}` }, 500);
      const { error: dbErr } = await admin.from("collab_compile_cache").upsert({
        source_hash: sourceHash,
        storage_pdf_path: storagePdfPath,
        synctex_gz_b64: syncB64,
        page_count: Number(body.page_count || 0),
        compile_time_s: Number(body.compile_time || 0),
      });
      if (dbErr) return json({ error: `Cache metadata failed: ${dbErr.message}` }, 500);
      return json({ success: true, source_hash: sourceHash });
    }

    // GET /projects/:id/pdf
    if (req.method === "GET" && subPath === "/pdf") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor", "viewer"]);
      if (m.error) return m.error;
      const { data: files } = await admin.from("collab_files").select("path, sha256").eq("project_id", projectId);
      const sourceHash = await computeSourceManifestHash(files || []);
      const { data: cacheHit } = await admin
        .from("collab_compile_cache")
        .select("*")
        .eq("source_hash", sourceHash)
        .maybeSingle();
      if (!cacheHit?.storage_pdf_path) return json({ has_pdf: false, source_hash: sourceHash });
      const { data: blob } = await admin.storage.from("latex-compile-cache").download(cacheHit.storage_pdf_path);
      if (!blob) return json({ has_pdf: false, source_hash: sourceHash });
      return json({
        has_pdf: true,
        source_hash: sourceHash,
        pdf_base64: encodeBase64(new Uint8Array(await blob.arrayBuffer())),
        page_count: cacheHit.page_count || 0,
        compile_time: Number(cacheHit.compile_time_s || 0),
      });
    }

    // POST /projects/:id/synctex
    if (req.method === "POST" && subPath === "/synctex") {
      const m = await requireMember(admin, projectId, user.id, ["owner", "editor", "viewer"]);
      if (m.error) return m.error;
      const body = await readJson(req);
      const page = Number(body.page);
      const x = Number(body.x);
      const y = Number(body.y);
      if (!Number.isInteger(page) || page < 1 || !Number.isFinite(x) || !Number.isFinite(y)) {
        return json({ found: false, error: "Invalid synctex coordinates" }, 400);
      }
      const { data: files } = await admin.from("collab_files").select("path, sha256").eq("project_id", projectId);
      const sourceHash = await computeSourceManifestHash(files || []);
      const { data: cacheHit } = await admin
        .from("collab_compile_cache")
        .select("synctex_gz_b64")
        .eq("source_hash", sourceHash)
        .maybeSingle();
      if (!cacheHit?.synctex_gz_b64) return json({ found: false });
      const hit = await resolveSynctexFromB64(cacheHit.synctex_gz_b64, page, x, y);
      return json(hit || { found: false });
    }

    return json({ error: "Not found" }, 404);
  } catch (err) {
    console.error("collab-api error:", err);
    return json({ error: (err as Error)?.message || "Internal server error" }, 500);
  }
});
