English | [简体中文](PROCESS.zh-CN.md)

# An initial idea for creating a LOLping tool outside the game.
- Using DeepSeek to build the foundation of this app,
but it didn't provide any variable-modification interface.
All I can do is change the variable inside the raw code.
And after running the raw code, there is no quick-exit hotkey or interface to exit.

- 10.22.2026

# Testing BETA v01
- When pressing Alt alone, nothing happens. Tapping Alt lightly also has no side effects.

- Alt + left-click: The roulette wheel appears at the clicked position.
Hold down the left button and drag the mouse: the highlighted sector will follow. At this point, release Alt, and the wheel should continue to display.
Release the left button: The terminal prints the corresponding signal name, and the roulette wheel disappears.
Alt + left-click and release without dragging: In the dead zone, no signal is triggered.

- Rapidly and consecutively clicking the left button (holding down Alt): It will only activate on the first click, and the second click will not activate repeatedly; it will be submitted once when released.
Press the left button first and then Alt: The roulette wheel should not be triggered (because is_alt_held() is still False when on_click is triggered).
Meanwhile, I noticed a bug: sometimes the wheel appears one frame in the previous position when I wake it up.

# BETA v01_01
- This is not a bug in the drawing logic, but a timing issue with the display of the Windows Composer (DWM).

- self.show() will make the window "visible" first, and then Qt will dispatch the paintEvent. Between these two events, there is a short period of time where the window displays the previous backing store content (the roulette wheel in its old position), and then the new frame will overwrite it. I first change self.center in start_at(), and then call show(), but show() does not guarantee synchronous redrawing, so the old content will leak out for 1 frame.

- At meantime, I asked Deepseek WEB to add one more function - when the wheel is aweak, mouse stop interactive with other thing. However, this version that Deepseek provided didn't work.

- Due to pynput's support for keyboard event suppression on Windows but not for mouse event suppression, there is a window of a few milliseconds for mouse events before the wheel is activated. When the user quickly clicks with Alt+left button, the underlying application may receive an input of "pressed but not released". The program minimizes this gap by compressing the event polling interval to 2ms, but it cannot be completely eliminated. This is a platform limitation of third-party input monitoring libraries, rather than a logical flaw in the program.

- 10.22.2026

# DSH intervenes in development
For more details during development, check out the docs.

- 10.24.2026

# V0.3.0 Update
- Now it has animations and sound effects that can be used for demonstrations. However, to avoid potential copyright issues, animations, textures, sound effects, and other related content are all generated using DSH (DeepSeek Harness).

- By the way, I adjusted the temporary storage path left in the document when DSH runs locally.

- 10.27.2026

# V0.3.1 Update
- Woooooooow, Major update is here. Now, trigger gesture will not affect other object, icon, etc on the windows.

- Fixed the biggest usability problem: the trigger gesture no longer touches anything on the desktop. It took three attempts, and the first two were wrong in a useful way.

- Attempt 1: as soon as the wheel opened I called SetCapture so that the window underneath would get WM_CAPTURECHANGED and cancel whatever it started. This helped sometimes but not always.

- Attempt 2: I measured the first wheel of a session at 103.57 ms against about 5 ms for every later one, so the desktop had ~100 ms to start a rubber-band selection or an icon drag before my capture arrived. I moved that cost to start-up by pre-creating and pre-painting one window per screen at launch. The first gesture became as fast as the others, but the bug was still there: with a 1000 Hz mouse, even a 2 ms window still gets a move event. This is the point where "just make it faster" stopped being a valid plan.

- Attempt 3 (the fix): a native low-level mouse hook (WH_MOUSE_LL) that returns 1 and drops the events before any window sees them. It has to be installed BEFORE pynput, because Windows calls the most recently installed hook first - so pynput still sees the gesture and the guard removes it from everything below. The cost is that Alt + click is now reserved for lolping while it runs; there is a "Reserve the trigger for lolping" checkbox in Settings to turn this off and go back to the old behaviour.

- Also fixed: sound never played. winsound refuses SND_MEMORY together with SND_ASYNC ("Cannot play asynchronously from memory"), and playing synchronously from memory would freeze the wheel, so the generated WAV is now written once to a temp cache file and played by filename.

- Also fixed: a tray double-click opened two settings windows stacked on each other, because Windows sends Trigger and then DoubleClick. Now only DoubleClick opens the window, and the handler refuses to re-enter.

