# Changelog

## 1.0.0-rc.27

**Read before updating: Deck AI now approves everything by default.** After this update the agent runs commands, changes files, deletes games and saves and formats drives without asking. Deleted data cannot be recovered. To be asked before deleting, untick "Approve everything, including deleting and formatting" in Settings; to be asked about every action, also untick "Approve everything without asking".

- Steam's back arrow stays on the main chat screen only; in inner screens and while typing a "Back" button at the bottom goes one step back inside Deck AI. While the Steam keyboard is open only the logo, a large window with the typed text and a bottom row with Back, voice, clear and send remain.
- Self-check watches the Steam keyboard for taps whose release never arrives (counts only) and warns once.
- The chat shows only the conversation: commands and file changes no longer appear in it. The desktop app chat scrolls by dragging with a finger.
- Fixed: toggles labelled "Game", the chosen AI service forgotten after a restart, a hidden recording on X outside the chat, tool results off screen, copy buttons without feedback, Deck screenshots unavailable with a remote computer, a lost draft after choosing a model.
- Sign-in in the browser for Codex, Claude Code and OpenRouter, a step-by-step first run, a calmer chat view, hold-to-talk, one-hand mode and six more panel languages.
- Panel "Tools": self-check, plugin restore after a SteamOS update, storage cleanup, save backups, Proton diagnosis, performance profiles with MangoHud measurement, problem report, usage counters, device memory, update rollback and stable/Beta channels.
- Voice: game names from your library, "send", "clear" and "repeat" commands, optional noise suppression.
- Phone as a keyboard over the home network, off by default, plain HTTP.
- "Approve everything without asking": one checkbox shared by the desktop app and the Decky panel. It is on by default together with a second box, "approve everything", so nothing asks, deleting and formatting included; a notice says so once and either box can be unticked. The default does not reach watched devices until the second box is ticked by hand. Read-only mode overrides both; every approval is journaled and appears in the event history; the boxes stay as set until changed (a 30 or 60 minute limit is optional). With only the first box, deleting games or saves and formatting disks still ask. With Claude Code it runs without prompts, with the same check applied by a hook on every tool call. Permission requests are now answered in the correct protocol shape from Decky.
- Agents on the Deck get standing installation rules and `steam_tools.py`: install SteamGridDB and Decky LSFG-VK through Decky Loader, then add the game to Steam under a clean title.
- Narrow Decky panel: one header row, secondary actions behind "+", a readable multi-line draft, Cancel while recording and an accurate-recognition switch.

## 1.0.0-rc.26

- Create an executable Deck AI shortcut on the user's actual XDG desktop during app installation and updates, in addition to the application menu and Steam library entries.
- Support localized desktop folders such as Рабочий стол, preserve existing personal/edited shortcuts, avoid duplicates and respect a disabled or external desktop directory.
- Track the shortcut in installation, update rollback and uninstall manifests, so only unchanged managed files are removed.

## 1.0.0-rc.25

- Add Deck AI to the Steam library with its icon, capsule, header, hero and logo during automatic setup. Custom setup can opt out. Finish automatically when Steam/Decky becomes ready and report pending work on the completion screen.
- Verify the active Steam account belongs to the installation profile before creating any shortcut. Keep updates idempotent and preserve artwork edited by the user after installation.
- Recognize desktop-created empty chat drafts in Decky without requesting a nonexistent server rollout. Create the actual Codex thread on the first send.
- Detach genuinely missing thread selections without breaking the Codex connection or deleting drafts, queue entries or saved history. Keep timeouts and other connection failures visible.

## 1.0.0-rc.24

- Include the pinned official OpenAI Codex Linux x64 package and checksum manifest in the setup ZIP. The app and Codex installation no longer depend on live GitHub metadata or asset downloads after extraction.
- Vendor and verify the unmodified official installer. Serve its exact pinned release metadata locally, and verify the bundled package size and SHA-256 before its independent upstream checks run.
- Fail safely on missing or damaged bundled files instead of silently falling back to another network download. Preserve online repair support using pinned asset identities.
- Include upstream notices and corresponding Codex/native LGPL source archives beside release binaries. Raise the setup free-space check to 2 GB for the larger offline package.
- Verify fresh physical-Deck Codex installations with external Python HTTP/TCP and curl blocked under forced 500 and 504 failures, including app-server initialization.

