# DSH bundle: lolping-intents

**Status:** skeleton (v0.1.0), first working version delivered with lolping v0.4.0.
**Location:** `plugin/lolping-intents/`.

## Why

lolping is a desktop ping wheel. In DSH mode, slices with an injected action
write one JSON line to `%APPDATA%\lolping-desktop\intents.jsonl` (plus a PNG for
`capture_region`). This bundle is the DSH side of that bridge: it lets the agent
read those intents and act on the captured region.

The boundary is deliberate:

- lolping never talks to the game and never injects input;
- the bundle is read-only: it watches/reads a file and registers one tool;
- either side can crash without taking the other down.

```
lolping (PyQt5)                         DSH (Harness profile)
  commit slice                              lolping-intents bundle
    -> hide overlay, wait                     - tool: lolping_intents
    -> grab 640x360 PNG                       - watcher: logs new lines
    -> append intents.jsonl  ------------->   - agent reads screenshot
```

## Package layout

| File | Purpose |
| --- | --- |
| `package.json` | bundle manifest: `type: module`, `exports` (`.`, locale, icon), `files`, `dsh.bundle.patch` |
| `cordis.patch.yml` | inserts the `lolping-intents` Host row with `config: {watch: true}` |
| `index.js` | `export const name`, `inject = ['tools']`, `apply(ctx, config)`; registers `lolping_intents`, optional watcher |
| `lib/intents.js` | pure Node helpers: `intentsPath`, `parseIntents`, `readIntents`, `pollNew`, `summary` |
| `locale/en.json`, `locale/zh.json` | Plugin Manager title/description |
| `icon.svg` | original ring+crosshair icon |
| `test/intents.test.mjs` | Node tests for the log helpers |

## Tool contract

`lolping_intents({limit})` returns:

```json
{
  "path": "C:/Users/x/AppData/Roaming/lolping-desktop/intents.jsonl",
  "count": 1,
  "intents": [
    {
      "ts": "2026-11-25T16:20:29.956+08:00",
      "sector": 4,
      "name": "Enemy Missing",
      "action": "capture_region",
      "x": 826, "y": 237,
      "region": [506, 57, 640, 360],
      "screenshot": "C:/Users/x/AppData/Roaming/lolping-desktop/regions/region-*.png",
      "text": "", "score": 0, "mode": "image"
    }
  ]
}
```

The screenshot path is what the agent needs for vision; the tool itself does not
read pixels, so the model's own image tools stay in charge.

## Install

Install this package from a **tarball**, not from its directory. A directory
install becomes a link/junction, and a linked package cannot resolve the
packages shipped with DSH (`@deepseek-ai/dsh-tools`, `@deepseek-ai/dsh-llm`):
the plugin then fails with `ERR_MODULE_NOT_FOUND` before `apply` runs, and no
tool or watcher is registered even though the row is visible.

```powershell
# from the repository root
node <dsh-runtime>\pnpm\bin\pnpm.cjs pack --pack-destination .\dist-plugin
dsh plugin --profile desktop add .\dist-plugin\lolping-intents-0.1.0.tgz
```

Then restart DSH. After changing the plugin source, re-pack and re-install the
same way. Do not hand-edit the profile's `package.json` / `cordis.patch.yml`.
After installation the row appears as **LoLPing intents**.

The bundle installer (`plugin_manager` / Settings → Plugins) can also be used
with the packed `.tgz`.

## Dual View

Settings -> DSH -> **Dual View** adds a second image to the follow-up:

| Mode | Behaviour |
| --- | --- |
| Off (default) | only the 640x360 focus crop |
| Auto | add the target window/screen only when the focus crop is near-blank (low luminance variance) |
| Always | always add the target window, or the current screen when there is no window |

The second image is downscaled to a 1280 px long edge, skipped when it would be
almost identical to the focus crop, and sent in the same user message after the
detail image. The prompt labels the order ("image 1 = detail, image 2 = context").
The wheel's auxiliary frame shows `DUAL VIEW: AUTO/ALWAYS` next to the target
window outline.

## Agent tools bridge (plugin 0.1.9)