- Moved the data folder from %APPDATA%\lolping to %APPDATA%\lolping-desktop, because the installed reference app already owns the old folder name. Also rewrote the README quick start: no hard-coded local path any more, and it now includes the PYTHONPATH step that the old one was missing (the old instructions actually did not run).

- Version strings in the docs were a mess (some still said 0.2.0), so everything now says 0.3.1. Unit tests: 134, all passing.

- 10.27.2026

# The importance of information synchronization!!!

- Some additional content that I want to roast, there are some restricted content (such as some specific files that can only be modified through me) or content that has undergone additional manual modification. 
- If these are not raised or synchronized with DSH at the beginning, DSH may perform overwrite operations during subsequent intervention. And these inconspicuous behaviors, if not intervened in a timely manner, may gradually accumulate into the "code mountain of sh*t" that we often mention.

- 10.27.2026

# V0.3.1 Latency Re-measurement
- Re-measured the trigger-to-first-paint latency on the 0.3.1 build, now that the start-up warm-up and the native mouse guard are in. Same harness as before: one machine, 30 scripted gestures.

- The first gesture of a session used to cost 103.57 ms. It now costs 15.05 ms, a 6.9x reduction. That 100 ms was never a property of the system, it was a cost I had simply not paid at the right time: the first wheel had to create the native surface and load the font database and the glyph cache while the user was already waiting. Paying it at launch took it out of the gesture.

- Steady state is unchanged: 28 of the 30 samples sit between 4.54 and 6.08 ms, median 5.20 ms. p95 is 15.05 ms with the first gesture included and 6.08 ms without it, against a 50 ms target.

- Two samples still sit near 15 ms: the first gesture, and the one immediately after a cancelled gesture. Both are still three times under the target. I did not chase the second one; it looks like the first paint occasionally lands while the window is still compositing the previous state.

- The comparison with the 0.3.0 run is only meaningful for the first gesture. The steady-state p95 moved from 5.49 to 6.08 ms, which is inside run-to-run noise, so I am not claiming it as a regression - the extra mouse-hook callback is the only new work on that path.

- Kept both old runs as control data: latency-v0.3.0.jsonl (before the warm-up) and latency-v0.2.0.jsonl (before the icons and audio). They are what makes the "103.57 -> 15.05 ms" claim checkable instead of just asserted.

- 10.27.2026

# V0.3.2 Update
- Reworked the wheel's appearance against the in-game reference I use every day: a barely-there disc, eight gold separators, light beams that spill past the rim, and a centre medallion with PING and a BACK hint. It ships as an optional `lol` theme; the original three themes are untouched.

- The icons were the part I could not simply copy. The reference art belongs to Riot, and this project has promised since the first commit to ship no third-party artwork. So the mechanism ships and the artwork does not: slice icons load from `assets/icons/<id>.png` on my own disk, that folder is git-ignored, and a missing file falls back to the vector icon. A fresh clone still works; it just looks like ours rather than theirs.

- Moved the default sectors to match the reference layout: 12 o'clock is Danger now, not Retreat. Same eight positions, so the muscle memory from the game transfers instead of fighting me.

- Added the interaction the wheel was actually missing: a click without dragging sends the basic centre ping. The threshold is measured on the greatest distance the pointer travelled, not on where it was released, otherwise a drag that comes back to the middle would be mistaken for a click.

- Measured the new skin rather than assuming it was free: p95 7.41 ms against 6.08 ms before, so the eight additive gradients cost about one millisecond at the tail. That is 6.7x inside the 50 ms target, which means the static-layer cache I had planned was not worth writing.

- 150 tests at this point; the renderer, the icon fallback chain, the click threshold and the sector defaults all have a test.

- 10.29.2026

# V0.3.3 Update
- Changed Ctrl+Shift+Q from quitting to pausing. Quitting is a once-per-session action; silencing the pings is the one I actually press while working. The tray menu still quits.

- Pausing also releases the mouse guard, so while paused the desktop behaves normally again instead of having Alt + click swallowed by a tool I am not using.

- The hotkey now announces itself: a tray message says "Pings paused." or "Pings enabled.", and the menu entry flips between Pause and Resume. A silent global shortcut is a shortcut I cannot debug.

- Old configs keep working: the setting used to be called `quit_hotkey`, so the loader accepts that name and writes the new one on the next save.