## 1.0.0-rc.23

- Add a complete setup ZIP containing the app and an executable launcher. Extract it and open Install Deck AI in Dolphin; no raw-source page or manual permission editing is part of the recommended flow.
- Check the bundled app archive's pinned SHA-256 and unpack it locally before opening the graphical wizard. Preserve standalone installer compatibility and the verified official Codex download recovery.
- Publish an English/Russian download page with a same-origin ZIP download, version, size, checksum and three installation steps. Deploy it from the published release and verify its installer asset before serving it through GitHub Pages.
- Point the main English and Russian setup instructions to the download page. Keep launch trust and administrator prompts explicit and owned by SteamOS.

## 1.0.0-rc.22

- Fix fresh installations that stop at 40% when GitHub returns 504 while downloading official Codex. Recover the pinned OpenAI package and checksum manifest through the official GitHub release asset API.
- Run the checksum-pinned OpenAI installer unchanged, with a temporary download adapter limited to its pinned package assets. Keep the official extraction, checksum, locking and command setup behavior.
- Reject unexpected repositories, versions, asset endpoints, invalid metadata, truncated or oversized downloads and checksum mismatches. Preserve existing files and remove failed temporary downloads.
- Document the SteamOS executable permission step when Dolphin offers text editors instead of launching the installer.

## 1.0.0-rc.21

- Recover automatically when GitHub browser/CDN downloads return 504 or another transient network error: fetch the same published asset through the official GitHub API.
- Validate the release tag, publication state, exact repository asset endpoint, file metadata and SHA-256 before accepting an API download. Preserve TLS verification, size limits, archive checks and rollback behavior.
- Embed the same downloader in the standalone graphical installer; the downloaded desktop file needs no local Deck AI modules. The detached updater retains the same recovery behavior.

## 1.0.0-rc.20

- Add opt-in English/Russian physical-keyboard support for Gaming Mode with Alt+Shift. Configure Gamescope's hardware keymap through a user service override, rather than relying on ineffective XWayland-only changes.
- Add enable/restore controls and actual-session/restart status to Decky and the desktop language settings. Preserve interface, dictation and KDE keyboard preferences; keep independently edited overrides intact.
- Bundle the keyboard helper in both companion and standalone plugin releases, with regression coverage for ownership, rollback, invalid inputs and read-only mode.
- Add English and Russian physical-keyboard instructions. Updates retain the user's existing keyboard configuration until they explicitly choose the EN/RU preset.

## 1.0.0-rc.19

- Isolate SSH probes, queue calls, cleanup and file reads from the parent control pipe; retain dedicated input only for RPC streaming and file uploads. Switching devices must not let a probe consume Decky commands or close the bridge's input.
- Remove approval cards when another Codex client resolves the request; scope cleanup to the matching device, conversation, item and turn.
- Ignore late duplicate approval clicks without sending a second decision, and clean up completed/interrupted turns on older servers.
- Drain admitted bridge requests before Python exits and reject new background work during shutdown, preventing executor errors during plugin restarts.
- Record non-sensitive bridge exit information for troubleshooting; preserve chats, queued messages and device preferences.

## 1.0.0-rc.18

- Bring the cover identity into Gaming Mode: outline controls, branded headings, an accurate empty-chat illustration and branded completion/update toasts.
- Match the default Ocean colors to the midnight/ice-blue palette while retaining other theme choices.
- Add or refresh only the managed Deck AI Steam shortcut with a full library-artwork set; back up and restore previous art and logo placement without restarting Steam.
- Protect unrelated shortcuts, duplicate names, independent artwork changes and concurrent operations.
- Use a single title and CHAT / FIX / CONTROL footer on the vertical cover; compose the hero for the actual Steam crop.
- Deliver requested workspace tabs across mounted views and frontend reloads.

## 1.0.0-rc.17