Enable **Settings -> DSH -> Allow agent tools** (default off). DeepPing then starts
a loopback HTTP bridge on `127.0.0.1` and writes `bridge.json` (port, random token,
pid) under `%APPDATA%\lolping-desktop\`. The bridge is read-only:

| Tool | Behaviour |
| --- | --- |
| `deepping_context` | Returns the latest ping: label, prompt, window, screenshot path, age, `contextId`. Context expires after 30 s or on the next ping. |
| `deepping_screenshot` | Fresh capture. `mode=focus` (default) uses 640x360 around the ping with `dx`/`dy` clamped to the 0-400 px offset limit; `mode=titlebar` captures the target window's title bar; `mode=window` captures the whole target window (clamped to its screen). No OCR/UIA needed for the two window modes. |
| `deepping_reply` | Shows a 6 s reverse-ping card near the ping (max 240 characters, rate-limited). Click dismisses it; it never steals focus. |

The wheel's auxiliary frame also draws the target window (dashed outline plus its
full title text when available), so a title that is wider than the 640x360 crop is
visible before release; `mode=titlebar`/`window` can then recapture it without OCR.
Safety: token required on every call, browser Origins are rejected, no desktop
input is offered, and the offset limit is a user setting. Turning the setting off
stops the bridge and removes `bridge.json`; old plugin versions keep working with
the one-shot follow-up.

## Custom follow-up prompt

DeepPing resolves the prompt and writes the final text into `intent.prompt`.
The optional bundle (0.1.8+) sends that field verbatim, so custom prompts need
neither a plugin reinstall nor a DSH config edit.

- **Default prompt**: Settings -> DSH follow-up prompt. `{label}` is the ping
  name; `{window}` is the optional one-line window context. **Reset prompt**
  restores the built-in text; blank also falls back to it.
- **Per-sector overrides**: Settings -> Per-sector prompts -> Edit. A blank
  override falls back to the default; the dialog's **Use default** clears it.
- **Window context**: Off by default. `App` sends the process name, `App + title`
  adds the window title, and `Full` (advanced) also records bounds and the window
  id. Titles can contain file names or URLs, so enabling them is a conscious
  choice. If the template lacks `{window}`, the app appends one `Window: ...`
  line when context is enabled; with Off, the placeholder becomes empty.
- Resolution order: sector override -> default prompt -> built-in. The intent's
  `prompt_source` field records which one was used for debugging.

## Without DSH

DeepPing runs fully without DeepSeek Harness:

- every sector stays selectable; no capture or intent file is created;
- the optional bundle is not announced and no DSH window is touched;
- if DSH mode is on in the config, DeepPing shows a single tray notice per
  version saying DSH mode is inactive and the normal wheel is kept;
- Settings shows `DeepSeek Harness not detected` next to the DSH mode toggle.

Nothing in this document is required to use the wheel. The steps below only
apply once DSH is installed.

## Verify

1. Plugin row shows the title/icon above;
2. Ask the agent: *"read my latest LoLPing intents"* → it calls
   `lolping_intents` and returns the JSONL entries;
3. In lolping: DSH mode → commit **Enemy Missing** → ask again: the new
   `capture_region` record and its PNG path are present;
4. Watcher: with `watch: true`, new commits log
   `[lolping-intents] Enemy Missing · capture_region · score 0` in the Host log.

## Auto-followup (Enemy Missing)

With `autoFollowup: true` the plugin watches for new `capture_region` intents and
sends the screenshot to the most recently created live DSH session:

- it injects the `sessions` and `agents` services, reads `ctx.sessions.store`,
  picks the newest session header, and resolves its agent with `ctx.agents.get`;
- it admits the PNG through the Host attachment service
  (`attachments.admitPromptContent`) and sends `{ type: "image", attachment }`;
  if the service is unavailable it falls back to text plus the screenshot path
  (a raw base64 image block is never sent: the session would permanently fail);
- it calls `agent.followup`, which wakes the agent;
- intents already in the log before the plugin loads are skipped, so restarting
  DSH does not replay old pings;
- Enemy Missing intents also carry `session: "new" | "current"` from the two
  choice boxes. `current` targets the current session (falling back to the newest live one);
  `new` snapshots the live session ids, then waits up to 6 s for an id that was
  not in the snapshot (the app sends Ctrl+N to DSH to open it); this avoids the
  timestamp race that made the previous version time out and fall back.

This is a heuristic: the "active" session is the newest live one, not necessarily
the chat tab in front. Replies stay in the DSH session; there is no result
write-back to lolping yet. Set `autoFollowup: false` to keep the tool read-only.

## Config

| Key | Default | Meaning |
| --- | --- | --- |
| `intentsPath` | `%APPDATA%\lolping-desktop\intents.jsonl` | override for tests or a custom app-data dir |
| `watch` | `true` | tail the log and log new intents (stays quiet when the file is absent) |
| `autoFollowup` | `true` | hand new Enemy Missing captures to the newest live DSH session |

## Development

```powershell
# Node >= 20; DSH ships one under resources/runtime
node plugin/lolping-intents/test/intents.test.mjs
```

Python-side static checks: `tests/test_dsh_plugin.py` (manifest, patch, locale,
icon, `node --check` when Node is available).

## Limits and next steps

- **No automatic agent turn**: the watcher only logs. Next step: on a
  `capture_region` intent, call `agent.followup(createUserMessage(...))` with
  the screenshot so DSH reacts without being asked.
- **No result write-back**: intents are one-way. Add `results.jsonl` so lolping
  can show "DSH handled it".
- `window_title` is still empty in intents; region size is fixed 640×360
  (decide 320×180).
- Multi-user collaboration remains future work; the file bridge is
  single-machine by design.

## Install through DeepPing-Setup

`DeepPing-Setup-<version>.exe` contains the app and this plugin tarball. On a
machine with DeepSeek Harness it installs the bundle automatically and copies
the tarball to `%USERPROFILE%\.dsh\plugin-packages` so the profile dependency
survives an app uninstall. Restart DSH afterwards. The manual tarball +
`install_dsh_plugin.ps1` route remains for advanced/portable setups.