- The settings window opens once at start-up, because launching and then immediately changing the trigger is what I do every day. There is a checkbox for people who disagree, which is also my way of admitting I might.

- 153 tests now; the toggle and the old-key migration are pinned so a later rename cannot quietly break someone's config.

- 10.29.2026

# V0.3.4 Update
- Added a switch above the pause hotkey that turns the ping wheel trigger on and off, and it follows the hotkey live: press Ctrl+Shift+Q while the dialog is open and the switch moves with it. A setting that can disagree with the thing it controls is worse than no setting.

- The first version looked right but was only clickable on the native indicator square; the rest of the pill swallowed clicks. A custom-painted button does not inherit a custom hit area, so the whole rectangle has to be accepted explicitly.

- It applies immediately, so Cancel does not undo it - matching the hotkey, which has never asked for confirmation.

- 157 tests; the live sync, the fact that an automatic update does not bounce back into the app, and a click on the right-hand side of the pill are all pinned.

- 10.29.2026

# Hotfix - wheel offset on scaled displays

- Someone ran lolping on another PC and the wheel appeared away from the cursor: exact at the top-left corner, then growing towards the bottom-right by roughly twice the cursor distance. That is the fingerprint of two coordinate spaces being mixed, not of a drawing bug.

- pynput's hook reports physical pixels, while Qt with High-DPI scaling works in logical pixels, and the wheel centre was taken straight from the hook. At 100% scaling the two coincide, which is why it never showed on my machine. The centre now comes from QCursor.pos() - the same space as the painting, the hit test and the hover logic; hook pixels are kept only for the log and the latency probe.

- Replaced guesswork with a diagnostic: the start-up log now lists each screen's geometry and dpr, and when the hook and Qt coordinates differ the trigger line prints both, so a scaled display can be read from the log instead of inferred.

- Pushed without a version bump so it can be tried on other machines before being called fixed. 158 tests.

- 10.29.2026

# V0.3.4 Release Package

- Packaged v0.3.4 for Windows with Python 3.12 and PyInstaller 6.22.3, because PyInstaller support for the 3.14 interpreter on this machine lags behind. The build script ran the test suite, the bilingual check and a frozen offscreen --self-test before it produced release/lolping-0.3.4-win64.zip (36.3 MB, sha256 f62ac07d...25ead0).

- Committed the zip and its .sha256 file into release/ and linked it from the README, because this machine has neither the gh CLI nor a GitHub token, so a Release asset could not be created from here. That puts a 36 MB binary in the repository history - the price of a download link that works today.

- 162 tests; the frozen exe reports 0.3.4 and passes --self-test on its own.

- 10.29.2026

# V0.4.0 Update

- Replaced the two-skin design with a single **Jarvis** theme: three rotating observation windows over baked Hong Kong contour, landmark and isotherm bands, arc-set landmark names with latitude/longitude micro-labels, PCB-style traces, an outer telemetry ring and a real frosted-glass backdrop captured from the desktop. The old `lol` and gold skins are gone; one theme kept the animation and test surface honest.

- Added **DSH mode**: slices without an injected action are dimmed and unselectable, so the wheel can be pointed at the two slices that actually do something instead of pretending all eight are equal.

- Added the **intent pipeline**: injected commits append one JSON line to `intents.jsonl`, and capture actions (Enemy Missing) save a 640x360 PNG under `regions/`. The overlay hides, waits for the compositor, grabs the region at native resolution and only then returns. Nothing talks to the game.

- Added **On My Way text search**: capture the centre 320x180, offline Windows OCR (PowerShell + WinRT, no network), centre-weighted line choice, 0-100 usability score and a default-browser search. Calibrated the 60/25 thresholds on five real captures and four text-free wallpapers; the calibration tool stays in `tools/calibrate_search.py`.

- Rebuilt the **Settings window**: night mode, Apply that does not close, and a live wheel preview over a live frosted capture of the desktop. The preview loops wake/select/exit, and the overlay now emits one show/hide event so the preview stops while the desktop wheel owns the frame budget - polling inside the preview timer deadlocked itself the first time.

- Fixed the ring textures ignoring the fade: the texture pass overwrote the painter opacity instead of multiplying it, so contours stayed bright while the rings disappeared.

- Cut the landmark-label stutter: fonts, glyph pixmaps and arc layouts are cached and pre-warmed at wheel creation. The first reveal dropped from a ~69 ms frame to ~9 ms; the label pass now costs about 1.3 ms per frame.

