export const USERNAME_RE = /^[a-z0-9_.-]{3,32}$/;
export const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const EDITABLE_EXTS = new Set([
  ".tex", ".bib", ".cls", ".sty", ".txt", ".md", ".bst", ".def", ".cfg",
]);

export const SAFE_ASSET_EXTS = new Set([
  ...EDITABLE_EXTS,
  ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff",
  ".pdf", ".eps",
  ".csv", ".tsv", ".json", ".yaml", ".yml", ".dat", ".xml", ".toml",
  ".ttf", ".otf", ".woff", ".woff2",
]);

export const SHA256_RE = /^[0-9a-f]{64}$/;

export const EXCLUDED_FILES = new Set([
  "metadata.json", "latex_studio.html", ".DS_Store", "Thumbs.db",
]);

export const IGNORED_DIRS = new Set([
  ".git", ".trash", "__pycache__", ".ipynb_checkpoints", "node_modules",
]);

export function normalizeUsername(raw) {
  return String(raw ?? "").trim().toLowerCase();
}

export function isValidUsername(raw) {
  return typeof raw === "string" && USERNAME_RE.test(raw);
}

export function usernameToInternalEmail(username) {
  return `${normalizeUsername(username)}@users.latexstudio.local`;
}

export function getExtension(filename) {
  const idx = filename.lastIndexOf(".");
  return idx >= 0 ? filename.slice(idx).toLowerCase() : "";
}

export function isSafeRelativePath(rawPath) {
  if (typeof rawPath !== "string" || !rawPath || rawPath.includes("\0")) return false;
  if (rawPath.startsWith("/") || rawPath.startsWith("\\") || rawPath.includes(":")) return false;
  const norm = rawPath.replace(/\\/g, "/");
  const parts = norm.split("/");
  if (parts.some((p) => !p || p === "." || p === ".." || p.startsWith(".") || IGNORED_DIRS.has(p))) {
    return false;
  }
  const base = parts[parts.length - 1];
  // Block compiled root main.pdf while allowing figures/main.pdf
  if (EXCLUDED_FILES.has(base) || norm.toLowerCase() === "main.pdf") return false;
  const ext = getExtension(base);
  return SAFE_ASSET_EXTS.has(ext);
}

export function isTextEditablePath(rawPath) {
  if (!isSafeRelativePath(rawPath)) return false;
  return EDITABLE_EXTS.has(getExtension(rawPath));
}

export function hasRole(role, allowedRoles) {
  return typeof role === "string" && Array.isArray(allowedRoles) && allowedRoles.includes(role);
}

export function canMutateMember(actorRole, targetUserId, ownerId, requestedRole) {
  if (actorRole !== "owner") {
    return { ok: false, error: "Only the project owner can manage collaborators" };
  }
  if (!targetUserId || targetUserId === ownerId) {
    return { ok: false, error: "Cannot modify or remove the project owner" };
  }
  if (requestedRole !== undefined && requestedRole !== "editor" && requestedRole !== "viewer") {
    return { ok: false, error: "Role must be 'editor' or 'viewer'" };
  }
  return { ok: true };
}

export async function sha256Hex(input) {
  const bytes = typeof input === "string" ? new TextEncoder().encode(input) : input;
  const buf = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function computeSourceManifestHash(files) {
  const normalized = (files || [])
    .filter((f) => f && f.path && f.sha256)
    .map((f) => `${String(f.path)}:${String(f.sha256)}`)
    .sort()
    .join("\n");
  return await sha256Hex(normalized);
}
