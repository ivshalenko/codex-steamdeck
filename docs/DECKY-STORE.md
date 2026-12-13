# Decky store: what a submission would need

Nothing has been submitted. **The store declined Deck AI** (see [DECKY-SUBMISSION.md](DECKY-SUBMISSION.md)): a new request needs a policy change or a maintainer's invitation. This page is preparation for that case only.

Checked 2026-12-13 against the [plugin database README](https://github.com/SteamDeckHomebrew/decky-plugin-database/blob/main/README.md) and [new-plugin template](https://github.com/SteamDeckHomebrew/decky-plugin-database/blob/main/.github/PULL_REQUEST_TEMPLATE/plugin_addition.md). Read both again before acting; the wiki pages they link were not checked.

## Blockers

- The declined decision covers plugins that are shells for LLM access and plugins developed mostly by LLMs.
- The template requires ticking "Generative AI was NOT used to write a majority of the code I am submitting". That is not true for Deck AI and must not be ticked.

## Metadata

| Field | Value | Source |
| --- | --- | --- |
| name | Deck AI | `decky/plugin.json` |
| author | ivshalenko | `decky/plugin.json` |
| api_version | 2 | `decky/plugin.json` |
| flags | none (not `_root`) | `decky/plugin.json` |
| tags | ai-assistant, ai, voice, gaming | `publish.tags` |
| description | see `publish.description` | `decky/plugin.json` |
| image | `deck-ai.png` on `main` (check the URL loads before submitting) | `publish.image` |
| version | bump for every submission | `decky/package.json` |
| licence | Apache-2.0 | `decky/LICENSE` |

Draft summary for the PR:

> Deck AI is a chat panel in Quick Access for the user's own Codex, Claude Code, DeepSeek (OpenRouter) or TokenHarbor access, with offline dictation, game captures and tools for the library (diagnostics, Proton choice, performance profiles, save backups). Accounts and billing belong to the user.

## Checklist

- [ ] Policy change or invitation (link it in the PR).
- [ ] Author or authorised maintainer.
- [ ] Licence notices complete ([LICENSES-THIRD-PARTY.md](LICENSES-THIRD-PARTY.md), `decky/THIRD_PARTY_NOTICES.txt`), including the LGPL source link for the version.
- [ ] The AI statement: cannot be confirmed (see Blockers).
- [ ] Works on SteamOS Stable and Beta.
- [ ] How it differs from plugins already in the store.
- [ ] Backend answers: custom backend other than Python (the plugin backend is Python; it starts the Codex and Claude Code command-line programs); third-party software without statically linked dependencies, and custom binaries: answer from the packaged ZIP and the tools it downloads. A yes may move testing to SteamOS Preview.
- [ ] Remote downloads by the plugin (plugins, speech models, `pip` packages, Codex) reviewed against the store rules; **not verified** that they are allowed.
- [ ] Third-party testing report; optionally test two other plugins.
- [ ] Submodule PR to `decky-plugin-database`, only after all of the above.