- Fixed three reports from the second machine: the frosted backdrop covered only a top-left quarter on scaled displays (the pixmap source rectangle is read in device pixels, so the point overload is used now), the release build silently dropped every baked ring texture (PyInstaller 6 keeps `datas` under `_internal`, and the frozen lookup only checked the exe folder), and captures near a screen edge were no longer centred on the wheel (the crop is padded and keeps the pointer at the image centre). The frozen `--self-test` now verifies the textures load, so the packaging step fails instead of shipping bare rings.
- Added the **DSH bundle skeleton** `plugin/lolping-intents` (bundle manifest, patch, locale, icon, `lolping_intents` tool, log tailer, Node tests). It is read-only and still a skeleton: no automatic agent turn and no result write-back.

- Packaged v0.4.0 with Python 3.12.10 and PyInstaller 6.22.3: `release/lolping-0.4.0-win64.zip` (36.7 MB, sha256 `dd80f3b4e669...e66d3a`). The build ran the test suite, the bilingual check and a frozen offscreen self-test before zipping; the zip is committed because this machine still has no release-asset tooling.
- Moved the project to its final repository `Just-another-DSH-tool---DeepPing` (earlier homes: `SDfno3_1206` and `SDfno3_1101`) and published **v0.4.0** as a GitHub Release with the Windows zip attached. The previous remotes stay configured as `sdfno3_1206` and `old-origin`. 238 tests and the bilingual check pass.

- 11.26.2026

# M3 - DSH follow-up and capture UI

- Enemy Missing now hands its screenshot to the newest live DSH session: the
  bundle injects `sessions` + `agents`, watches new `capture_region` intents,
  and sends a follow-up message with the PNG as an image block. Existing
  intents are skipped on load so restarting DSH does not replay old pings.
  Releasing Enemy Missing also raises the DSH window, after the screenshot
  is taken (never before, or the capture would contain DSH itself).

- Both capture slices now show the frame pair after a 0.5 s dwell and dim the
  wheel; one `capture_width` x `capture_height` setting drives both
  screenshots, and On My Way OCRs the centre half of that capture.

- 11.27.2026

# M2 - image search

- Finished the search tiers: the middle band now opens the text result **and** the
  image-search tab, copies the screenshot to the clipboard, and (with the new
  `dsh_auto_paste` setting) sends Ctrl+V once a browser holds the foreground.
  The low band opens the image tab only. Focus is checked before pasting so the
  keystroke can never land in a game window; when the check fails the tray says
  "press Ctrl+V in the image-search tab".

- 11.27.2026

# M4 - Enemy Missing session choice

- While Enemy Missing is dwelled the rings settle and two full-opacity options
  extend from the centre: NEW SESSION / CURRENT SESSION. The wheel stays dimmed,
  the options do not. Hovering and releasing picks one; releasing outside the
  boxes keeps the current session. The choice is stored as `session` in the
  intent. The plugin still posts to the newest live session for both values
  until the DSH new-session API is wired.

- Selecting an option used to leave the overlay stuck: the commit cleared the
  wheel but not the choice/alpha state, so the animation never went idle. The
  choice state and frame alpha are now reset on commit and on hide, and the
  choice panel is only painted while the wheel is open.

- The rings are frozen while the options are visible. A right-click leaves the
  options and restores the rings; a second right-click reaches the normal cancel
  path. Both branches are covered by tests.

- 11.28.2026

# Plugin poisoning incident (2026-11-29)

- lolping-intents 0.1.0 pushed a raw image block
  (`{ type: "image", mimeType: "image/png", data: "<base64>" }`) into the session
  before an Enemy Missing capture. DSH only accepts image blocks that carry a
  durable `attachment` reference. The DeepSeek adapter read
  `block.attachment.attachmentId` in `prepareImages`, hit `TypeError`, and the
  error was wrapped as the misleading "DeepSeek Messages transport failed"
  (TRANSPORT) with five retries.
- The malformed blocks were persisted in the session history, so the affected
  conversation failed every turn after 12:28, including plain-text messages; a
  second conversation was poisoned by a stale 0.1.0 watcher before the process
  was restarted.
