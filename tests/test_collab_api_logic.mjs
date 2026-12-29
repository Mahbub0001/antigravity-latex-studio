import test from "node:test";
import assert from "node:assert/strict";
import {
  normalizeUsername,
  isValidUsername,
  usernameToInternalEmail,
  isSafeRelativePath,
  isTextEditablePath,
  hasRole,
  canMutateMember,
  computeSourceManifestHash,
  SHA256_RE,
} from "../supabase/functions/collab-api/validators.mjs";

test("normalizeUsername lowercases and trims, isValidUsername enforces bounds and charset", () => {
  assert.equal(normalizeUsername("  Jahida.Jinar_01 "), "jahida.jinar_01");
  assert.equal(isValidUsername("mahbub_01"), true);
  assert.equal(isValidUsername("j.j-1"), true);
  assert.equal(isValidUsername("ab"), false);
  assert.equal(isValidUsername("a".repeat(33)), false);
  assert.equal(isValidUsername("bad user"), false);
  assert.equal(isValidUsername("bad@name"), false);
  assert.equal(isValidUsername("upperCase"), false);
});

test("usernameToInternalEmail builds synthetic internal domain", () => {
  assert.equal(usernameToInternalEmail("jinar"), "jinar@users.latexstudio.local");
});

test("isSafeRelativePath accepts valid LaTeX paths and blocks traversal and dangerous files", () => {
  assert.equal(isSafeRelativePath("main.tex"), true);
  assert.equal(isSafeRelativePath("sections/intro.tex"), true);
  assert.equal(isSafeRelativePath("figures/fig_1.png"), true);
  assert.equal(isTextEditablePath("sections/intro.tex"), true);
  assert.equal(isTextEditablePath("figures/fig_1.png"), false);

  for (const bad of [
    "",
    "../secret.tex",
    "a/../../b.tex",
    "/etc/passwd",
    ".git/config",
    ".env",
    "figures/.hidden.png",
    "C:\\secret.tex",
    "latex_studio.html",
    "evil.exe",
    "shell.ps1",
    "main.pdf",
    "page.html",
  ]) {
    assert.equal(isSafeRelativePath(bad), false, `expected reject for ${bad}`);
  }
  assert.equal(isSafeRelativePath("figures/diagram.pdf"), true);
  assert.equal(isSafeRelativePath("figures/main.pdf"), true);
  assert.equal(isSafeRelativePath("MAIN.PDF"), false);
  assert.equal(SHA256_RE.test("a".repeat(64)), true);
  assert.equal(SHA256_RE.test("A".repeat(64)), false);
  assert.equal(SHA256_RE.test("a".repeat(63)), false);
});

test("hasRole enforces strict role checks", () => {
  assert.equal(hasRole("owner", ["owner", "editor"]), true);
  assert.equal(hasRole("editor", ["owner", "editor"]), true);
  assert.equal(hasRole("viewer", ["owner", "editor"]), false);
  assert.equal(hasRole("viewer", ["owner", "editor", "viewer"]), true);
  assert.equal(hasRole(null, ["viewer"]), false);
  assert.equal(hasRole("admin", ["owner"]), false);
});

test("canMutateMember restricts member changes to owner and protects owner row", () => {
  const ownerId = "u-owner";
  assert.deepEqual(canMutateMember("owner", "u-editor", ownerId, "editor"), { ok: true });
  assert.deepEqual(canMutateMember("owner", "u-editor", ownerId, "viewer"), { ok: true });
  assert.equal(canMutateMember("editor", "u-other", ownerId, "viewer").ok, false);
  assert.equal(canMutateMember("viewer", "u-other", ownerId, "viewer").ok, false);
  assert.equal(canMutateMember("owner", ownerId, ownerId, "viewer").ok, false);
  assert.equal(canMutateMember("owner", "u-editor", ownerId, "owner").ok, false);
});

test("computeSourceManifestHash is order-independent and changes on any content edit", async () => {
  const h1 = await computeSourceManifestHash([
    { path: "references.bib", sha256: "bbb" },
    { path: "main.tex", sha256: "aaa" },
  ]);
  const h2 = await computeSourceManifestHash([
    { path: "main.tex", sha256: "aaa" },
    { path: "references.bib", sha256: "bbb" },
  ]);
  const h3 = await computeSourceManifestHash([
    { path: "main.tex", sha256: "aac" },
    { path: "references.bib", sha256: "bbb" },
  ]);
  assert.equal(h1, h2);
  assert.notEqual(h1, h3);
  assert.equal(h1.length, 64);
});
