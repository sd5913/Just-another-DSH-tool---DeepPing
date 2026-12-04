/**
 * Pure helpers for the LoLPing intent log.
 *
 * LoLPing appends one JSON line per committed ping that has an injected action:
 *
 *   {"ts":"...","sector":4,"name":"Enemy Missing","action":"capture_region",
 *    "x":826,"y":237,"region":[506,57,640,360],"screenshot":"...png", "text":"...",
 *    "score":88,"mode":"text"}
 *
 * Keeping this file free of DSH imports lets the test runner (and any tooling)
 * load it with plain Node.
 */

import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

/** Default location of the log, matching lolping's `intent.intents_path()`. */
export function intentsPath(override) {
  if (override) return override;
  const appData = process.env.APPDATA || join(homedir(), ".config");
  const current = join(appData, "DeepPing", "intents.jsonl");
  const legacy = join(appData, "lolping-desktop", "intents.jsonl");
  // A fresh install may not have created the directory yet: watch the new
  // path. During migration, prefer it once it exists; older plugin builds
  // still watch the legacy mirrored file.
  if (existsSync(join(appData, "DeepPing"))) return current;
  if (existsSync(legacy)) return legacy;
  return current;
}

/** Parse the whole log, skipping malformed lines (lolping may be mid-write). */
export function parseIntents(text) {
  const records = [];
  for (const raw of String(text).split(/\r?\n/)) {
    if (!raw.trim()) continue;
    try {
      const value = JSON.parse(raw);
      if (value && typeof value === "object") records.push(value);
    } catch {
      // A partially flushed last line is expected; ignore it.
    }
  }
  return records;
}

/** Read the last `limit` intents (oldest first). */
export function readIntents(path, limit = 5) {
  if (!existsSync(path)) return [];
  const count = Math.max(1, Math.min(100, Number(limit) || 5));
  return parseIntents(readFileSync(path, "utf8")).slice(-count);
}

/**
 * Read complete lines appended after `offset` bytes.
 * Returns `{ offset, intents, reset }`; `reset` means the file shrank and the
 * caller should treat the result as a fresh read.
 */
export function pollNew(path, offset = 0) {
  if (!existsSync(path)) return { offset: 0, intents: [], reset: true };
  const text = readFileSync(path, "utf8");
  const bytes = Buffer.byteLength(text, "utf8");
  if (bytes < offset) {
    return { offset: bytes, intents: parseIntents(text), reset: true };
  }
  const appended = Buffer.from(text, "utf8").subarray(offset).toString("utf8");
  const cut = appended.lastIndexOf("\n");
  if (cut < 0) return { offset, intents: [], reset: false };
  const complete = appended.slice(0, cut + 1);
  return {
    offset: offset + Buffer.byteLength(complete, "utf8"),
    intents: parseIntents(complete),
    reset: false,
  };
}

/** Compact one-line summary used by the watcher log and tool rendering. */
export function summary(intent) {
  const name = String(intent?.name ?? "?");
  const action = String(intent?.action ?? "?");
  const score = intent?.score ?? "";
  return `${name} · ${action}${score === "" ? "" : ` · score ${score}`}`;
}

/** Pick the most recently created live session from the sessions store. */
export function pickLatestSession(store) {
  if (!store || typeof store.values !== "function") return undefined;
  let best;
  for (const session of store.values()) {
    const created = Number(session?.header?.createdAt ?? 0);
    if (!best || created >= best.created) best = { created, session };
  }
  return best?.session;
}

/** Newest live session created after `sinceMs`, if any. */
export function newestSessionAfter(store, sinceMs) {
  if (!store || typeof store.values !== "function") return undefined;
  let best;
  for (const session of store.values()) {
    const created = Number(session?.header?.createdAt ?? 0);
    if (created > sinceMs && (!best || created >= best.created)) {
      best = { created, session };
    }
  }
  return best?.session;
}

/** Archived session ids from the DSH workspace store (visible = not archived). */
export function readArchivedSessionIds(path = workspaceStorePath()) {
  try {
    const raw = JSON.parse(readFileSync(path, "utf8"));
    const ids = raw?.tables?.session?.archivedSessionIds;
    return new Set(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set();
  }
}

export function workspaceStorePath() {
  const home = process.env.DSH_HOME || join(homedir(), ".dsh");
  return join(home, "storages", "workspace.json");
}

/** Session recency for "current": updatedAt first, then createdAt. */
export function sessionRecency(session) {
  const header = session?.header ?? {};
  const value = header.updatedAt ?? header.updated_at ?? header.createdAt;
  if (typeof value === "number") return value;
  const parsed = Date.parse(String(value ?? ""));
  return Number.isFinite(parsed) ? parsed : 0;
}

/** Most recently used live session (falls back to newest when no updatedAt). */
export function pickMostRecentSession(store, excludeIds = new Set()) {
  if (!store || typeof store.values !== "function") return undefined;
  let best;
  for (const session of store.values()) {
    if (excludeIds.has(session?.id)) continue;
    const recency = sessionRecency(session);
    if (!best || recency >= best.recency) best = { recency, session };
  }
  return best?.session;
}

/** Newest live session whose id was not in `seen` at start. */
export function newestSessionNotIn(store, seen) {
  if (!store || typeof store.entries !== "function") return undefined;
  const known = seen instanceof Set ? seen : new Set(seen ?? []);
  let best;
  for (const [id, session] of store) {
    if (known.has(id)) continue;
    const created = Number(session?.header?.createdAt ?? 0);
    if (!best || created >= best.created) best = { created, session };
  }
  return best?.session;
}

/** Prompt sent to the agent for an Enemy Missing capture. */
export function enemyMissingPrompt(intent) {
  const custom = typeof intent?.prompt === "string" ? intent.prompt.trim() : "";
  if (custom) return custom;
  return [
    "[DeepPing ping: Enemy Missing]",
    "Attached is a screenshot of the area around the cursor at ping time.",
    "In 1-2 sentences, say what is visible and what, if anything, is worth acting on.",
    "Do not discuss the ping or session mechanism.",
    'If the screenshot is not informative, reply only with "Nothing actionable."',
  ].join(" ");
}