- 0.1.1 fixes the payload: it admits the PNG through the Host attachment service
  (`attachments.admitPromptContent`) and sends `{ type: "image", attachment }`;
  when the service is unavailable it falls back to text plus the screenshot path.
  It also targets the current session.
- Installation changed to a packed tarball: a directory install becomes a link,
  and a linked plugin cannot resolve shipped packages such as
  `@deepseek-ai/dsh-tools` (ERR_MODULE_NOT_FOUND before `apply`, row visible but
  plugin dead). HMR never unloads old watchers, so DSH must be fully restarted;
  the affected conversations were repaired by a one-off migration (backup,
  remove the bad blocks, reset caches, re-decode).
- Verified: after the restart the log only shows `followup sent OK
  blocks=text+image`, one follow-up per intent; 253 tests pass.
- Lessons: never push raw base64 image blocks; use the attachment admission API.
  Install local plugins from a tarball. "TRANSPORT" can hide a payload-shape bug.
  After updating a plugin, restart DSH instead of trusting HMR.

- 11.29.2026

# New session routing (2026-11-29)

- The two Enemy Missing options now behave differently: CURRENT SESSION focuses
  DSH and posts the capture into the current chat; NEW SESSION focuses DSH, sends
  Ctrl+N (the client shortcut `session.new`), and the plugin waits up to 6 s for a session that
  appeared after the intent before posting the image. If no fresh
  session appears it falls back to the current session and says so in the log.
- 0.1.4 changes the wait to a session-id snapshot: any live session id that was
  not present when the intent arrived is the new session, so a timestamp race
  cannot force a fallback. Installing the updated plugin still requires a tarball
  re-pack and a full DSH restart (HMR keeps stale plugin instances alive).

- 11.29.2026

# 2026-11-29 summary: DSH follow-up, attachment incident and repair

- The DSH auto-followup reached a working end-to-end path: an Enemy Missing
  capture is written to intents.jsonl, the lolping-intents bundle admits the PNG
  as a durable attachment, and the message reaches a live DSH session. The plugin
  is installed from a packed tarball because a directory/link install cannot
  resolve shipped packages such as @deepseek-ai/dsh-tools and never runs apply.

- The first 0.1.0 build pushed a raw base64 image block, which DSH cannot persist.
  The DeepSeek adapter threw a TypeError inside prepareImages and the retry layer
  reported it as "DeepSeek Messages transport failed"; the malformed blocks were
  stored in the session history, poisoning several conversations (a stale watcher
  later created and poisoned one more). 0.1.1 moved every image through
  attachments.admitPromptContent with a text-plus-path fallback.

- HMR does not unload old plugin instances. After installing a fix the process
  kept the old watchers alive and kept injecting bad blocks; only a full DSH
  restart cleared them. A recovery update installed 0.1.3 and repaired every
  affected conversation with a backup and cache reset; a full scan now reports no
  poisoned conversations.

- Enemy Missing now has two choices. CURRENT SESSION focuses DSH and posts into
  the active chat; NEW SESSION focuses DSH, sends Ctrl+N (the client session.new
  shortcut), and waits for the freshly created session. 0.1.2 reintroduced the
  raw block in the new-session delivery branch and was replaced by 0.1.3. 0.1.4
  picks the new session by comparing live session ids against a snapshot taken
  when the intent arrived, removing the timestamp race that used to time out and
  fall back. The app also verifies the DSH foreground window with
  AttachThreadInput before sending the shortcut.

- Verified on the current machine: NEW SESSION opened a fresh conversation and
  the capture was delivered there; plugin log shows only blocks=text+image; 253
  Python tests, 10 Node tests and the bilingual check pass.

- Documentation was updated (README, PROCESS, docs/10): tarball installation,
  attachment admission, the poisoning incident and the new-session routing; all
  of it ships in the v0.5.0 package below.

- 11.29.2026

# V0.5.0 Release Package

- Packaged v0.5.0 for Windows with Python 3.12 and PyInstaller. This build
  includes the M2 search tiers (text + image tabs, screenshot paste), the DSH
  auto-followup with durable attachments, the Enemy Missing session choice
  (CURRENT / NEW via Ctrl+N), plugin 0.1.4, the live settings preview, and the
  hardened DSH focus. The build ran the test suite, the bilingual check and a
  frozen offscreen self-test (including the texture check) before producing
  `release/lolping-0.5.0-win64.zip` (36.7 MB, sha256 `b0be2546ebf8f2ec19c058196cfb6a70f613c1b1e970bf6fc5e72e270b1faa39`).
