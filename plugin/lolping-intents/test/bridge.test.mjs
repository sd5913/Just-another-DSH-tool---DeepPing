import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import assert from "node:assert/strict";

import {
  bridgeContext,
  bridgeReply,
  bridgeRequest,
  bridgeScreenshot,
  readBridgeInfo,
} from "../lib/bridge.js";

function fixture() {
  const dir = mkdtempSync(join(tmpdir(), "deepping-bridge-"));
  const path = join(dir, "bridge.json");
  return { dir, path, cleanup: () => rmSync(dir, { recursive: true, force: true }) };
}

async function fakeBridge(handler) {
  const server = createServer(handler);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return { server, port: server.address().port };
}

test("readBridgeInfo rejects missing or malformed files", () => {
  const { path, cleanup } = fixture();
  assert.equal(readBridgeInfo(path), undefined);
  writeFileSync(path, "not json");
  assert.equal(readBridgeInfo(path), undefined);
  writeFileSync(path, JSON.stringify({ port: "x", token: 1 }));
  assert.equal(readBridgeInfo(path), undefined);
  cleanup();
});

test("bridge tools call the loopback endpoints with the token", async () => {
  const { dir, path, cleanup } = fixture();
  const seen = [];
  const fake = await fakeBridge((req, res) => {
    seen.push({ url: req.url, method: req.method, token: req.headers["x-deepping-token"] });
    res.setHeader("Content-Type", "application/json");
    if (req.url === "/v1/context") {
      res.end(JSON.stringify({ ok: true, context: { contextId: "ctx1", label: "Enemy Missing" } }));
      return;
    }
    if (req.url === "/v1/screenshot") {
      res.end(JSON.stringify({ ok: true, screenshot: { contextId: "ctx1", path: "shot.png" } }));
      return;
    }
    res.end(JSON.stringify({ ok: true }));
  });
  writeFileSync(path, JSON.stringify({ port: fake.port, token: "secret" }));
  try {
    const context = await bridgeContext({ bridgePath: path });
    assert.equal(context.contextId, "ctx1");
    const shot = await bridgeScreenshot("ctx1", 10, -5, "focus", { bridgePath: path });
    assert.equal(shot.path, "shot.png");
    await bridgeReply("hello", "onmyway", { bridgePath: path });
    assert.equal(seen[0].token, "secret");
  } finally {
    await new Promise((resolve) => fake.server.close(resolve));
    cleanup();
  }
});

test("a bridge error becomes a readable rejection", async () => {
  const { dir, path, cleanup } = fixture();
  const fake = await fakeBridge((_req, res) => {
    res.statusCode = 409;
    res.end(JSON.stringify({ ok: false, error: "no recent ping context" }));
  });
  writeFileSync(path, JSON.stringify({ port: fake.port, token: "secret" }));
  try {
    await assert.rejects(
      () => bridgeContext({ bridgePath: path }),
      /no recent ping context/,
    );
  } finally {
    await new Promise((resolve) => fake.server.close(resolve));
    cleanup();
  }
});

test("missing bridge file is explained", async () => {
  const { path, cleanup } = fixture();
  await assert.rejects(
    () => bridgeRequest("GET", "/v1/context", undefined, { bridgePath: path }),
    /agent tools are off/,
  );
  cleanup();
});
