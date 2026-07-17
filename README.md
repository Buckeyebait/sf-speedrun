# SF SpeedRun

**Work faster by talking instead of typing.** SF SpeedRun is private, on-device
voice dictation for macOS: hold a key, speak, and clean text appears at your
cursor in whatever app you're using — plus a dashboard that shows how much time
you're saving.

Built as a hack-day MVP on Apple Silicon. Everything runs locally.

## Local-first privacy

- **Transcription runs on this Mac** (NVIDIA Parakeet v3 via
  [parakeet-mlx](https://github.com/senstella/parakeet-mlx), on the Apple GPU).
  No cloud, no account, no telemetry, no network calls at dictation time.
- **Audio is never stored.** Recordings are transcribed straight from memory —
  they normally never touch the disk at all. (A temp-file fallback path exists;
  if it's ever used, the file is deleted immediately after transcription and
  orphans are swept at launch.)
- **Transcripts stay local** — in a SQLite database at
  `~/Library/Application Support/SF SpeedRun/sfspeedrun.sqlite3`, and only if
  "Save transcript history" is on. Transcript text is never written to the log.
- **Delete All History** (Settings) wipes every stored transcript on confirm.

## How it works

```
hold Right-Option ──▶ mic records ──▶ release ──▶ Parakeet v3 (MLX, on-GPU)
                                                        │
paste at cursor ◀── clipboard swap (⌘V) ◀── cleanup (fillers, dictionary, spacing)
```

## Sharing it with someone else

There are two very different builds of `SF SpeedRun.app` — pick based on who's using it.

|  | **Dev build** (`./build_app.sh`) | **Distributable** (`./build_app.sh --standalone`) |
|---|---|---|
| Size | ~120 KB | ~500 MB (~240 MB zipped) |
| Needs on the recipient's Mac | This exact project folder, Python, this venv | **Nothing** — no Python, no Homebrew, no setup |
| Needs to be Apple Silicon | Yes | Yes (MLX doesn't run on Intel — unavoidable) |
| First launch | Instant | Needs internet once (~2GB model download, ~1-2 min); after that, fully offline |
| Rebuild speed | Seconds | ~5-10 min |
| Use for | Your own iteration | AirDrop / Drive link to a colleague |

**Building the distributable:**

```bash
./setup.sh                  # one time, if you haven't already
./build_app.sh --standalone # ~5-10 min — bundles Python + every dependency
```

Output: `dist-release/SF SpeedRun.app` and a ready-to-send `dist-release/SF SpeedRun.zip`.
Send the zip. The recipient unzips it, right-clicks → **Open** once (it's ad-hoc
signed, not notarized, so Gatekeeper warns on first launch only), grants the
three permission prompts, and dictates — no Python, VS Code, or Terminal ever
needed on their end. ffmpeg is bundled in too (a self-contained copy — see
`scripts/vendor_ffmpeg.py` — so their Mac doesn't need Homebrew either).

## Setup for local development

```bash
./setup.sh          # venv (Python 3.13 via uv) + deps + ffmpeg + model download (~600 MB)
./run.sh --check    # record 3s, print transcription — triggers the Microphone prompt
./build_app.sh       # build "SF SpeedRun.app" (fast dev/alias build — see table above)
open "SF SpeedRun.app"
```

After the first build, launch by **double-clicking `SF SpeedRun.app` in Finder** —
no Terminal needed. The dashboard opens and a 🎤 appears in the menu bar.

### macOS permissions (all three required)

| Permission | Why |
|---|---|
| Microphone | record your speech |
| Input Monitoring | detect the global shortcuts |
| Accessibility | send ⌘V to paste into the frontmost app |

Microphone and Input Monitoring prompt automatically. **Accessibility is the
one macOS never prompts for on its own** — SF SpeedRun requests it at launch,
which adds it to **System Settings → Privacy & Security → Accessibility**:
flip the toggle on there. Until you do, dictation still works but the text is
only *copied* (the status line tells you to press ⌘V yourself).

> **After a rebuild:** the ad-hoc signature changes with each build, and macOS
> ties Input Monitoring/Accessibility grants to it. If hotkeys or pasting stop
> working after `./build_app.sh`, toggle SF SpeedRun **off and back on** in both
> Privacy & Security panes (or remove and re-add it), then relaunch.

## Dictating

- **Push-to-talk:** click into any text field, **hold Right Option**, speak,
  release. 🔴 while recording, ✍️ while transcribing, then the text appears.
- **Hands-free:** **tap Right Command** to start, tap again to stop and
  transcribe (or use *Start/Stop Hands-Free Dictation* in the menu bar).
- **Cancel:** press **Esc** while recording — nothing is inserted or saved.
- Recordings shorter than the minimum duration (default 0.25 s) are ignored.
- Recordings hitting the maximum duration (default 5 min, Settings →
  Thresholds) auto-stop and transcribe — a forgotten hands-free session
  doesn't record forever.

Both shortcuts are configurable in **Settings** — click **Set…**, press the key
you want, then **Apply Shortcuts**. (Fields also accept typed
[pynput key names](https://pynput.readthedocs.io/en/latest/keyboard.html#pynput.keyboard.Key)
like `alt_r`, `cmd_r`, `f19`.)

Menu bar: **Open SF SpeedRun · Start/Stop Hands-Free Dictation · Paste Last
Transcript · Pause/Resume · Settings · Quit SF SpeedRun**. Closing the dashboard
window hides it — dictation keeps running in the menu bar.

## Dashboard

Open from the menu bar (**Open SF SpeedRun**). Shows:

- **Total Words · Average WPM · Estimated Time Saved · Current Streak**
- **Last 14 days** — daily word totals (empty days shown as zero)
- **Recent activity** — latest dictations with word count, WPM, and duration;
  **Copy** re-copies a transcript, **Delete** removes an entry

Time saved compares your dictation speed against a typing baseline
(default 40 WPM, adjustable in Settings). Stats update the moment a dictation
lands. Only successful dictations count — cancelled, failed, empty, and
too-short recordings never touch the numbers.

## Dictionary

**Dictionary** tab → Add/Edit/Delete/Search corrections like:

| Heard as | Replace with |
|---|---|
| `wispr flow` | `Wispr Flow` |
| `a pie` | `API` |
| `evan heinsman` | `Evan Hinesman` |

Matching is case-insensitive, whole words/phrases only, and longer phrases win
over shorter overlapping ones. Changes apply to the very next dictation — no
restart. Entries live in SQLite (your old `dictionary.json` is imported on first
launch); **Export JSON…** writes a backup. This is post-transcription text
correction — it does not retrain the speech model.

**Automatic suggestions:** if you fix a word or short phrase in a dictation
within ~8 seconds of it landing, a small panel appears top-right offering to
add that correction to the dictionary (one click, no focus stolen). Toggle in
Settings. Works in standard macOS text fields; apps that don't expose their
text to Accessibility (some Electron apps, secure fields) are silently skipped.

## Where your data lives

| What | Where |
|---|---|
| History + dictionary | `~/Library/Application Support/SF SpeedRun/sfspeedrun.sqlite3` |
| Settings | `~/Library/Application Support/SF SpeedRun/settings.json` |
| Log (no transcripts) | `~/Library/Logs/SF SpeedRun.log` |

## Start at login (optional)

**System Settings → General → Login Items → Open at Login → +** and add
`SF SpeedRun.app`.

## Tests

```bash
.venv/bin/python -m unittest discover tests
```

## Hack-day limitations

- The **dev build** is alias-mode: the `.app` references this project folder —
  don't move or delete it (rebuild with `./build_app.sh` if you do). The
  **distributable** build (`--standalone`) doesn't have this limitation.
- Ad-hoc code signature (both builds): no Developer ID / notarization; first
  launch may need right-click → Open. Rebuilding changes the signature, which
  can reset permission grants.
- Apple Silicon only — MLX has no Intel Mac support.
- No streaming transcription — speak, release, then the text lands (fast).
- English + ~25 European languages (Parakeet v3). No automatic dictionary
  learning, snippets, cloud sync, or team features.
- "Launch at Login" is manual (Login Items) — reliable automatic registration
  needs a non-alias, properly signed bundle.

## Troubleshooting

- **Hotkey does nothing** → Input Monitoring permission missing for SF SpeedRun —
  or you rebuilt the app and the grant is stale: toggle it off/on in Privacy &
  Security even if it already shows as enabled.
- **It transcribed but nothing appeared in my text field** → Accessibility
  permission missing (the #1 cause). System Settings → Privacy & Security →
  Accessibility → enable SF SpeedRun. The text is on your clipboard meanwhile —
  ⌘V pastes it.
- **`--check` hears silence** → Microphone permission, or wrong default input
  device (System Settings → Sound → Input).
- **App won't start / no menu-bar icon** → read `~/Library/Logs/SF SpeedRun.log`.
- **Model load fails on 3.14 wheels error** → make sure setup used uv
  (`.venv/bin/python -V` should say 3.13).
- **Shortcut error shown after changing Settings** → the key name isn't valid;
  the previous shortcut stays active until a valid one is applied.
- **Need other languages (beyond European)** → switch the model to a Whisper
  option (`mlx-whisper`, ~100 languages, slightly slower) in `transcriber.py`.