- Unify English/Russian covers, installer artwork, remote-control diagrams and application/plugin icons around the approved Steam Deck illustration and midnight/ice-blue palette.
- Keep the handheld illustration in one shared vector source and include a reusable social cover and brand guide.
- Match the generated project page and installer colors to the cover; ship English screenshot assets with the generated page.
- Preserve the weekly updater and all existing chats, preferences and historical screenshots.

## 1.0.0-rc.16

- Check published GitHub releases once every seven days, persist the schedule and expose Check now and channel controls.
- Notify on Steam Deck and open the update card; install the plugin and installed companion with one Update action.
- Verify release/package digests, an update manifest, archive paths, installed files and plugin startup.
- Apply updates in a detached worker, preserve drafts and personal state, block active work and restore previous code on installation/startup failure.
- Recover interrupted transactions, retain bounded code backups, invalidate stale bytecode and share the installation lock with the graphical wizard.

## 1.0.0-rc.15

- Add an illustrated graphical download shell and installer with automatic/custom plans, stage progress, retry and completion actions. Include the release launcher in the repository ZIP.
- Default fresh interfaces to English. Persist the installer language for the desktop app, Decky views, generated empty-chat labels and background notification titles.
- Offer selected Codex, Gaming Mode plugin, missing official Decky Loader, local dictation, SSH and Decky action-mode setup. Keep system authorization and account sign-in explicit.
- Require successful administrative receipts before showing completion. Reuse existing plugin folders and preserve duplicates for manual resolution.
- Install the core WebSocket dependency from the packaged wheel. Preserve existing chats, models, accounts and unrelated settings.
- Add actual Steam Deck installer screenshots and first-launch checks from a fresh temporary profile in English and Russian.

## 1.0.0-rc.14

- Add a persistent English/Russian interface choice shared by Decky views and the desktop companion. Conversation and file content is preserved.
- Localize controls, appearance, queue labels, notifications, diagnostics and built-in quick phrases.
- Render English tool captions without rewriting commands, diffs or program output.
- Publish 22 actual English captures from new demonstration conversations, with English Steam menus; retain the original Russian media.
- Translate desktop message headings, model summaries and the English installer language control. Add illustrated English installation and pairing guides.

## 1.0.0-rc.13

- Keep file browsing and saving tied to the device that opened the file. Preserve unsaved edits after changing devices.
- Serialize file saves, verify the complete upload and the destination version, preserve executable permissions and replace backups atomically.
- Write unique state backups atomically, retain the last five and skip media directories before traversal.
- Keep queue counts and labels scoped to the selected device. Prevent retrying a request still being recovered.
- Open screenshots and videos from the chat toolbar. Enforce five-image attachment limits visibly, validate every image before copying and explain missing attachments.
- Clean up failed video extraction and stop dictation even when the microphone stream stalls.
- Use the same Codex executable lookup for remote diagnostics and normal connections. Treat ordinary browser disconnections without traceback noise.

## 1.0.0-rc.12

- Render only the visible history window and share periodic reads across Decky views.
- Scope drafts by provider, device and thread. Cancel dictation auto-send after navigation or an edit.
- Pause idle repair and hidden browser polling. Discard late replies after disconnects and preserve edits made while a note is sending.
- Check shortcut targets, separate storage and rotated Steam logs. Open the selected game in the Steam library.
- Recover from an unanswered Steam write while keeping a local copy of the original options. Allow declining in read-only mode.
- Retry interrupted installer transfers and validate the entire archive before extraction. Find native Codex and Claude CLI installations in the desktop preflight even when they are outside the shell path.

## 1.0.0-rc.11

- Diagnose Steam game launch in Gaming Mode with local checks and an optional Steam screenshot.
- Confirm, verify and restore a reversible Steam launch-option reset.
- Pair a phone or PC browser with one repair through a private HTTPS proxy and confirm actions remotely.
- Show bounded Steam process events for the selected game, refresh diagnostics after launch, and copy a safe summary.
- Recognize Steam's 64-bit IDs for shortcut screenshots.

## 1.0.0-rc.9