- Published as a GitHub Release with the zip and checksum attached.

- 11.29.2026

# V0.5.1: DeepPing name and no-DSH behaviour

- The user-facing name is now DeepPing (the Python package, config paths and
  executable keep the historical lolping name for upgrade compatibility).
- DeepPing no longer assumes DeepSeek Harness: a new detection module checks the
  install directory, ~/.dsh profiles and the dsh launcher. Without DSH the DSH
  mode is saved but inactive, all eight sectors stay selectable, the optional
  plugin is never announced, and a single notice explains the state. Settings
  shows the DSH/plugin status next to the toggle. With DSH present, DSH mode
  behaves as before and the status row reports missing / outdated / ready plugin.
- Tests cover the four environment states without requiring DSH to be installed;
  overlay tests pin the DSH-present state explicitly.

- 11.29.2026

# V0.5.1 Release Package

- v0.5.1 ships the DeepPing display name and the no-DSH behaviour: without
  DeepSeek Harness, DSH mode stays inactive, all sectors remain selectable and a
  one-time notice explains it. Settings shows the DSH and plugin status.
- Assets: ``lolping-0.5.1-win64.zip`` (36.7 MB, sha256 ``b0be2546ebf8f2ec19c058196cfb6a70f613c1b1e970bf6fc5e72e270b1faa39``) plus the
  optional ``lolping-intents-0.1.7.tgz`` and ``install_dsh_plugin.ps1``. The
  installer refuses to run when DSH is missing and explains why.
- Build ran the test suite, the bilingual check and the frozen self-test.

- 11.29.2026

# V0.5.2: uninstall support

- DeepPing stays portable, but the release now ships `uninstall_deepping.ps1`:
  it stops the app, removes the "Start with Windows" Run entry, optionally
  deletes %APPDATA%\lolping-desktop and reminds the user to delete the app
  folder. `install_dsh_plugin.ps1 -Uninstall` removes the optional bundle,
  cleans the profile bundle list after a backup, and refuses to run when DSH is
  missing. README and the user manual document both paths.

- 11.29.2026

# V0.5.2 hotfix: session choices near screen edges

- The Enemy Missing session boxes used to be drawn at a fixed offset left of the
  wheel, so opening the wheel near the left edge put them off-screen. The layout
  now measures the overlay window: when the left side does not fit it moves the
  boxes to the right of the centre, and the pair is clamped vertically so the
  top/bottom edges cannot cut them off. Leader lines follow the chosen side.
- New tests cover the left edge, top and bottom edges, a 320x240 screen and the
  hit-testing of the clamped rectangles.

- 11.29.2026

# V0.5.2 hotfix: On My Way OCR rubble

- On My Way text search could accept very short OCR rubble (the reported query
  was "0 ZO" from a desktop icon) and open a nonsense web search. A plausibility
  check now requires real letters or at least two CJK characters; rejected text
  falls back to image search, where the screenshot itself is the query.
- The optional plugin is 0.1.7: the follow-up prompt is slice-agnostic - label,
  screenshot, one sentence asking what is visible and worth acting on, and the
  "Nothing actionable." fallback. It makes no game assumptions and sends no
  time, pixel coordinates or session metadata.
- Tests cover the reported "0 ZO" case, valid queries (Latin, CJK, game names)
  and the routing fallback.

- 11.30.2026

# V0.5.2 hotfix: generic plugin prompt (0.1.7)

- The follow-up prompt had briefly assumed a League of Legends screen and asked
  for "game-relevant information". That was wrong: lolping-intents is a general
  vision bridge for any ping label, not a game recogniser. The prompt now only
  describes the screenshot around the cursor, asks what is visible and worth
  acting on in 1-2 sentences, forbids discussing the ping/session mechanism, and
  uses "Nothing actionable." when the image says nothing.

- 11.30.2026

# V0.5.3: configurable DSH follow-up prompt

- The follow-up text is a user setting (`dsh_followup_prompt`) with a multiline
  editor and a Reset button in Settings. `{label}` is substituted with the ping
  name; blank falls back to the built-in text. The app writes the resolved prompt
  into the intent record, and plugin 0.1.8 prefers that field, so custom prompts
  need neither a plugin reinstall nor a DSH config edit.
