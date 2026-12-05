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
 *
 * 0.1.3 (2026-11-29): the new-session deliver() path had reintroduced the raw
 * image block; deliver() now uses captureContent() for every target session.
 */

import { readFileSync, statSync, appendFileSync, existsSync, mkdirSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { defineTool } from "@deepseek-ai/dsh-tools";

import {
  enemyMissingPrompt,
  intentsPath,
  newestSessionNotIn,
  pickLatestSession,
  pickMostRecentSession,
  pollNew,
  readArchivedSessionIds,
  readIntents,
  summary,
} from "./lib/intents.js";
import {
  bridgeContext,
  bridgeReply,
  bridgeScreenshot,
  readBridgeInfo,
} from "./lib/bridge.js";

export const name = "lolping-intents";

/** Session id of the last message the user sent (not a DeepPing ping). */
let lastUserSessionId = "";

/** Session that received the most recent wheel-initiated capture. */
let lastPingSessionId = "";

function pingStatePath() {
  return join(dirname(intentsPath()), "plugin-state.json");
}

function readPingState() {
  try {
    const value = JSON.parse(readFileSync(pingStatePath(), "utf8"));
    return String(value?.lastPingSessionId ?? "");
  } catch {
    return "";
  }
}

function rememberPingSession(sessionId) {
  lastPingSessionId = String(sessionId ?? "");
  try {
    const path = pingStatePath();
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, JSON.stringify({ lastPingSessionId }), "utf8");
  } catch (error) {
    debugLog(`state write failed: ${error?.message ?? error}`);
  }
}