- Use the official Claude Code setup UI, with an explicit Console/API route and user-owned billing.
- Preserve native account/API/helper/cloud authentication; remove subscription-only checks and credential clearing.
- Fix the auth-status invocation, discover native installs outside GUI PATH and keep credentials out of error messages.
- Use standard Claude permissions without automatic edit approval; unanswered permission prompts are denied.
- Document the exact Claude setup, provider environment and verification limits.
- Supply pinned LGPL library/application sources, used npm modules and rebuild instructions alongside the plugin.

## 1.0.0-rc.8

- Keep long permission requests in a bounded, scrollable Decky panel so allow/decline actions remain reachable in short windows.
- Let chat history yield its minimum height while a permission request is shown.

## 1.0.0-rc.7

- Keep cached history visible with a clear warning when a refresh fails; first-load failures no longer masquerade as an empty successful chat.
- Reuse the selected chat cache even when that conversation is outside the first list page; manual reconnect forces a fresh history read.
- Update only the pairing wizard's own SSH block when the Deck IP changes, compare exact addresses, preserve host defaults and backups, and reject malformed addresses.
- Ignore malformed JSON frames without losing the RPC reader; gracefully stop/reap the plugin worker and notify outstanding callers during reload.
- Timed-out changes direct users to inspect the chat/queue before resubmitting, since a missing acknowledgement does not prove the action failed.
- Second full validation cycle with regressions for the newly identified failure cases.

## 1.0.0-rc.6

- Synchronize drafts and attachments between the compact panel and an already open full-screen workspace.
- Persist native text input immediately and bind late callbacks to their original conversation.
- Share navigation/action state across both views so stale background polls cannot overwrite the selected chat.
- Add regressions for two-view editing, draft ownership and cross-view polling races.

## 1.0.0-rc.5

- Self-contained Decky text-chat package, including a pinned pure-Python WebSocket dependency; desktop companion is optional.
- Visible Steam Deck installation wizard, downloadable desktop launcher, and guided Mac/Windows/Linux SSH pairing.
- Chat selection reuses its history response and ignores outdated background refreshes; offline history stays with the correct chat.
- Notifications poll immediately and open their corresponding conversation, including the correct remote device.
- Atomic Decky installation retains the previous plugin for rollback; unrelated plugins and user data are preserved.
- Improved language settings, message blocks, short-recording frame extraction and provider recovery from device-tested changes.
- Quick-start, remote-control and release/testing documentation. Official Decky store eligibility remains subject to its AI-code policy and maintainer review.

## Unreleased