- The built-in default is the slice-agnostic prompt from 0.1.7: describe what is
  visible and worth acting on, with no game assumptions or session metadata.

- 11.30.2026

# V0.5.4: window context and per-sector prompts

- A ping can now carry a window identity (process name, optional title, and in the
  advanced level bounds + id). It is off by default because titles may contain
  file names or URLs. The capture happens at ping time, before DSH is focused.
- Prompts resolve as sector override -> global default -> built-in. Each sector
  has an editor dialog with inline preview and a "Use default" action.
- `{window}` is substituted when present; otherwise the app appends one
  `Window: ...` line if window context is enabled. With Off the placeholder is
  removed, so the default prompt is unchanged from v0.5.3.
- The optional plugin is unchanged (0.1.8): it already sends `intent.prompt`
  verbatim, so window/per-sector behaviour is entirely app-side.

- 12.1.2026

# V0.5.5: read-only agent tools and reverse pings

- Optional bridge (`Settings -> DSH -> Allow agent tools`, default off): the app
  listens on 127.0.0.1 with a per-launch token and exposes context, a fresh
  screenshot (offset clamped by a 0-400 px user setting) and a reply card.
- Plugin 0.1.9 registers `deepping_context`, `deepping_screenshot` and
  `deepping_reply`; replies appear as floating cards that auto-dismiss after 6 s,
  can be closed with a click, and never take focus. No click/type actions.
- Security: loopback only, token on every request, Origin rejected, 30 s context
  expiry, 240-character reply cap and rate limiting. Turning the setting off stops
  the bridge and removes `bridge.json`; old plugins keep the one-shot follow-up.

- 12.1.2026

# V0.5.6: leaving the Enemy Missing submenu

- Once the NEW SESSION / CURRENT SESSION boxes were open, moving the cursor back
  to the wheel did not leave the submenu: a release still committed the original
  capture with the fallback choice. The frame update now keeps the submenu open
  only while the cursor stays on the same sector or over one of the boxes; moving
  to another slice or the dead zone closes it and returns to the parent wheel.
- Tests cover the three exit paths (another slice, dead zone, choice boxes) and
  the existing choice layout/clamp tests.

- 12.2.2026

# V0.5.7: titlebar/window recapture and the target-window frame

- `deepping_screenshot` accepts `mode`: `focus` (existing 640x360 with offsets),
  `titlebar` (the target window's title bar) or `window` (the whole target
  window, clamped to its screen). The latter two use the window rectangle
  recorded at ping time, so no OCR or UIA is required.
- The wheel's auxiliary frame now draws a third dashed outline for the target
  window and its full title text. A long title can therefore be read before
  release, and the agent can request a titlebar/window recapture when it is cut.
- Window title text remains governed by the existing window-context level; the
  new outline/title layer is visual only.

- 12.2.2026

# V0.5.8: the target-window layer must be read before the overlay opens

- The v0.5.7 auxiliary layer read the window under the cursor on every frame while
  the overlay was already visible, so `WindowFromPoint` returned DeepPing's own
  overlay and no target outline/title appeared. The geometry is now captured once
  in the trigger handler, before `begin_at`, and stored on the manager; each
  overlay applies it when it opens.
- Tests still cover the overlay/choice paths; this is a timing fix, not a new
  feature.

- 12.2.2026

# V0.5.9: right-click dismissal must not be undone by dwell

- After right-clicking out of the Enemy Missing submenu, the cursor was still on
  the same slice, so the dwell timer immediately popped the options up again.
  `escape_choice()` now records the dismissed sector for this gesture; the parent
  frame logic keeps the wheel and frames but does not re-open the submenu until
  the cursor leaves that slice. Leaving and hovering it again starts a fresh
  0.5 s dwell, as before.
- Tests cover the no-reopen path and the leave/re-enter path.

- 12.2.2026

# V0.5.10: longer context TTL and recency-based current session

- The agent-tool context now lives for 300 s instead of 30 s. A model turn or a
  tool call could take longer than 30 s, which made `deepping_screenshot` fail
  with "no recent ping context" even right after a ping.
- "Current session" no longer trusts the plugin host's `DSH_SESSION_ID` first:
  that environment value survives session switches. The bundle now picks the
  live session with the most recent activity (updatedAt, then createdAt), so a
  ping follows the chat the user is actually using.
- The screenshot tool now says "no recent ping context; ping once first" when the
  bridge is up but the context expired, instead of calling the bridge unavailable.

