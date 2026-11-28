/**
 * lolping-intents — a DSH bundle that exposes LoLPing's ping intents to the agent.
 *
 * LoLPing (the desktop ping wheel) writes `intents.jsonl` whenever a slice with
 * an injected action is committed. This plugin:
 *   - registers the `lolping_intents` tool so the agent can read the latest
 *     intents (and the screenshot path for region captures);
 *   - optionally watches the file and logs new intents as they arrive.
 *
 * It never talks to the game and never injects input: it is a read-only bridge
 * on the desktop side of the cursor.
 */

import { readFileSync, statSync } from "node:fs";
import { defineTool } from "@deepseek-ai/dsh-tools";

import { appendFileSync } from "node:fs";
import { join } from "node:path";

import {
  enemyMissingPrompt,
  intentsPath,
  pickLatestSession,
  pollNew,
  readIntents,
  summary,
} from "./lib/intents.js";

export const name = "lolping-intents";

/** Small file log the user (or the agent) can read without the Host console. */
export function debugLog(message) {
  try {
    const dir = process.env.APPDATA
      ? join(process.env.APPDATA, "lolping-desktop")
      : process.cwd();
    appendFileSync(
      join(dir, "plugin-debug.log"),
      `${new Date().toISOString()} ${message}\n`,
      "utf8",
    );
  } catch {
    // Never let diagnostics break the plugin.
  }
}

/** Only the tool registry is required; the agent services are looked up softly. */
export const inject = ["tools"];

const INTENT_SCHEMA = {
  type: "object",
  additionalProperties: true,
  properties: {
    ts: { type: "string", required: true },
    sector: { type: "integer", required: true },
    name: { type: "string", required: true },
    action: { type: "string", required: true },
    x: { type: "integer", required: true },
    y: { type: "integer", required: true },
    region: { type: "array", items: { type: "integer" } },
    screenshot: { type: "string" },
    text: { type: "string" },
    score: { type: "integer" },
    mode: { type: "string" },
  },
};

const READ_OUTPUT = {
  type: "object",
  additionalProperties: false,
  properties: {
    path: { type: "string", required: true },
    count: { type: "integer", required: true },
    intents: { type: "array", required: true, items: INTENT_SCHEMA },
  },
};

function jsonOutput(schema) {
  return {
    schema,
    render: (_args, value) => [{ type: "text", text: JSON.stringify(value) }],
  };
}

/** Send one Enemy Missing capture to the most recent live session. */
function followUpCapture(ctx, config, intent) {
  if (config.autoFollowup === false) {
    debugLog("followup skip: autoFollowup=false");
    return;
  }
  if (intent.action !== "capture_region") {
    debugLog(`followup skip: action=${intent.action}`);
    return;
  }
  const path = intent.screenshot;
  if (!path || !path.length) {
    debugLog("followup skip: no screenshot path");
    return;
  }
  const sessions = ctx.get?.("sessions");
  const agents = ctx.get?.("agents");
  debugLog(
    `followup start: sessions=${Boolean(sessions)} agents=${Boolean(agents)} ` +
      `storeSize=${sessions?.store?.size ?? "?"}`,
  );
  if (!sessions || !agents) return;

  const preferred = process.env.DSH_SESSION_ID;
  let session = preferred ? sessions.store?.get?.(preferred) : undefined;
  debugLog(`preferred=${preferred ?? "none"} preferredFound=${Boolean(session)}`);
  if (!session) session = pickLatestSession(sessions.store);
  if (!session) {
    debugLog("followup skip: no live session found");
    return;
  }
  const agent = agents.get?.(session.id);
  debugLog(`session=${session.id} agent=${Boolean(agent)}`);
  if (!agent || typeof agent.followup !== "function") {
    debugLog("followup skip: agent unavailable");
    return;
  }

  let data;
  try {
    data = readFileSync(path).toString("base64");
  } catch (error) {
    debugLog(`followup read failed: ${error?.message ?? error}`);
    return;
  }
  debugLog(`png bytes=${data.length} base64 chars`);
  import("@deepseek-ai/dsh-llm")
    .then(({ createUserMessage }) => {
      try {
        agent.followup(
          createUserMessage({
            content: [
              { type: "text", text: enemyMissingPrompt(intent) },
              { type: "image", mimeType: "image/png", data },
            ],
            source: { kind: "user" },
          }),
        );
        debugLog("followup sent OK");
        console.log("[lolping-intents] handed Enemy Missing to the DSH session");
      } catch (error) {
        debugLog(`followup failed: ${error?.message ?? error}`);
      }
    })
    .catch((error) => {
      debugLog(`followup import failed: ${error?.message ?? error}`);
      console.warn("[lolping-intents] follow-up failed:", error?.message ?? error);
    });
}

export function apply(ctx, config = {}) {
  debugLog(`apply config=${JSON.stringify(config)}`);
  const path = intentsPath(config.intentsPath);
  debugLog(`intents path=${path}`);

  ctx.tools.register(
    defineTool({
      name: "lolping_intents",
      description:
        "Read the latest LoLPing ping intents. Use this after the user pings a " +
        "slice with an injected action (for example Enemy Missing or On My Way) " +
        "or asks what the wheel just sent. Region captures carry a PNG path.",
      parameters: {
        limit: {
          type: "integer",
          description: "How many recent intents to return (1-100, default 5).",
        },
      },
      output: jsonOutput(READ_OUTPUT),
      async execute(args) {
        const intents = readIntents(path, Number(args.limit ?? 5));
        return { path, count: intents.length, intents };
      },
    }),
  );

  if (config.watch !== false) {
    let initialized = false;
    let offset = 0;
    const timer = setInterval(() => {
      try {
        if (!initialized) {
          // Start at the end of the existing log: old pings must not wake the
          // agent when the plugin loads.
          initialized = true;
          try {
            offset = statSync(path).size;
          } catch {
            offset = 0;
          }
          debugLog(`watcher initialised at offset=${offset}`);
          return;
        }
        const result = pollNew(path, offset);
        offset = result.offset;
        for (const intent of result.intents) {
          debugLog(`new intent: ${summary(intent)} action=${intent.action}`);
          console.log(`[lolping-intents] ${summary(intent)}`);
          followUpCapture(ctx, config, intent);
        }
      } catch (error) {
        console.warn("[lolping-intents] watch failed:", error);
      }
    }, 500);
    timer.unref?.();
    return () => clearInterval(timer);
  }
}