- Design: seven colour themes (Ocean, Graphite, Violet, Forest, Amber, Rose, Light), three message styles (bubbles, lines, cards), three densities, and three layouts — tabs on top, tabs at the bottom (thumb-friendly), and two columns with a chat list beside the conversation in full screen. Settings → «Оформление». Pill-shaped tabs, card-style settings and composer, themed focus highlights.
- Chat toolbar with New chat, Files, Queue and Refresh, always one tap away; the main «Отправить» button no longer wraps in the narrow panel.
- Desktop app: the same colour themes in the menu (Colour theme).
- Any cloud AI: connect any cloud service with an OpenAI-compatible API (OpenAI, Gemini, Groq, Mistral, DeepSeek, xAI, Together, Fireworks, OpenRouter, …) with a name, https address, API key and optional models, in Decky settings and in the desktop app's + menu. Only public https hosts are accepted: localhost, LAN addresses and internal names (Ollama, LM Studio) are rejected. Models are discovered from the service's `/models` list; keys live in the system secret store; error bodies are never shown.
- Enter sends the message (Decky field and desktop app; Shift+Enter keeps a new line in the desktop app). Finger drag scrolls messages and lists in Decky (with momentum) and in the desktop app (kinetic scrolling).
- Install: `./install.sh --decky` installs the Decky plugin in one step; `scripts/deck-remote.py HOST setup ADDRESS` guides the Mac/PC side; an optional GitHub Pages workflow generates a project web page from the README when explicitly enabled.
- Control the Deck from a Mac or PC over SSH: «Доступ с другого компьютера» in Decky settings shows whether SSH is running, the Deck's addresses (including Tailscale), a ready `~/.ssh/config` block, and adds a pasted public key to `authorized_keys` (validated; private keys and key options are rejected). Enabling `sshd` stays a manual one-time step.
- `scripts/deck-remote.py` (Python 3 + ssh only): `list`, `read`, `send`, `new`, `--wait`, with y/N approval prompts in the terminal. The SSH client no longer needs the `websockets` package.
- License: Apache-2.0 with a `NOTICE` file. Redistribution and derivative works must keep the copyright notice and credit the author (ivshalenko).
- Background monitoring: pick up to 5 SSH machines under «Следить в фоне»; their results and approval requests arrive as notifications while another device is selected. Running chats are resumed automatically so their events are received.
- Approvals require a second press on «Разрешить». Read-only mode blocks sending, approving, stopping and file edits (also enforced in the backend).
- Queue: send a waiting request first, or remove it. «Что произошло» keeps the event history across restarts.
- Device files: browse the home folder of this Deck or the selected SSH machine, open and edit small UTF-8 text files (64 KB, a `.deckai.bak` copy is kept, edits are refused if the file changed meanwhile). Keys, `.ssh`, `.env` and other secrets are blocked.
- Speech: `heard => written` lines in `vocabulary.txt` correct any recognizer's output; hands-free end of phrase (2.5 s pause) when auto-send is enabled; editable ⚡ quick phrases; «🔊 Озвучить» for answers when the system provides speech synthesis.
- `scripts/backup-state.py` (run by `install.sh` before updates) archives chats and settings, keeping the last five.
- Decky: Steam toasts when a task finishes, fails or needs approval, even with the panel closed (can be turned off in settings). Approval requests show Allow/Decline buttons in the chat.
- Decky: «Задачи на всех устройствах» in History lists running and recent chats from every device visited; one tap switches device and opens the chat.
- Decky: command runs and file changes (with diff) appear as compact, expandable entries; ⚡ quick actions (Continue, Show diff, Run tests, Explain error).
- Decky: the X button toggles dictation; optional auto-send 3 s after stopping (cancellable); connection countdown with 5–30 s backoff; one-click diagnostics; button to unload speech models from memory.
- Remote devices: uploaded screenshots older than 7 days are removed on connect.
- Speech: custom vocabulary (`vocabulary.txt` next to the app or `~/.config/deck-ai/vocabulary.txt`, one word per line); `DECK_AI_WHISPER_SIZE=tiny|base ./scripts/download-models.sh --accurate-ru` for a faster final pass; timings are logged to `models/speech-timing.jsonl`.
- Tests: protocol-level stand-in for `codex app-server` covers send, completion, notifications and approvals end to end.
- Remote devices: screenshots and video frames can now be sent; images are copied over the shared SSH connection to `~/.cache/deck-ai-uploads` on the remote computer.
- Remote devices: text requests go through the open app-server connection (turn IDs, completion tracking, recovery after restart); a failed resume remains visible for retry without sending through a separate CLI queue.
- Remote devices: share one SSH connection per host (ControlMaster) with keepalives, so connecting, queueing and reconnecting no longer repeat the SSH handshake.
- Decky: live server events refresh the open chat immediately; idle chats are polled less often. Chats that are running show a pulsing dot and sort first, with a running count in the status bar.
- Decky: switch device and refresh remote tasks directly from the History tab; remote chats can be opened while another is running.
- Dictation: Vosk models stay loaded between recordings (released after 3 minutes idle), and the multilingual final-pass model loads while you speak instead of after you stop.
- Add an inspectable Decky queue with per-chat waiting counts, timestamps, full request text and navigation to the originating chat.
- Flag long-running work for review and clear transient connection errors after recovery.

- Show inline image attachments in Decky and desktop chat history, including image-only messages and assistant image links.
- Open thumbnails in a bounded image viewer; keep owned copies of sent images so temporary frame cleanup cannot remove them from history.
- Show unavailable images and file attachments by name without fetching external URLs.

## 1.0.0-rc.4 — Verified Steam Deck remote execution

