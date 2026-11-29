/**
 * lolping-intents — a DSH bundle that exposes LoLPing's ping intents to the agent.
 *
 * LoLPing (the desktop ping wheel) writes `intents.jsonl` whenever a slice with
 * an injected action is committed. This plugin:
 *   - registers the `lolping_intents` tool so the agent can read the latest
 *     intents (and the screenshot path for region captures);
 *   - optionally watches the file and pushes the Enemy Missing capture into the
 *     running session.
 *
 * It never talks to the game and never injects input: it is a read-only bridge
 * on the desktop side of the cursor.
 *
 * FIX (2026-11-29): the capture used to be pushed as a hand-built
 * `{ type: 'image', mimeType, data }` block. DSH images must be durable
 * attachment references (`{ type: 'image', attachment }`); the malformed block
 * made every later request throw inside the DeepSeek adapter and fail with the
 * misleading "DeepSeek Messages transport failed" (TRANSPORT) error, poisoning
 * the session permanently. Use the Host attachment service instead, and fall
 * back to a path-only message when image admission is unavailable.
 */

import { readFileSync, statSync, appendFileSync } from "node:fs";
import { basename, join } from "node:path";
import { defineTool } from "@deepseek-ai/dsh-tools";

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

/**
 * Build the follow-up content for one capture.
 *
 * The only accepted image shape in a Session message is a durable attachment
 * reference. The Host attachment service `attachments` exposes
 * `admitPromptContent(parts)`, which admits wire parts
 * (`{ type: 'image', data, mediaType, name }`, base64) and returns the same
 * parts with `{ type: 'image', attachment: <ref> }`.
 *
 * When that service is missing or refuses the image, the message degrades to
 * text plus the screenshot path so the agent can read it with `read_image`.
 */
async function captureContent(ctx, intent, path, data) {
  const text = { type: "text", text: enemyMissingPrompt(intent) };
  const attachments = ctx.get?.("attachments");
  if (attachments !== undefined && typeof attachments.admitPromptContent === "function") {
    try {
      const admitted = await attachments.admitPromptContent([
        text,
        {
          type: "image",
          data,
          mediaType: "image/png",
          name: basename(path) || "region.png",
        },
      ]);
      return admitted;
    } catch (error) {
      debugLog(`image admission failed, falling back to path: ${error?.message ?? error}`);
    }
  }
  return [
    text,
    {
      type: "text",
      text:
        "No image is attached to this message. Read the screenshot from this " +
        `path with the read_image tool: ${path}`,
    },
  ];
}

/** Send one Enemy Missing capture to the most recent live session. */
async function followUpCapture(ctx, config, intent) {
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
  debugLog(`png base64 chars=${data.length}`);

  try {
    const { createUserMessage } = await import("@deepseek-ai/dsh-llm");
    const content = await captureContent(ctx, intent, path, data);
    agent.followup(
      createUserMessage({
        content,
        source: { kind: "user" },
      }),
    );
    debugLog(`followup sent OK blocks=${content.map((block) => block.type).join("+")}`);
    console.log("[lolping-intents] handed Enemy Missing to the DSH session");
  } catch (error) {
    debugLog(`followup failed: ${error?.message ?? error}`);
    console.warn("[lolping-intents] follow-up failed:", error?.message ?? error);
  }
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
          void followUpCapture(ctx, config, intent);
        }
      } catch (error) {
        console.warn("[lolping-intents] watch failed:", error);
      }
    }, 500);
    timer.unref?.();
    return () => clearInterval(timer);
  }
}
