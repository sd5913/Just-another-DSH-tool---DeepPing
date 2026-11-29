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
  const appData = process.env.APPDATA;
  if (appData) return join(appData, "lolping-desktop", "intents.jsonl");
  return join(homedir(), "lolping-desktop", "intents.jsonl");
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
  const region = Array.isArray(intent?.region) ? intent.region.join(" x ") : "unknown";
  const when = intent?.ts ?? "unknown time";
  return [
    "[DeepPing vision ping]",
    `The user pinged the "Enemy Missing" sector at screen position ${intent?.x ?? "?"},${intent?.y ?? "?"} at ${when}.`,
    "Attached is a screenshot of the area around the cursor.",
    "Your job: in 1-2 sentences, say what game-relevant information is visible and what to do about it.",
    'If this is not a game view (browser, coursework, desktop, etc.), reply only with "Not a game view." and stop.',
    "Do not discuss the DeepPing/DSH session mechanism, do not mention the ping label mismatch, and do not ask follow-up questions.",
  ].join(" ");
}