- Add the JSONL-to-WebSocket adapter required to connect SSH clients to the shared Codex Unix socket; use the companion Python environment when available and stdio otherwise.
- Match remote completion events to their own chat and turn, retain fast replies and fail clearly on disconnection or an unsuccessful turn.
- Restore the original library search path when launching Codex or the Decky bridge from PyInstaller, preventing Decky libraries from causing `GLIBC_2.42 not found` on SteamOS.
- Account for both `deck-ai` and `deck-voice` installation folders during SSH setup.
- Add a real Unix WebSocket adapter round trip and regressions for event matching, reconnect failures and frozen-process environment cleanup.
- Verified actual SSH chat creation, continuation after reconnect/server restart, and shell execution on Steam Deck.

## 1.0.0-rc.3 — Connection fixes

- Make the optional Pages deployment opt-in with `ENABLE_GITHUB_PAGES=true`, so repositories without Pages can publish code and pass checks.
- Ensure the one-shot Rollup build exits after writing the bundle, so the release checker can continue on Node 24.
- Replace the unavailable `websockets==17.3` pin with the verified installable `15.0.1` version.
- Use the shared Codex daemon proxy over SSH when available, with stdio fallback for CLIs without daemon commands; resolve Codex in non-interactive SSH sessions.
- Resume existing local and remote chats before sending on the same RPC transport. Do not resume a fresh remote chat before its first turn.
- Use device-code login in Gaming Mode and on remote hosts, and show the code alongside the URL.
- Close child processes and pipes after failed initialization, shutdown or device changes. Ignore non-JSON banners and prevent UI callback errors from killing the response reader.
- Respect custom `CODEX_HOME`; reject SSH aliases that could become command options.
- Scope queue completion/recovery to its owning device. Refresh cached model catalogs after expiry.
- Block file-reader symlinks that point to credentials or paths outside the permitted home directory.
- Add strict protocol, connection lifecycle, first remote send, device-code login, minimal SSH PATH and secret-symlink regressions.

## 1.0.0-rc.2 — Release candidate

- Fix the first queued send in a new Codex chat before turn history is available.
- Avoid reactivating a queue job when completion arrives before the start RPC reply.
- Keep recordings attached to their original chat and persist consumed dictation across frontend reloads.
- Preserve edits and newly typed drafts while sends or recognition updates are in flight.
- Use streaming RU/EN dictation in Decky, show immediate stop results and clear drafts safely.
- Remove the redundant game/files action; keep the optional game-name checkbox.
- Add an opt-in real speech-to-Codex integration check using synthetic audio and isolated state.

## 1.0.0-rc.1 — Release candidate

- Add safe installation upgrades, rollback and data-preserving uninstall; unify legacy installation paths.
- Add deterministic release archives, checksums, package privacy checks and CI validation.
- Persist the desktop dictation language across restarts.
- Fill the Quick Access panel height and provide compact full-screen chat/settings with adjustable text and controls.
- Add message copy controls, return-to-latest navigation, visible queue state, and transient notices.
- Match queue completion by thread and turn, recover acknowledged sends after bridge restarts, and wait for existing turns before sending queued prompts.
- Prevent old bridge readers from clearing requests belonging to a replacement process.
- Add optional offline multilingual final-pass dictation, separate speech preview, and recording indicators.
- Make the game checkbox append only the game name; unchecked prompts contain no injected game instructions.
- Cover queue recovery, bridge lifecycle, dictation, and game context in regression tests; add a Gaming Mode UI smoke check.

- Add separate Claude Code (Claude Pro/Max) and DeepSeek via OpenRouter provider modes to desktop and Decky.
- Store OpenRouter credentials using the system Secret Service; fetch the DeepSeek model catalog and show published prices.
- Keep third-party provider chats isolated from Codex threads.

## Initial public preparation

- Steam Deck desktop chat companion with integrated keyboard and offline dictation.
- Decky Loader Quick Access plugin with chat, model, account, screenshot, and recording support.
- English default for fresh installations, with Russian interface and voice support.
- Optional SSH connection to Codex on another computer.