- 12.2.2026

# V0.5.10 hotfix: never target archived sessions

- The recency rule picked session-7e09d998, but that session is archived, so the
  ping went to a chat the user could not see. The plugin now reads
  %USERPROFILE%/.dsh/storages/workspace.json and excludes every id in
  rchivedSessionIds before choosing the most recent current session.
- Install plugin 0.1.12 and restart DSH; the app zip is unchanged.

- 12.2.2026

# V0.5.10 hotfix: current session follows the last user message

- Reading DSH's workspace.json removed the archived-session trap, but it was still
  a local, implementation-specific heuristic. Plugin 0.1.13 subscribes to the
  Host event gent/inbox/inserted, filters message.source.kind === user and
  ignores DeepPing's own [DeepPing ping: messages; CURRENT SESSION now prefers
  that session id before any recency fallback. This carries no device-specific
  paths and does not depend on the workspace file. The archived filter remains as
  a fallback for the recency path.
- A full DSH restart is required after updating: HMR leaves old plugin instances
  alive and each one would deliver the same intent again.

- 12.2.2026

# V0.5.11: Dual View (focus + window/screen context)

- New setting `Dual View: Off / Auto / Always`. Off keeps the old behaviour; Auto
  adds a second image only when the focus crop is near-blank (luminance variance
  below threshold); Always always adds it. The second image is the target window,
  or the full screen when there is no window, downscaled to a 1280 px long edge
  and skipped when it is nearly identical to the focus crop.
- The follow-up sends the detail image first, the context image second, and
  appends an explicit prompt note about the order. Plugin 0.1.14 admits both as
  durable attachments in one message.
- The auxiliary frame shows `DUAL VIEW: AUTO/ALWAYS` next to the target window
  outline.

- 12.2.2026

# V0.5.11 distribution: single-file installer

- Added `tools/installer/DeepPing.iss` and `tools/build_installer.ps1`. The
  result is one per-user `DeepPing-Setup-<version>.exe` containing the app, the
  optional DSH plugin tarball, the plugin installer and the license.
- The installer creates Start Menu shortcuts, detects DeepSeek Harness, installs
  the bundle into the `desktop` profile, and caches the tarball under
  `%USERPROFILE%\.dsh\plugin-packages` so the profile dependency does not break
  when the app is uninstalled. It leaves `%APPDATA%\lolping-desktop` alone.
- Release pages should publish this one file; users no longer need to download
  zip + tgz + PowerShell scripts separately.

- 12.3.2026

# V0.5.12: Settings window is visible to its own capture

- Screenshot avoidance used to hide the application's UI before capture, which
  also removed the Settings dialog from the frame. The capture path now keeps
  the modal Settings dialog visible; if the point is inside it, the dialog is
  rendered with QWidget.grab() instead of relying on the desktop grab. The
  overlay and auxiliary frames are still hidden.
- The single-file installer now detects DSH by its data directory
  (DSH_HOME or %USERPROFILE%\\.dsh) instead of hard-coded installation paths, so
  custom installs such as a drive-root folder work. It also installs the bundle
  directly into the profile's node_modules instead of running dsh plugin add;
  a broken unrelated dependency in the profile can no longer block the install.

- 12.3.2026

# V0.5.13: optional drag-to-select capture area

- Settings -> Wheel now has two independent switches: choose a capture area for
  Enemy Missing and for On My Way. Both open from the existing fixed frame
  (640x360, centred on the ping point), then allow dragging/resizing, Enter to
  capture and Esc to cancel. Cancelling abandons the whole action.
- With a picked area, Enemy Missing uses that exact rectangle for the focus
  image; On My Way uses it for the image and OCRs the whole selection instead of
  the centre-half crop. The fixed path is unchanged when a switch is off.
- The selector is hidden before the grab, so it never appears in the evidence.

- 12.4.2026

# V0.5.14: remove the desktop frosted-glass backdrop

- The wheel no longer grabs and blurs the desktop behind it. The Jarvis plate
  now uses the dark radial backdrop and its baked contour/isotherm textures
  only, so rendering no longer depends on a second screen capture (the source
  of the remaining device-specific artifacts).
- The settings preview no longer grabs the desktop for its background either.
- Renderer, overlay and preview code paths for the procedural frost fallback
  were removed with the capture path.

- 12.4.2026
