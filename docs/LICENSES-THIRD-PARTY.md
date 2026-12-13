# Third-party components

Checked 2026-12-13 for 1.0.0-rc.27. This is an inventory, not legal advice. Deck AI itself is Apache-2.0 (`LICENSE`, `NOTICE`).

"Verified" means the licence was read from a file in this repository or from the cached release package, or from the named official page. Anything else is marked **not verified**.

## Shipped in releases

| Component | Licence | Where it ships | Verified from |
| --- | --- | --- | --- |
| websockets 15.0.1 | BSD-3-Clause | plugin and app (`decky/vendor/`) | wheel `METADATA`, `decky/vendor/LICENSE-websockets.txt` |
| @decky/api 1.1.3 | LGPL-2.1 | bundled into `decky/dist`; source in `decky/vendor/` and the LGPL sources ZIP | `LICENSE` in the source archive, `decky/package-lock.json` |
| qrcode-generator 2.0.4 | MIT | bundled into `decky/dist` | `decky/THIRD_PARTY_NOTICES.txt`, lockfile |
| OpenAI Codex 0.166.0 (Linux x64) and its installer script | Apache-2.0 | full setup ZIP (the script is also in `scripts/vendor/`) | `scripts/vendor/codex-LICENSE.md`, `codex-NOTICE.md` |
| Code derived from Ratatui, inside Codex | MIT | with Codex | `scripts/vendor/codex-NOTICE.md` |

`decky/THIRD_PARTY_NOTICES.txt` also lists these, which Deck AI does not appear to ship:

- @decky/ui 4.16.0 (LGPL-2.1, lockfile): supplied by Decky at runtime and externalised by `rollup.config.mjs`. React is supplied the same way (its licence: **not verified**).
- react-icons 5.7.0 (MIT, lockfile) and Font Awesome artwork (CC BY 4.0, as stated in that file): no import of react-icons was found in `decky/src`.
- tslib 2.8.1 (0BSD, lockfile): build helper; whether any of it reaches `decky/dist` is **not verified**.

### Inside the Codex package

Read from `codex-package-x86_64-unknown-linux-musl.tar.gz` (SHA-256 `1d44b28b…dee254`).

| Component | Licence | Verified from |
| --- | --- | --- |
| GStreamer 1.28.6 with base and good plugins | LGPL-2.1 | `codex-resources/voice/NOTICE.md`, `licenses/LGPL-2.1.txt` |
| GLib 2.88.3 (with GVDB) | LGPL-2.1-or-later | package notices; upstream `COPYING` |
| proxy-libintl 0.5 | GNU Library GPL 2 | `licenses/proxy-libintl.txt` |
| libffi 3.8.0 | permissive, MIT-style text | `licenses/libffi.txt` |
| PCRE2 10.47 | BSD-3-Clause with PCRE2 exception | `licenses/PCRE2.md` |
| sljit (inside PCRE2) | own notice; identifier **not verified** | `licenses/sljit.txt` |
| Opus 1.6.1 | own notice from Xiph.Org and others; identifier **not verified** | `licenses/Opus.txt` |
| zlib 1.3.2 | own notice; identifier **not verified** | `licenses/zlib.txt` |
| bubblewrap (`bwrap`) | LGPL, upstream `COPYING` is version 2.1; version of the bundled copy **not verified** | [containers/bubblewrap](https://github.com/containers/bubblewrap/blob/main/COPYING) |
| ripgrep (`rg`) | Unlicense or MIT | [ripgrep COPYING](https://github.com/BurntSushi/ripgrep/blob/master/COPYING), `LICENSE-MIT` (upstream `master`; the bundled version was **not verified**). The package has no ripgrep notice, so Deck AI adds `scripts/vendor/ripgrep-LICENSE-MIT.md` (also shipped in the full setup ZIP) |
| Rust crates compiled into the Codex binaries | **not verified** | |

`scripts/build-codex-sources.py` adds the LGPL sources to the LGPL sources ZIP.

## Downloaded on the device

Not part of Deck AI's release files. Packages installed with `pip` have their own dependencies; only those listed here were checked.

| Component | When | Licence | Verified from |
| --- | --- | --- | --- |
| Vosk 0.3.45 (Python) | dictation | Apache (version from classifier **not verified**) | [PyPI](https://pypi.org/project/vosk/0.3.45/) |
| vosk-model-small-en-us-0.15, -ru-0.22 | dictation | Apache-2.0 | [Vosk models](https://alphacephei.com/vosk/models) |
| faster-whisper 1.2.1 | optional accurate dictation | MIT | [PyPI](https://pypi.org/project/faster-whisper/1.2.1/) |
| Systran faster-whisper tiny, base, small models | optional accurate dictation | MIT | Hugging Face model metadata, [Systran](https://huggingface.co/Systran) |
| CTranslate2, onnxruntime | with faster-whisper | MIT | PyPI, latest release (not pinned by Deck AI) |
| huggingface-hub | with faster-whisper | Apache-2.0 | PyPI, latest release |
| tokenizers | with faster-whisper | Apache (classifier) | PyPI, latest release |
| PyAV (`av`) | with faster-whisper | BSD-3-Clause; its binary wheels bundle FFmpeg, whose build licence is **not verified** | PyPI, latest release |
| tqdm | with faster-whisper | MPL-2.0 AND MIT | PyPI, latest release |
| piper-tts 1.8.0 | optional spoken replies | **GPL-3.0-or-later** | [PyPI](https://pypi.org/project/piper-tts/1.8.0/) |
| pathvalidate | with piper-tts | MIT | PyPI, latest release |
| Piper voices | the voice you pick | repository is tagged MIT; terms of each voice and its training data are **not verified** | [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) |
| Decky Loader | if missing and selected | GPL-2.0 | [upstream LICENSE](https://github.com/SteamDeckHomebrew/decky-loader/blob/main/LICENSE) (current `main`) |
| Decky installer script | if Decky is missing | GPL-2.0 | [GitHub licence data](https://github.com/SteamDeckHomebrew/decky-installer) (current default branch) |
| OpenAI Codex 0.166.0 | CLI repair without the bundle | Apache-2.0 | as above |

### piper-tts (GPL-3.0-or-later)

Not bundled: no release file contains it. It is downloaded by the user's own device: when a Piper voice is chosen and the `piper` module is missing, `language_support.py` runs `pip install piper-tts==1.8.0` from PyPI, and then imports it into its own Python process (`from piper import PiperVoice`).

What follows from that:

- Deck AI releases do not convey piper-tts, so GPL-3.0's source and notice duties for distribution are not triggered by them. Running it on one's own device is not restricted by the GPL.
- Anyone who ships piper-tts together with Deck AI (preinstalled virtual environment, offline bundle, device image) must meet GPL-3.0 for it: licence text and corresponding source, and the terms for the combined work. Apache-2.0 code may be combined into a GPL-3.0 work.
- Keep it optional and tell the user it is GPL-3.0 before the download. Whether importing it in-process already makes a combined work is a legal question that is **not verified** here.

## Used if already present, or installed by the user

GTK 3 and PyGObject, FFmpeg, eSpeak NG, curl and unzip come from the operating system. Claude Code is installed by the user under Anthropic's terms. Their licences are **not verified** here.

## Trademarks and artwork

`decky/agent-icon.svg` is an original neutral icon drawn for Deck AI (Apache-2.0); it replaced `codex-official.png`, whose permission could not be verified. Git history still contains the old file. Product names and logos belong to their owners.
