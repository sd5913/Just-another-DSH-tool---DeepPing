/**
 * Client for DeepPing's local read-only bridge.
 *
 * The app writes `%APPDATA%/lolping-desktop/bridge.json` with a port and a
 * per-launch token. All calls go to 127.0.0.1; nothing leaves the machine.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { request } from "node:http";

export function bridgePath(override) {
  if (override) return override;
  const appData = process.env.APPDATA;
  if (appData) return join(appData, "lolping-desktop", "bridge.json");
  return join(process.env.HOME ?? process.env.USERPROFILE ?? ".", "lolping-desktop", "bridge.json");
}

export function readBridgeInfo(path = bridgePath()) {
  if (!existsSync(path)) return undefined;
  try {
    const info = JSON.parse(readFileSync(path, "utf8"));
    if (!info || typeof info.port !== "number" || typeof info.token !== "string") {
      return undefined;
    }
    return info;
  } catch {
    return undefined;
  }
}

export function bridgeRequest(method, route, body, options = {}) {
  const info = options.info ?? readBridgeInfo(options.bridgePath);
  if (!info) {
    return Promise.reject(new Error("DeepPing agent tools are off or the bridge is not running"));
  }
  const payload = body === undefined ? undefined : JSON.stringify(body);
  return new Promise((resolve, reject) => {
    const req = request(
      {
        host: "127.0.0.1",
        port: info.port,
        path: route,
        method,
        timeout: 8000,
        headers: {
          "X-DeepPing-Token": info.token,
          ...(payload === undefined
            ? {}
            : { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(payload) }),
        },
      },
      (res) => {
        const chunks = [];
        res.on("data", (chunk) => chunks.push(chunk));
        res.on("end", () => {
          let value;
          try {
            value = JSON.parse(Buffer.concat(chunks).toString("utf8"));
          } catch {
            reject(new Error(`bridge returned invalid JSON (HTTP ${res.statusCode})`));
            return;
          }
          if (res.statusCode < 200 || res.statusCode >= 300 || value.ok === false) {
            reject(new Error(value.error ? String(value.error) : `bridge HTTP ${res.statusCode}`));
            return;
          }
          resolve(value);
        });
      },
    );
    req.on("timeout", () => req.destroy(new Error("bridge request timed out")));
    req.on("error", reject);
    if (payload !== undefined) req.write(payload);
    req.end();
  });
}

export async function bridgeContext(options = {}) {
  const response = await bridgeRequest("GET", "/v1/context", undefined, options);
  return response.context;
}

export async function bridgeScreenshot(
  contextId,
  dx = 0,
  dy = 0,
  mode = "focus",
  options = {},
) {
  const response = await bridgeRequest(
    "POST",
    "/v1/screenshot",
    { contextId, dx, dy, mode },
    options,
  );
  return response.screenshot;
}

export async function bridgeReply(text, signal = "", options = {}) {
  return bridgeRequest("POST", "/v1/reply", { text, signal }, options);
}