/** Text of the first text block in a message, for filtering our own pings. */
function firstText(message) {
  const content = message?.content;
  if (!Array.isArray(content)) return "";
  const block = content.find((item) => item?.type === "text");
  return typeof block?.text === "string" ? block.text : "";
}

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
  const images = [
    {
      type: "image",
      data,
      mediaType: "image/png",
      name: basename(path) || "region.png",
    },
  ];
  const extra = typeof intent?.context_screenshot === "string"
    ? intent.context_screenshot.trim()
    : "";
  if (extra) {
    try {
      images.push({
        type: "image",
        data: readFileSync(extra).toString("base64"),
        mediaType: "image/png",
        name: basename(extra) || "context.png",
      });
    } catch (error) {
      debugLog(`dual-view context read failed: ${error?.message ?? error}`);
    }
  }
  let prompt = enemyMissingPrompt(intent);
  if (images.length > 1) {
    prompt +=
      "\n\nTwo images are attached: image 1 is the area around the cursor " +
      "(detail); image 2 is the wider context (target window or screen). " +
      "Answer about image 1 and use image 2 for orientation.";
  }
  const text = { type: "text", text: prompt };
  const attachments = ctx.get?.("attachments");
  if (attachments !== undefined && typeof attachments.admitPromptContent === "function") {
    try {
      const admitted = await attachments.admitPromptContent([text, ...images]);
      return admitted;
    } catch (error) {
      debugLog(`image admission failed, falling back to path: ${error?.message ?? error}`);
    }
  }
  const paths = [path, ...(images.length > 1 ? [extra] : [])];
  return [
    text,
    {
      type: "text",
      text:
        "No image is attached to this message. Read the screenshot(s) from " +
        `these paths with the read_image tool: ${paths.join(", ")}`,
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
  let data;
  try {
    data = readFileSync(path).toString("base64");
  } catch (error) {
    debugLog(`followup read failed: ${error?.message ?? error}`);
    return;
  }
  const wantedNew = intent.session === "new";
  const initialSessions = ctx.get?.("sessions")?.store;
  const seenIds = new Set(
    initialSessions && typeof initialSessions.keys === "function"
      ? [...initialSessions.keys()]
      : [],
  );
  debugLog(`followup wantedNew=${wantedNew} knownSessions=${seenIds.size}`);
  const deadline = Date.now() + 6000;

  const deliver = async (session) => {
    const sessions = ctx.get?.("sessions");
    const agents = ctx.get?.("agents");
    debugLog(
      `followup: sessions=${Boolean(sessions)} agents=${Boolean(agents)} ` +
        `session=${session?.id ?? "none"} storeSize=${sessions?.store?.size ?? "?"}`,
    );
    if (!sessions || !agents || !session) return false;
    const agent = agents.get?.(session.id);
    debugLog(`agent=${Boolean(agent)}`);
    if (!agent || typeof agent.followup !== "function") return false;
    try {
      const { createUserMessage } = await import("@deepseek-ai/dsh-llm");
      const content = await captureContent(ctx, intent, path, data);
      agent.followup(createUserMessage({ content, source: { kind: "user" } }));
      rememberPingSession(session.id);
      debugLog(
        `followup sent OK blocks=${content.map((block) => block.type).join("+")} session=${session.id}`,
      );
      return true;
    } catch (error) {
      debugLog(`followup failed: ${error?.message ?? error}`);
      return false;
    }
  };

  const currentSession = () => {
    const sessions = ctx.get?.("sessions");
    const preferred = process.env.DSH_SESSION_ID;
    const preferredHit = preferred ? sessions?.store?.get?.(preferred) : undefined;
    const archived = readArchivedSessionIds();
    const recent = pickMostRecentSession(sessions?.store, archived);
    const lastUserHit = lastUserSessionId
      ? sessions?.store?.get?.(lastUserSessionId)
      : undefined;
    debugLog(
      `current-session lastUser=${lastUserSessionId || "none"} ` +
        `lastUserFound=${Boolean(lastUserHit)} ` +
        `preferredFound=${Boolean(preferredHit)} ` +
        `archived=${archived.size} recent=${recent?.id ?? "none"}`,
    );
    if (lastUserHit && !archived.has(lastUserHit.id)) return lastUserHit;
    if (recent) return recent;
    if (preferredHit && !archived.has(preferredHit.id)) return preferredHit;
    return pickLatestSession(sessions?.store);
  };

  if (!wantedNew) {
    const session = currentSession();
    if (!session) {
      debugLog("followup skip: no live session found");
      return;
    }
    rememberPingSession(session.id);
    void deliver(session);
    return;
  }

  // New session: the app sends Ctrl+N to DSH, so wait for the fresh session
  // (created after this intent) before delivering.
  const poll = () => {
    const sessions = ctx.get?.("sessions");
    const fresh = newestSessionNotIn(sessions?.store, seenIds);
    if (fresh) {
      debugLog(`new-session target=${fresh.id}`);
      void deliver(fresh);
      return;
    }
    if (Date.now() < deadline) {
      setTimeout(poll, 250);
      return;
    }
    debugLog("new-session wait timed out; falling back to the current session");
    const fallback = currentSession();
    if (fallback) void deliver(fallback);
  };
  poll();
}

/** Cancel the current turn in the session that last received a wheel ping. */
async function stopLastPingSession(ctx) {
  if (!lastPingSessionId) lastPingSessionId = readPingState();
  const sessions = ctx.get?.("sessions");
  const agents = ctx.get?.("agents");
  const session = lastPingSessionId
    ? sessions?.store?.get?.(lastPingSessionId)
    : undefined;
  const agent = session ? agents?.get?.(session.id) : undefined;
  debugLog(
    `stop: saved=${lastPingSessionId || "none"} found=${Boolean(session)} ` +
      `agent=${Boolean(agent)}`,
  );
  if (!agent || typeof agent.cancel !== "function") {
    debugLog("stop: no live wheel session; nothing to cancel");
    return { stopped: false };
  }
  try {
    // DSH default cancel clears the inbox, so a queued wheel prompt cannot start
    // after the stop.  The session itself is retained: nothing is archived or
    // deleted.
    agent.cancel({ kind: "user" });
    if (typeof agent.whenIdle === "function") {
      await Promise.race([
        agent.whenIdle(),
        new Promise((resolve) => setTimeout(resolve, 3000)),
      ]);
    }
    debugLog(`stop: cancelled session=${session.id}`);
    try {
      await bridgeReply("Stopped. Control returned.", "");
    } catch (error) {
      debugLog(`stop reply failed: ${error?.message ?? error}`);
    }
    return { stopped: true, session: session.id };
  } catch (error) {
    debugLog(`stop failed: ${error?.message ?? error}`);
    return { stopped: false };
  }
}

export function apply(ctx, config = {}) {
  lastPingSessionId = readPingState();
  debugLog(`apply config=${JSON.stringify(config)}`);
  if (typeof ctx.on === "function") {
    ctx.on("agent/inbox/inserted", ({ agent, message } = {}) => {
      try {
        const sessionId = String(agent?.session?.id ?? agent?.id ?? "");
        const kind = String(message?.source?.kind ?? "");
        const text = firstText(message);
        if (text.startsWith("[DeepPing ping:")) {
          return;
        }
        if (kind === "user") {
          lastUserSessionId = sessionId;
          debugLog(`last-user-session=${sessionId || "?"} (event=inserted)`);
        } else {
          debugLog(
            `inbox: kind=${kind || "?"} session=${sessionId || "?"} ` +
              `lastUserSession=${lastUserSessionId || "none"}`,
          );
        }
      } catch (error) {
        debugLog(`inbox listener failed: ${error?.message ?? error}`);
      }
    });
    debugLog("inbox listener installed");
  } else {
    debugLog("inbox listener unavailable: ctx.on missing");
  }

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

  const contextOutput = {
    schema: { type: "object", additionalProperties: true },
    render: (_args, value) => [{ type: "text", text: JSON.stringify(value) }],
  };
  const screenshotOutput = {
    schema: { type: "object", additionalProperties: true },
    render: (_args, value) => {
      const blocks = [
        {
          type: "text",
          text: JSON.stringify({
            contextId: value.contextId,
            path: value.path,
            width: value.width,
            height: value.height,
            point: value.point,
            window: value.window,
            prompt: value.prompt,
            promptSource: value.promptSource,
            note: value.attachment
              ? "A fresh screenshot is attached."
              : `No image attachment: read ${value.path} with the read_image tool.`,
          }),
        },
      ];
      if (value.attachment) blocks.push(value.attachment);
      return blocks;
    },
  };

  ctx.tools.register(
    defineTool({
      name: "deepping_context",
      description:
        "Read the latest DeepPing ping context (label, prompt, window, screenshot, " +
        "age, contextId). Requires Settings -> DSH -> Allow agent tools.",
      parameters: {},
      output: contextOutput,
      async execute() {
        try {
          const context = await bridgeContext();
          return { ok: true, context };
        } catch (error) {
          throw new Error(`DeepPing context unavailable: ${error?.message ?? error}`);
        }
      },
    }),
  );

  ctx.tools.register(
    defineTool({
      name: "deepping_screenshot",
      description:
        "Ask DeepPing for a fresh screenshot around the last ping. dx/dy shift " +
        "the capture point (clamped by the app's offset limit). Returns an image " +
        "attachment when available, otherwise a path.",
      parameters: {
        contextId: {
          type: "string",
          description: "Context id from deepping_context; omit to use the latest ping.",
        },
        mode: {
          type: "string",
          enum: ["focus", "titlebar", "window"],
          description:
            "focus = around the ping (default); titlebar = the whole title bar; " +
            "window = the whole target window. Use titlebar/window when text is cut off.",
        },
        dx: { type: "integer", description: "Horizontal offset in pixels (focus mode)." },
        dy: { type: "integer", description: "Vertical offset in pixels (focus mode)." },
      },
      output: screenshotOutput,
      async execute(args) {
        let contextId = String(args.contextId ?? "").trim();
        if (!contextId) {
          try {
            const context = await bridgeContext();
            contextId = String(context?.contextId ?? "");
          } catch (error) {
            throw new Error(
              `DeepPing has no recent ping context (${error?.message ?? error}); ` +
                "ping once first.",
            );
          }
        }
        if (!contextId) {
          throw new Error("DeepPing has no recent ping context; ping once first.");
        }
        let shot;
        try {
          shot = await bridgeScreenshot(
            contextId,
            Number(args.dx ?? 0),
            Number(args.dy ?? 0),
            String(args.mode ?? "focus"),
          );
        } catch (error) {
          throw new Error(`DeepPing screenshot failed: ${error?.message ?? error}`);
        }
        let attachment;
        try {
          const data = readFileSync(shot.path).toString("base64");
          const attachments = ctx.get?.("attachments");
          if (attachments && typeof attachments.admitPromptContent === "function") {
            const admitted = await attachments.admitPromptContent([
              {
                type: "image",
                data,
                mediaType: "image/png",
                name: basename(shot.path) || "deepping.png",
              },
            ]);
            attachment = admitted.find((block) => block.type === "image");
          }
        } catch (error) {
          debugLog(`screenshot attachment failed: ${error?.message ?? error}`);
        }
        return { ...shot, attachment };
      },
    }),
  );

  ctx.tools.register(
    defineTool({
      name: "deepping_reply",
      description:
        "Show a short reverse-ping card on the DeepPing screen near the last ping. " +
        "Read-only: it never clicks or types. signal can be onmyway, allin, missing " +
        "or empty.",
      parameters: {
        text: { type: "string", required: true, description: "Card text (max 240 chars)." },
        signal: {
          type: "string",
          enum: ["", "onmyway", "allin", "missing"],
          description: "Optional signal icon/title.",
        },
      },
      output: contextOutput,
      async execute(args) {
        const text = String(args.text ?? "").trim();
        if (!text) throw new Error("deepping_reply needs text");
        if (text.length > 240) throw new Error("deepping_reply text is too long");
        try {
          await bridgeReply(text, String(args.signal ?? ""));
          return { ok: true };
        } catch (error) {
          throw new Error(`DeepPing reply failed: ${error?.message ?? error}`);
        }
      },
    }),
  );

  const bridge = readBridgeInfo();
  debugLog(`agent bridge ${bridge ? `port=${bridge.port}` : "not running"}`);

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
          if (intent.action === "stop_session") {
            void stopLastPingSession(ctx);
          } else {
            void followUpCapture(ctx, config, intent);
          }
        }
      } catch (error) {
        console.warn("[lolping-intents] watch failed:", error);
      }
    }, 500);
    timer.unref?.();
    return () => clearInterval(timer);
  }
}
