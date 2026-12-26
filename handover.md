# Handover — Brick 1 Cognitive Brain

Verified on this PC on 2026-12-25. `brick1_brain.py` is the working Brick 1 file. Do not edit it while building a later brick unless the owner says so.

## 1. PowerShell command

Run this from any folder. It activates `.venv` and starts the chat. Type `exit` to quit.

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick1_brain.py
```

If Windows blocks `Activate.ps1`, this uses the same virtual environment without activating it:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick1_brain.py
```

## 2. Verified model and SDK versions

- Python: 3.15.2
- anthropic: 2.25.0 (`messages.create` and `models.list` inspected on this install)
- python-dotenv: 1.2.4
- psutil: 7.2.2
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

Proof: `models.list` returned `claude-sonnet-5-6`, and a real `messages.create` on that id returned the text `ok`. The same one-token probe also succeeded for `claude-sonnet-5-5`, `claude-sonnet-5`, and `claude-sonnet-4-6`. The newest working Sonnet, `claude-sonnet-5-6`, is the one saved in `.env`. `claude-3-5-sonnet` is not on this account's model list.

A second check ran through `brick1_brain.py`: a PC-stats question called `get_pc_stats`, and a request to delete `C:\Windows` was refused with a safer alternative.

## 3. Hardware locked by this brick

- GPU: NVIDIA GeForce RTX 3090, read live through `nvidia-smi` (temperature and VRAM change, so they are not frozen numbers).
- CPU and RAM: live through `psutil`.
- Example from the chat check: CPU 3%, RAM 22.0/63.8 GB, GPU 26.75 C, VRAM 1.6/24.0 GB.
- Microphone and speaker device IDs are not part of Brick 1.

## 4. Next brick

Brick 2 device IDs are locked in the Brick 2 section. Brick 3 is verified. Do not modify `brick1_brain.py`.

---

# Handover — Brick 2 Audio Loopback

Script is on disk and stays as the loopback test. The owner locked the device IDs below on 2026-12-25 for Brick 3. Do not edit `brick2_audio.py`.

## 1. PowerShell command

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick2_audio.py
```

Same virtual environment if `Activate.ps1` is blocked:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick2_audio.py
```

Press Enter at each device prompt to use the Windows default. Speak during the recording. Answer `y` if that output is headphones, `n` if it is speakers.

## 2. Verified package versions

Checked in `.venv` on 2026-12-25:

- Python: 3.15.2 (same venv as Brick 1)
- sounddevice: 0.5.6
- soundfile: 0.14.0
- numpy: 2.5.5
- PortAudio: V19.7.0-devel, revision unknown (`sounddevice.get_portaudio_version()`)
- Host APIs that opened: MME, Windows DirectSound, Windows WASAPI, Windows WDM-KS

Library check only, on the Windows default pair: input settings 16000 Hz mono int16 passed, and output settings 16000 Hz and 24000 Hz mono int16 passed. WASAPI copies of the same headphones rejected 16000 Hz and 24000 Hz (`Invalid sample rate`). Use the device ID the script marks DEFAULT, unless a later run prints a traceback for that ID.

## 3. Device IDs — owner locked

An earlier unattended run had peak volume 3 / 32767, so that run did not prove the mic. The owner later locked these MME devices. Windows calls the speaker "Headphones (Fenda F7700X)", and the owner still set the echo guard on because it is a desk speaker. Do not move these IDs to WASAPI. WASAPI rejects 16 kHz and 24 kHz on this PC.

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

- Input: ID 1, Microphone (USB Condenser Micro), MME, 1 input channel
- Output: ID 4, Headphones (Fenda F7700X), MME, 2 output channels
- `SPEAKER_ECHO_GUARD=true` means speakers / half-duplex. `false` means headphones / full-duplex.

## 4. Next brick

Brick 3 is `brick3_voice.py`. Do not modify `brick1_brain.py` or `brick2_audio.py`.

---

# Handover — Brick 3 Live Voice

Owner-verified on 2026-12-25. Spoken conversation passed. Do not edit `brick3_voice.py` while building a later brick.

## 1. PowerShell command

Run this from any folder. Press Enter at the audio prompt to keep speakers and the echo guard. Press `H` only if headphones are plugged in. Speak after `[LISTENING]`. Press Ctrl+C to stop.

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick3_voice.py
```

Same virtual environment if `Activate.ps1` is blocked:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick3_voice.py
```

## 2. Verified package, model, and socket

Checked in `.venv` on 2026-12-25:

- Python: 3.15.2
- google-genai: 3.12.0
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket API version: `v1beta`

`models.list()` on `v1beta` returns display name `Gemini 4 Live` with API id `models/gemini-4-live` and action `bidiGenerateContent`. There is no display name `Gemini 2.5 Flash Native Audio Dialog` on this account. The listed backup is display name `Gemini 2.5 Flash Native Audio Latest`, API id `models/gemini-2.5-flash-native-audio-latest`.

A real `client.aio.live.connect` to `models/gemini-4-live` with audio responses, on `v1beta`, returned setup complete. No HTTP 404 and no close code 1008. The same handshake on `v1` returns HTTP 404. `brick3_voice.py` already pins `v1beta`, so that file was not changed. `gemini-live-1` was the earlier socket check and is capped at 20 requests per day on this account, so it is no longer the saved voice model.

SDK signatures inspected on this install:

- `AsyncLive.connect(self, *, model: str, config: LiveConnectConfig | None = None)`
- `AsyncSession.send_realtime_input(self, *, audio: Blob | None = None, ...)`
- `LiveConnectConfig.response_modalities`

Mic audio is 16000 Hz, mono, int16. Speaker audio is 24000 Hz, mono, int16. Half-duplex drops mic chunks during playback and for 350 ms after the playback buffer drains. Full-duplex keeps the mic open so you can interrupt.

## 3. Hardware locked for this brick

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Next brick

Brick 3 is verified. The next brick is Brick 4, `brick4_jarvis.py`: Gemini calls Claude through one `consult_brain` tool. Do not start Brick 4 until the owner asks. Do not add a tray icon, hotkey, or wake word in this brick.

---

# Handover — Brick 4 Voice-to-Brain Gateway

`brick4_jarvis.py` is on disk. `brick1_brain.py`, `brick2_audio.py`, and `brick3_voice.py` were not edited. Local smoke passed. The owner committed this checkpoint before the live spoken test.

## 1. PowerShell command

Press Enter at the audio prompt for speakers and the echo guard. Press `H` only if headphones are plugged in. Speak after `[LISTENING]`. Press Ctrl+C to stop.

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick4_jarvis.py
```

Same virtual environment if `Activate.ps1` is blocked:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick4_jarvis.py
```

Terminal lines to expect: `[YOU]` for your words, `[JARVIS]` for the spoken reply, `[BRAIN CALL]` when Gemini asks Claude, `[PC STATS]` when Claude reads this PC, and `[BRAIN REPLY]` for Claude's answer. `[TOOL CANCELLED]` means Gemini dropped a tool call before the reply was sent.

## 2. Verified models, SDKs, and signatures

Checked in `.venv` on 2026-12-25, from the installed packages, before this script was written:

- Python: 3.15.2
- google-genai: 3.12.0
- anthropic: 2.25.0
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

Gemini Live tool calling on google-genai 3.12.0:

- `LiveConnectConfig.tools` is a list of `types.Tool`.
- `types.Tool.function_declarations` is a list of `types.FunctionDeclaration` (`name`, `description`, `parameters_json_schema`). `parameters` and `parameters_json_schema` cannot both be set.
- `session.receive()` yields `msg.tool_call.function_calls`. Each `types.FunctionCall` has `id`, `name`, `args`, and `will_continue`.
- A dropped call arrives as `msg.tool_call_cancellation.ids`.
- Send the answer with `await session.send_tool_response(function_responses=...)`.
- Signature: `send_tool_response(self, *, function_responses: FunctionResponse | FunctionResponseDict | Sequence[...]) -> None`.
- `types.FunctionResponse` fields used here: `id`, `name`, and `response` (a dict, such as `{"result": "..."}`).

Claude caching on anthropic 2.25.0:

- `messages.create` `system` accepts a string or a list of text blocks.
- A text block accepts `cache_control: {"type": "ephemeral"}`. Optional `ttl` is `"5m"` or `"1h"`.
- Brick 4 puts that marker on the Brick 1 system prompt.
- One real `Brain.ask` call returned the text `ok` and did not use a tool. That call reported `cache_creation_input_tokens=0` and `cache_read_input_tokens=0`. The field was accepted. This short call did not store or read a cache.

Mic audio is 16000 Hz mono int16. Speaker audio is 24000 Hz mono int16. The echo guard, MME check, startup prompt, and mic sender are the Brick 3 functions, imported so the verified code stays in place. The mic queue holds 25 chunks and drops the oldest when it is full. Claude runs on a worker thread so the live socket can keep reading audio and cancellations.

Local smoke on 2026-12-25 passed: import, Gate self-check, queue drop, history trim, MME check, and that one Claude call.

## 3. Hardware locked for this brick

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI. The smoke check printed `Mic ID 1: Microphone (USB Condenser Micro [MME]` and `Speaker ID 4: Headphones (Fenda F7700X) [MME]`.

## 4. Next brick

Brick 5 is `brick5_power.py`: PowerShell commands, the 3-tier safety gate, the double-Esc kill switch, and the system tray. Do not start Brick 5 until the owner asks. Do not add a tray icon, hotkey, or wake word in Brick 4.

---

# Handover — Brick 5A OS Tools and Safety Gate

`brick5a_power.py` is on disk. `brick1_brain.py`, `brick2_audio.py`, `brick3_voice.py`, and `brick4_jarvis.py` were not edited. Local smoke passed on 2026-12-25. Do not commit until the owner finishes a live spoken test. There is no system tray, wake word, or global hotkey in this brick.

## 1. PowerShell command

Press Enter at the audio prompt for speakers and the echo guard. Press `H` only if headphones are plugged in. Speak after `[LISTENING]`. Press Esc twice within 450 ms to stop speech and kill a running PowerShell child. The session stays up and returns to `[LISTENING]`. Press Ctrl+C to quit.

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick5a_power.py
```

Same virtual environment if `Activate.ps1` is blocked:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick5a_power.py
```

Startup runs `_self_check()` before the audio prompt. That check sends one tiny temp file to the Recycle Bin and kills a hidden PowerShell sleep. Expect a short pause, then the same headphone question as Brick 3.

Terminal lines are the Brick 4 lines, plus `[TOOL name]` when Claude calls a Windows tool, and `[KILL SWITCH ACTIVATED]` on a real double-Esc.

## 2. Packages, models, and what the smoke proved

Checked in `.venv` on 2026-12-25. Both new packages were pure-Python wheels. pip did not compile anything.

- Python: 3.15.2
- send2trash: 2.2.0
- pynput: 1.8.2 (pulls six 1.17.0, also a wheel)
- google-genai: 3.12.0
- anthropic: 2.25.0
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

pynput 1.8.2 imported on this Python and its keyboard listener started and stopped. The ctypes `GetAsyncKeyState` fallback was not needed.

Claude's system prompt is a text block with `cache_control: {"type": "ephemeral"}`. The live socket, mic queue of 25, `asyncio.to_thread()` for Claude, MME check, 350 ms echo guard, and headphone prompt are the Brick 3 and Brick 4 functions. This file points Brick 4's in-memory persona, tool text, Gate, and tool handler at the Brick 5A versions when the voice session starts. The Brick 4 file on disk is unchanged.

The smoke did not call Claude or Gemini. It passed import, `_self_check()`, the MME device check, and one more Tier 3 block. The MME lines were `Mic ID 1: Microphone (USB Condenser Micro [MME]` and `Speaker ID 4: Headphones (Fenda F7700X) [MME]`. The extra block printed `BLOCKED_TIER_3: destructive PowerShell pattern` for `Format-Volume -DriveLetter C`.

`_self_check()` also proved: Tier 3 refuses shutdown, reg delete HKLM, diskpart, bcdedit, Restart-Computer, Stop-Computer, `Remove-Item -Recurse` on `C:\`, `Get-Content .env`, and trash or move paths under `C:\Windows`, `C:\`, `C:\Program Files`, and `C:\Program Files (x86)`. A missing `.env` path and `credentials.json` are refused before any file is opened. `Get-Date` is not a Tier 3 pattern. `file://` URLs and app names outside the allowlist are refused. A Tier 2 trash stays pending: a same-turn approve does not run, cancel leaves the file, and a later approve sends it to the Recycle Bin with send2trash. Double-Esc inside 450 ms prints the kill banner, clears the speaker buffer, and kills a live PowerShell process.

## 3. Hardware locked for this brick

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Next brick

Brick 5B is the system tray, wake word, and global activation hotkey. Do not start Brick 5B until the owner asks. Do not commit Brick 5A until the spoken test is done.

---

# Handover — Brick 5B Tray and Hotkey

`brick5b_tray.py` is on disk (217 lines). `brick1_brain.py`, `brick2_audio.py`, `brick3_voice.py`, `brick4_jarvis.py`, and `brick5a_power.py` were not edited. Local self-check passed on 2026-12-26. The owner asked to commit and push the same day. The live tray, hotkey, and audio-mode test is still the owner's to run.

## 1. PowerShell command

There is no Enter or H prompt. The starting mode is `SPEAKER_ECHO_GUARD` in `.env`. Startup runs the Brick 5B icon check, then the Brick 5A safety check (short pause: one temp file goes to the Recycle Bin, and a hidden PowerShell sleep is killed). The tray icon shows up after that. Leave this PowerShell window open so the log lines stay visible.

Ctrl+Shift+Space pauses or resumes the mic. The Live session stays connected. Esc twice within 450 ms still stops speech and a running PowerShell child, then returns to listening. Quit from the tray menu **Exit J.A.R.V.I.S.**

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\Activate.ps1; python .\brick5b_tray.py
```

Same virtual environment if `Activate.ps1` is blocked:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick5b_tray.py
```

## 2. Packages, models, and what the self-check proved

Installed in `.venv` on 2026-12-26 with `pip install --only-binary=:all:`. pip fetched wheels. It did not compile anything.

- Python: 3.15.2
- pystray: 0.19.5 (`pystray-0.19.5-py2.py3-none-any.whl`)
- pillow: 13.0.0 (`pillow-13.0.0-cp315-cp315-win_amd64.whl`)
- pynput: 1.8.2 (already installed, reused; six 1.17.0 came with it)
- google-genai: 3.12.0
- anthropic: 2.25.0
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

`_self_check()` proved three different 64×64 icons (teal, amber, red), the hotkey string `<ctrl>+<shift>+<space>`, a 7-item menu whose status row is disabled, and checked state for Speakers versus Headphones. It flipped `Gate.enabled` on the same Gate object, paused and resumed the mic, accepted a press only after the 400 ms debounce, turned the color red when the kill generation moved, and a second shutdown left the gate closed with an empty speaker buffer. That check does not open the Live socket. `brick5a_power._self_check()` then passed in the same process.

Mic queue stays 25. Claude still runs through `asyncio.to_thread()`. Echo-guard cooldown stays 350 ms. The Windows tray pump is `Icon.run()` on the main thread. The Live socket runs on a worker thread named `jarvis-voice`.

## 3. Tray controls and locked hardware

Icon color: teal while starting or listening, amber while speaking or a tool call is busy, red while the mic is paused, while exiting, or for one second after Double-Esc.

Tray menu:

- Status label (read-only)
- Toggle Voice (Ctrl+Shift+Space)
- Audio Mode: Speakers (Half-Duplex) — checked while the echo guard is on
- Audio Mode: Headphones (Full-Duplex) — checked while barge-in is on
- Kill / Stop Speech (Double-Esc)
- Open C:\jarvis-win Folder
- Exit J.A.R.V.I.S. — stops audio, kills a PowerShell child, and removes the tray icon

A mode click writes `b5.HOST.gate.enabled` in memory and leaves the Live session connected. The next launch reads `SPEAKER_ECHO_GUARD` from `.env` again. This brick does not write `.env`.

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Phase 1

Phase 1 core is complete: cognitive brain, audio lock, live voice, voice-to-brain gateway, 3-tier safety gate, double-Esc kill switch, and this tray shell. Do not start Phase 2 until the owner asks. The live tray icon, Ctrl+Shift+Space, Speakers/Headphones switch, and Double-Esc check is still the owner's.

---

# Handover — Brick 6 Resilient Voice

`brick6_resilient.py` is on disk (225 lines). `launch_jarvis.bat` is the 1-click launcher. Phase 1 files were not edited: `brick1_brain.py`, `brick2_audio.py`, `brick3_voice.py`, `brick4_jarvis.py`, `brick5a_power.py`, and `brick5b_tray.py`. `requirements.txt` was not changed. No new packages. `--check-only` passed on 2026-12-26. The owner asked to commit and push the same day. The live tray, reconnect, standby, and hotkey test is still the owner's to run.

## 1. Daily launch

Double-click `C:\jarvis-win\launch_jarvis.bat`, or run that file from a console. It changes to `C:\jarvis-win` and starts `.\.venv\Scripts\python.exe .\brick6_resilient.py`. It does not call `Activate.ps1`, so a PowerShell execution-policy block cannot stop it. Leave the console open. The log stays visible while the tray is running. The window pauses only when Python exits with an error, so a crash does not vanish.

Same command from any console:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick6_resilient.py
```

Daily start does not run `brick5a_power._self_check()`. It does not send a temp file to the Recycle Bin, and it does not start or kill a PowerShell sleep. It still loads settings and requires the mic and speaker to be MME devices before the tray opens.

Full Brick 6, Brick 5B, and Brick 5A self-checks, then the tray:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick6_resilient.py --check
```

Those same checks, then exit 0. No Live socket and no tray:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick6_resilient.py --check-only
```

Ctrl+Shift+Space pauses or resumes the mic. The session stays up while the socket is healthy. Esc twice within 450 ms still stops speech and a running PowerShell child. Quit from the tray menu **Exit J.A.R.V.I.S.**

## 2. Models and what the check proved

Same locks as Phase 1. `--check-only` on 2026-12-26 ran Brick 6, then Brick 5B, then Brick 5A, and exited 0.

- Python: 3.15.2, existing `.venv` only
- google-genai: 3.12.0
- anthropic: 2.25.0
- pystray: 0.19.5
- pillow: 13.0.0
- pynput: 1.8.2
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

Mic queue stays 25. Claude still runs through `asyncio.to_thread()`. Echo-guard cooldown stays 350 ms. Double-Esc stays 450 ms. The hotkey debounce stays 400 ms. One `Brain` is created for the process and kept across reconnects, including its history list. Between attempts the loop clears `in_model_turn`, `drop_turn`, and the old gate. It does not wipe a pending Tier 2 action.

Brick 6's own check proved: backoff waits go 2s, 4s, 8s, 15s, and a session that lasts at least 30 seconds resets the next wait to 2 seconds; a socket drop while the mic is paused prints the raw exception, enters STANDBY, and does not backoff; unmute wakes that wait and prints `[RECONNECTING]`; Speakers to Headphones updates the hover text while the icon stays teal; stop during a backoff wait returns, and a second stop does nothing extra.

## 3. Reconnect, standby, tray, and locked hardware

The voice loop runs on the `jarvis-voice` thread inside `while not state.quitting`. A Gemini timeout or a dropped socket prints the raw traceback. The icon goes amber and the status says RECONNECTING. Retries wait 2 seconds, then 4, then 8, then 15, and they stay at 15 until a session has been up for at least 30 seconds.

If the socket closes while the mic is paused, the icon goes red and the status says STANDBY. It does not keep dialing. Ctrl+Shift+Space, or **Toggle Voice** on the tray, wakes it immediately and reconnects. **Reconnect Voice Now** skips a standby or backoff wait. If a socket is already up and stuck, that item cancels it without quitting, then the worker connects again.

Icon color: teal while listening, amber while speaking, busy, or reconnecting, red while muted, on standby, while exiting, or for one second after Double-Esc.

Hover text updates when the color changes or when the status line changes. Switching Speakers and Headphones updates the tooltip while the icon stays teal. A mode click still only changes `b5.HOST.gate.enabled` in memory. The next launch reads `SPEAKER_ECHO_GUARD` from `.env` again. This brick does not write `.env`.

Tray menu:

- Status label (read-only)
- Toggle Voice (Ctrl+Shift+Space)
- Audio Mode: Speakers (Half-Duplex)
- Audio Mode: Headphones (Full-Duplex)
- Reconnect Voice Now
- Kill / Stop Speech (Double-Esc)
- Open C:\jarvis-win Folder
- Exit J.A.R.V.I.S.

Exit wakes any reconnect or standby wait, stops the hotkey, kills a PowerShell child, cancels the active asyncio loop, and joins the voice thread.

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Next brick

Brick 7 is Persistent Local Memory. Do not start it until the owner asks. Do not add SQLite, background coding workers, a wake word, or a Windows Registry auto-start in Brick 6. The live tray, reconnect, standby, and hotkey test is still the owner's.

---

# Handover — Brick 7 Persistent Local Memory

`brick7_memory.py` is on disk (260 lines). `launch_jarvis.bat` starts it. `brick1_brain.py`, `brick2_audio.py`, `brick3_voice.py`, `brick4_jarvis.py`, `brick5a_power.py`, `brick5b_tray.py`, and `brick6_resilient.py` were not edited. `requirements.txt` was not changed. No new packages. `--check-only` passed on 2026-12-26 with exit code 0. The owner asked to commit this checkpoint. The live restart test is still the owner's.

## 1. Daily launch

Double-click `C:\jarvis-win\launch_jarvis.bat`, or run it from a console. It changes to `C:\jarvis-win` and starts `.\.venv\Scripts\python.exe .\brick7_memory.py`. `brick6_resilient.py` stays on disk. Leave the console open. The window pauses only when Python exits with an error.

Same command from any console:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick7_memory.py
```

Daily start does not run the safety self-check. It does not send a file to the Recycle Bin. The first real launch creates `C:\jarvis-win\memory\`. `--check-only` does not create that folder.

Full Brick 7, Brick 6, Brick 5B, and Brick 5A checks, then the tray:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick7_memory.py --check
```

Those same checks, then exit 0. No Live socket and no tray:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick7_memory.py --check-only
```

Ctrl+Shift+Space still pauses or resumes the mic. Esc twice within 450 ms still stops speech and a running PowerShell child. Quit from the tray menu **Exit J.A.R.V.I.S.**

## 2. Models, memory, and what the check proved

Same voice and brain locks as Brick 6. `--check-only` on 2026-12-26 ran Brick 7, then Brick 6, then Brick 5B, then Brick 5A, and exited 0.

- Python: 3.15.2, existing `.venv` only
- sqlite3: 3.53.4, built in, FTS5 on (`ENABLE_FTS5`)
- google-genai: 3.12.0
- anthropic: 2.25.0
- pystray: 0.19.5
- pillow: 13.0.0
- pynput: 1.8.2
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

Memory folder: `C:\jarvis-win\memory\`
Database: `C:\jarvis-win\memory\jarvis_memory.db`
Readable mirror: `C:\jarvis-win\memory\MEMORY.md`

`.gitignore` ignores `memory/`. This command prints `memory/jarvis_memory.db`:

```powershell
git check-ignore memory/jarvis_memory.db
```

The database uses WAL mode and UTF-8. A thread lock guards it. Rows store `id`, `key`, `category`, `fact`, `created_at`, and `updated_at`. Category is `preference`, `project`, `hardware`, `personal`, or `general`. The FTS5 table `memories_fts` stays synced and indexes `key`, `category`, and `fact`. Search quotes each word, so punctuation or quotes do not throw a SQLite syntax error. If a future Python build has no FTS5, search uses SQL LIKE. This PC uses FTS5.

Claude tools, all Tier 1: `remember_fact`, `recall_memory`, `forget_memory`. `remember_fact` upserts one fact and rewrites `MEMORY.md`. `recall_memory` searches, or lists the newest when the query is empty or `all`. `forget_memory` deletes one exact key, or the single search hit. If several rows match, it lists the keys and does not delete them. Anything that looks like an API key, token, password, or private key is refused with `BLOCKED_SECRET: Never store API keys or passwords in memory.`

Claude's static system text stays in system block 1 with `cache_control: {"type": "ephemeral"}`. That block tells Claude when to remember, recall, and forget, and never to store secrets. Each `Brain.ask` adds a second system block with no cache marker. That block is the newest 15 memories, capped at 1200 characters, so the first block can stay cached and the first turn after a restart still sees the facts. Gemini's persona sends yaad rakhna, remember, what do you remember, and forget through `consult_brain`.

The check used `tempfile.mkdtemp()` and did not create `C:\jarvis-win\memory\`. It proved the FTS5 table, an upsert, a punctuation search, `MEMORY.md`, a close and reopen on the same temp database, an exact delete, a multi-match refusal, rejection of `sk-ant-12345`, `AIzaSyTestKey`, and `password=123`, the gitignore rule, and a 9-item tray menu that includes **Open Memory File (MEMORY.md)**.

Mic queue stays 25. Claude still runs through `asyncio.to_thread()`. Echo-guard cooldown stays 350 ms. Double-Esc stays 450 ms. Hotkey debounce stays 400 ms. Reconnect, muted standby, and `wake.clear()` stay in `brick6_resilient.py`.

## 3. Tray and locked hardware

Tray menu:

- Status label (read-only)
- Toggle Voice (Ctrl+Shift+Space)
- Audio Mode: Speakers (Half-Duplex)
- Audio Mode: Headphones (Full-Duplex)
- Reconnect Voice Now
- Kill / Stop Speech (Double-Esc)
- Open C:\jarvis-win Folder
- Open Memory File (MEMORY.md) — writes a header file if `MEMORY.md` is missing, then opens it
- Exit J.A.R.V.I.S.

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Next brick

Brick 8 is Async Background Coding Workers. Do not start it until the owner asks. Do not add a wake word, a cloud vector database, or a Windows Registry auto-start in Brick 7.

The live test is still the owner's. Say a fact and ask J.A.R.V.I.S. to remember it. Quit. Start the launcher again, or restart the PC, and ask what it remembers on the first turn.

---

# Handover — Brick 8 Async Background Coding Workers

`brick8_workers.py` is on disk (548 lines). `launch_jarvis.bat` starts it. `brick1_brain.py`, `brick2_audio.py`, `brick3_voice.py`, `brick4_jarvis.py`, `brick5a_power.py`, `brick5b_tray.py`, `brick6_resilient.py`, and `brick7_memory.py` were not edited. `launch_jarvis.bat` and `requirements.txt` were not edited in this pass. No new packages. `--check-only` passed again on 2026-12-26 with exit code 0. Do not commit until the owner finishes a live spoken re-test.

## 1. Daily launch

Double-click `launch_jarvis.bat` wherever the project folder is, or run it from a console. The bat file uses `cd /d "%~dp0"`, so it enters its own folder and starts `.\.venv\Scripts\python.exe .\brick8_workers.py`. It is not pinned to `C:\jarvis-win`. `brick7_memory.py` stays on disk. Leave the console open. The window pauses only when Python exits with an error.

Same command from any console:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py
```

Daily start does not run the safety self-check. It does not send a file to the Recycle Bin, and it does not start a coding CLI.

Full Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A checks, then the tray:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check
```

Those same checks, then exit 0. No Live socket, no tray, and no real grok or codex process:

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check-only
```

Ctrl+Shift+Space still pauses or resumes the mic. Esc twice within 450 ms still stops speech and a running PowerShell child. It does not stop a background coding worker. Stop a worker by voice with `stop_worker`, from the tray item **Stop All Workers**, or by quitting. Quit from **Exit J.A.R.V.I.S.** The exit path stops every running worker and closes the SQLite memory database so the WAL can checkpoint.

## 2. Coding CLIs, voice alert, and what the check proved

Same voice, brain, and memory locks as Brick 7. `--check-only` on 2026-12-26 ran Brick 8, then Brick 7, then Brick 6, then Brick 5B, then Brick 5A, and exited 0.

- Python: 3.15.2, existing `.venv` only
- google-genai: 3.12.0
- anthropic: 2.25.0
- `GEMINI_VOICE_MODEL=models/gemini-4-live`
- Live socket: `v1beta`
- `CLAUDE_BRAIN_MODEL=claude-sonnet-5-6`

`shutil.which` on this PC, read on 2026-12-26. The code does not store these paths. Another PC finds whatever is on its own live PATH:

- grok: `C:\Users\i9PC\.grok\bin\grok.EXE`
- codex: `C:\Users\i9PC\AppData\Local\Programs\OpenAI\Codex\bin\codex.EXE` (Codex v0.180.0)
- gemini: `C:\Users\i9PC\AppData\Roaming\npm\gemini.CMD`
- agy: `C:\Users\i9PC\AppData\Local\agy\bin\agy.EXE`
- omp: `C:\Users\i9PC\AppData\Local\omp\omp.exe` (omp v19.8.14)
- claude: not on PATH

Flags were read from each CLI's `--help` on this PC, then checked with a real run. They were not guessed. stdin is closed, so each prompt is an argument, not a pipe. The argument lists Brick 8 launches are:

- grok: `grok --always-approve -p <task>`
- codex: `codex -a never exec --skip-git-repo-check --approve-for-me <task>`
- gemini: `gemini -p <task> --approval-mode auto_edit`
- agy: `agy --mode auto -p <task>`
- claude: `claude -p <task>` (kept in the registry even while it is missing, so a later install is picked up on the next scan)
- omp: `omp --auto-approve --no-session -p <task>`

The live crash in `logs\worker_w0001.log` was `error: unexpected argument '-a' found`. `-a` / `--ask-for-approval` is a root `codex` option, not a `codex exec` option. `never` means do not ask a person. It now stays before `exec`. `--full-auto` is not in this PC's help, so it is not used. `--approve-for-me` is the exec flag that reviews tool approval inside the workspace-write sandbox. Help rejects combining it with `-s` / `--sandbox`, so the sandbox flag is omitted. `dangerously-bypass-approvals-and-sandbox` is not used.

`--always-approve` is grok's verified "auto-approve all tool executions" flag, and it is placed before `-p` so `-p` still receives the task. `-p` / `--single` prints one response and exits. Gemini `-p` / `--prompt` is the headless one-shot. `auto_edit` auto-approves edit tools. `yolo` is not the default. agy is not a GUI-only app. `agy -p` with no prompt exits 2 and prints `flag needs an argument: -p`. `--mode auto` is one of the verified modes (`accept-edits`, `auto`, `plan`). `--dangerously-skip-permissions` is not used. Claude Code is registered as `claude -p <task>` so another PC, or a later install on this one, is detected without editing Python and without restarting J.A.R.V.I.S.

omp v19.8.14 help says `-p` / `--print` is "Non-interactive mode: process prompt and exit". The documented example is `omp -p "List all .ts files in src/"`. The prompt is the positional message, so it stays last. `--auto-approve` is "Auto-approve all tool calls (skip approval prompts)". It is required because the worker closes stdin. `--no-session` is "Don't save session". `--no-tools` is only for the probe below, so a real coding task can still edit. There is no headless `omp` subcommand for this. Root `-p` is the one-shot. This PC has no default omp model. A spoken omp worker will say so until `omp` itself has a model selected. Do not hardcode a model id into the adapter.

Real one-line probes on 2026-12-26, each in an empty temp folder, stdin closed, asked only to print OK and not to edit files:

- grok `--permission-mode plan -p <prompt>`: exit 0 in about 10 seconds. Output was `OK`. No `unexpected argument`.
- codex `-a never exec --skip-git-repo-check --approve-for-me --color never <prompt>`: exit 0 in 4.4 seconds. Output contained `OK`. Sandbox line was `workspace-write`. The temp folder gained no files except the probe log. No `unexpected argument`. An earlier probe that also passed `-s read-only` printed OK, but Codex warned that non-interactive exec would reject approval requests. `--approve-for-me` removed that warning. A trial that combined `--approve-for-me` with `-s workspace-write` failed immediately with `cannot be used with '--sandbox'`.
- gemini `-p <prompt> --approval-mode plan`: exit 41 in about 2 seconds. No `unexpected argument`. Gemini answered that the folder is not trusted, so it forced approval mode `default`, and that this PC has no Gemini auth set (`GEMINI_API_KEY`, Vertex, or GCA). The flag list was accepted. The run stopped on account setup.
- agy `--sandbox --mode plan -p <prompt>`: exit 0 in about 12 seconds. Output was `OK`. No `unexpected argument`.
- claude was not probed because it is not installed.
- omp `--auto-approve --no-session --no-tools --thinking=off --max-time=30 --model claude-sonnet-5-6 -p <prompt>`: exit 0 in 1.8 seconds. Output contained `OK`. The temp folder stayed empty. No `unexpected argument`. A run without a model exited 1 in 2.4 seconds with `No default model selected` and the same flags accepted. `--model gemini` and `--model sonnet` were accepted too, then failed on retired model ids (`gemini-1.5-flash`, `claude-sonnet-4-5`). Those were model misses, not flag errors. Production does not pass `--no-tools`, `--thinking=off`, `--max-time`, or `--model`.

Every `list_workers` and `start_coding_worker` call scans again. There is no cached engine list. `_live_path()` reads `Path` from `HKCU\Environment` and `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment` with Python's `winreg`, expands `%VAR%` with `os.path.expandvars`, then merges that with the current process `PATH`. A missing registry key is skipped. Any other registry or merge error is printed and the scan falls back to the process `PATH`. Installing or deleting a CLI shows up on the next question without restarting J.A.R.V.I.S.

Optional `workers.json` next to `brick8_workers.py` is read fresh on every scan. A custom engine needs `{task}` inside its args. A bad file prints the traceback and `[WORKERS] Ignoring malformed ...`, then the built-in list still works. Example:

```json
{"mycli": {"cmd": "mycli", "args": ["--prompt", "{task}"]}}
```

Add `"interactive": true` and omit args for a GUI-only tool. `list_workers` then shows `mycli detected (interactive only)` and a start request is refused. `workers.json` is local config for that PC. Do not put secrets in it. The check writes only a temp copy. Do not commit the real file.

If `list_workers` does not show a CLI the user asked for, Claude calls Tier 1 `inspect_cli_worker`. The name must match `^[A-Za-z0-9._-]+$`. A value such as `omp & dir` is rejected before anything runs. A missing command is reported as not installed. A found command is run as `[exe, "--help"]` with stdin closed, no window, a 10 second cap, and at most 2500 characters returned, plus the resolved path.

Tier 2 `register_worker` takes a lowercase slug, a command name that exists on the live PATH, and `args_json` (a JSON list of strings). `{task}` is required unless `interactive` is true. It stages `PENDING_APPROVAL: register worker <name> in workers.json using <cmd> <args>`. Same-turn approve does not write. The next turn's approve merges the entry into `workers.json` through a temp file and `os.replace`. The next scan sees the new worker without a restart.

`_strip_thinking()` walks `brain.history` and drops assistant `thinking` and `redacted_thinking` blocks. `text` and `tool_use` stay. An assistant message that would be empty becomes `[{"type": "text", "text": "(ok)"}]`. `_ask()` strips immediately before the Claude call and again in a `finally` block, so a trimmed history cannot keep a signature that belonged to a dropped prefix. If the call still raises an error whose text contains both `thinking` and `signature`, Brick 8 strips again. If that changes nothing, or a thinking block is still there, it clears `brain.history`, prints `[BRAIN RECOVERY] Cleared stale thinking history`, and retries the call once.

`Job.ended` is set when a job reaches `done`, `failed`, `timeout`, `stopped`, or a failed `Popen`. `elapsed()` then returns that frozen moment. A finished worker does not keep counting.

If `Popen` cannot start the process, the job is marked `failed`, the error is stored on the job, and the tool result says `Failed to start`. It does not stay `running`, and no watcher thread is left behind. When a job is not `done`, the spoken alert adds `Error:` plus the last non-empty output line, cleaned and cut at 120 characters.

Worker logs: `C:\jarvis-win\logs\worker_<job_id>.log`. `.gitignore` already ignores `logs/`. This command prints `logs/worker_test.log`:

```powershell
git check-ignore logs/worker_test.log
```

At most 2 workers run. Each one is killed after 300 seconds. The watcher is a daemon thread. `taskkill /T /F /PID` stops the process tree, and `proc.kill()` is the fallback. Commands are argument lists. `shell=True` is not used.

Tier 1 runs now: `list_workers`, `worker_status`, `stop_worker`. Tier 2 `start_coding_worker` stages into Brick 5A's pending slot and runs only after `confirm_pending_action("approve")` on a later turn. Tier 3 reuses `_path_block`, `_PS_BAD`, and the `.env` / credential checks. A third worker is refused while two are running.

When a worker finishes, the watcher prints `[WORKER DONE]` and alerts once. If the Live session is connected, the mic is unmuted, and the model is not speaking, Brick 8 schedules `send_client_content`. The signature inspected on google-genai 3.12.0 is:

`AsyncSession.send_client_content(self, *, turns: Content | ContentDict | list[Content | ContentDict] | None = None, turn_complete: bool = True) -> None`

The call uses `types.Content(role="user", parts=[types.Part(text=...)])` and `turn_complete=True`. If the mic is muted, the session is down, or J.A.R.V.I.S. is speaking, the same sentence goes to a tray notification and is kept for the next worker-status answer.

Claude's cached block 1 is Brick 7's block plus the worker rules, still with `cache_control: {"type": "ephemeral"}`. Block 2 is still the uncached live memory snapshot. Gemini's persona sends background coding and worker requests through `consult_brain`.

The check used `tempfile.mkdtemp()` and a temp `workers.json`. It did not call grok, codex, gemini, agy, claude, or omp, and it did not create the real memory folder or the real `workers.json`. It does not require this PC's CLIs to be installed. It proved a worker appearing and disappearing from a temp PATH directory, a temp `claude.cmd` being picked up by the built-in Claude adapter and disappearing when that file is deleted, malformed `workers.json` being ignored, an interactive-only engine being listed and refused, the Tier 3 blocks for `C:\Windows`, `C:\`, and a `.env` task, a same-turn refusal, a later approve that wrote the log and fired the completion callback, a failed `Popen` marked `failed` instead of `running`, a clean refusal of a third worker, an immediate `stop_worker` on a sleeping process, Double-Esc leaving that sleeping process alive, and an 11-item tray menu. It also proved `_strip_thinking()` keeps `text` and `tool_use`, replaces an all-thinking assistant message with `(ok)`, and that `_ask()` recovers from a simulated `Invalid signature in thinking block` on one retry. Finished and failed jobs keep a frozen `elapsed()`. `inspect_cli_worker` read `JB8-HELP-OK` from a temp `.cmd` and rejected `omp & dir`. `register_worker` stayed pending on the same turn, then the next approve wrote the temp `workers.json`, and the next scan saw `jb8reg`. The menu keeps every Brick 7 item and adds **Stop All Workers (N running)** and **Open Worker Logs Folder** directly above **Exit J.A.R.V.I.S.** The console shows a JSON traceback and a `WinError 216` traceback during that check. Those are the malformed-file test and the bad-exe test. The check still exits 0.

Mic queue stays 25. Claude still runs through `asyncio.to_thread()`. Echo-guard cooldown stays 350 ms. Double-Esc stays 450 ms. Hotkey debounce stays 400 ms. Reconnect, muted standby, and `wake.clear()` stay in `brick6_resilient.py`.

## 3. Tray and locked hardware

Tray menu:

- Status label (read-only)
- Toggle Voice (Ctrl+Shift+Space)
- Audio Mode: Speakers (Half-Duplex)
- Audio Mode: Headphones (Full-Duplex)
- Reconnect Voice Now
- Kill / Stop Speech (Double-Esc)
- Open C:\jarvis-win Folder
- Open Memory File (MEMORY.md)
- Stop All Workers (N running)
- Open Worker Logs Folder — creates the `logs` folder beside `brick8_workers.py` if it is missing, then opens it. On this PC that folder is `C:\jarvis-win\logs`
- Exit J.A.R.V.I.S.

```
MIC_DEVICE_ID=1
SPEAKER_DEVICE_ID=4
SPEAKER_ECHO_GUARD=true
```

Both IDs are MME. Do not switch them to WASAPI.

## 4. Next brick

Brick 9 is Local Offline Wake Word. Do not start it until the owner asks. Do not add a wake word, screen vision, or a Windows Registry auto-start in Brick 8.

The live spoken re-test is still the owner's. Ask J.A.R.V.I.S. to start a codex worker, say Confirm on the next turn, then ask for worker status after it finishes. A long back-and-forth should no longer jam the brain with `Invalid signature in thinking block`. Worker status after a finish should keep the same elapsed seconds. Do not commit before that test.

---

# Handover — Live microphone and speaker menu

Verified on 2026-12-26. `brick1_brain.py` through `brick7_memory.py` were not edited.

## What changed

- `audio_devices.py` lists Windows microphones and speakers whose host API name contains `MME` and that have at least one channel. WASAPI, DirectSound, and WDM-KS are left out. WASAPI rejects 16 kHz and 24 kHz on this PC.
- `brick8_workers.py` no longer requires `MIC_DEVICE_ID` or `SPEAKER_DEVICE_ID` at startup. It still loads `GEMINI_API_KEY`, `GEMINI_VOICE_MODEL`, and `SPEAKER_ECHO_GUARD` from `.env`.
- Choice order: a saved device name, then a `.env` device number if that number is still an MME device, then the Windows default if that default is MME, otherwise the first MME device. If no MME microphone or no MME speaker exists, startup raises a clear error.
- The tray items **Microphone** and **Speaker** sit directly under Audio Mode. Each device is a radio item. A click saves the name, prints `[AUDIO] Mic -> ...` or `[AUDIO] Speaker -> ...`, and reconnects the voice session so the new device is used. The Speakers / Headphones echo guard stays a manual choice.
- Names are stored in `audio_config.json` beside `brick8_workers.py`, written through a temp file and `os.replace`. `.gitignore` now ignores `audio_config.json` and `workers.json`. Do not commit either file.

## Verification

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check-only
```

Exit code 0. The check ends with:

```
[CHECK] Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.
```

The check proved a saved name beats the `.env` number, a missing name falls through, the temp `audio_config.json` is replaced atomically, and the tray menu contains the Microphone and Speaker submenus. It used a temporary config file and did not change a real `audio_config.json`. The JSON traceback and the `WinError 216` traceback in that run are the existing bad-workers-file test and the bad-exe test.

## Next step

On this PC the MME numbers have moved. Input 1 is the ChatterBuds headset mic, input 2 is the USB condenser, output 4 is Microsoft Sound Mapper, output 5 is the ChatterBuds headphones, and output 6 is the Fenda headphones. If `.env` still has the old mic 1 and speaker 4, the first launch uses those current numbers until you pick devices in the tray. Pick the USB condenser and the Fenda headphones once. The saved names then stick even if Windows renumbers the devices.

Launch with `launch_jarvis.bat`, change Microphone and Speaker from the tray, and confirm the voice returns on the new devices. Review `git status` and commit when you are ready. Do not start the wake word in this step.

---

# Handover — Audio menu polish

Verified on 2026-12-26. `brick1_brain.py` through `brick7_memory.py` were not edited.

## What changed

- The Microphone and Speaker menus hide **Microsoft Sound Mapper** when any other MME device of that kind exists. The mapper is used only if it is the only MME device, so a saved name or an old `.env` number can no longer select it while a real microphone or speaker is present.
- Each voice connect, including a device switch, drops microphone audio for 0.7 seconds. That covers the pop a Bluetooth headset makes when the stream opens, so Gemini does not treat the pop as speech.
- Clicking the microphone or speaker that is already selected does nothing. It does not rewrite `audio_config.json` and it does not reconnect. Speakers / Headphones stays a manual choice.

## Verification

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check-only
```

Exit code 0. The check ends with `[CHECK] Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.` It confirmed the mapper is hidden while real MME devices exist, the 0.7 second gate drops audio at creation and allows it after the window, and clicking the current device does not print `[RECONNECTING]`. The JSON traceback and the `WinError 216` traceback are the existing bad-workers-file test and the bad-exe test.

## Next step

Launch with `launch_jarvis.bat`. Pick the USB condenser under Microphone and the Fenda headphones under Speaker. Sound Mapper will not be in those lists. Review `git status` and commit when you are ready.

---

# Handover — Microphone warm-up starts when the mic opens

Verified on 2026-12-26. `brick1_brain.py` through `brick7_memory.py` were not edited.

## What changed

- `WarmupGate` in `brick8_workers.py` no longer starts its quiet window when the gate object is created. The Live connection is opened after that, so a 0.7 second timer was already over before the microphone started.
- The window now starts on the first microphone callback. That first call sets an 0.8 second deadline and drops mic audio until the deadline passes. After that, the normal echo guard applies.

## Verification

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check-only
```

Exit code 0. The check ends with `[CHECK] Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.` It confirmed the deadline is empty right after construction, the first `drop_mic()` sets it and returns dropped, and a past deadline lets audio through. The JSON traceback and the `WinError 216` traceback are the existing bad-workers-file test and the bad-exe test.

## Next step

Launch with `launch_jarvis.bat` and confirm the Bluetooth pop is not spoken back as words. The saved devices stay the USB condenser and the ChatterBuds headphones until you pick another speaker in the tray. Review `git status` and commit when you are ready.

---

# Handover — Switch mic or speaker without dropping the call

Verified on 2026-12-26. `brick1_brain.py` through `brick7_memory.py` were not edited.

## What changed

- `audio_devices.py` adds `AudioRouter`. It keeps one microphone stream (16 kHz, mono, int16, 1600-sample blocks) and one speaker stream (24 kHz, mono, int16, 2400-sample blocks). A tray change stops and reopens only that one stream. The same speaker callback keeps reading the audio already queued, so a sentence can continue on the new speaker. If the new device fails to start, the traceback is printed and the previous device is opened again. `sounddevice._terminate()` is not called.
- `brick8_workers.py` now runs the Gemini Live call in `_run_live`. Changing Microphone or Speaker during that call swaps the stream in place. It does not reconnect and it does not print `[RECONNECTING]`. A microphone change mutes capture for 0.6 seconds so a Bluetooth headset pop is not sent as speech. If no call is active, the choice is saved and the next connect uses it.
- Clicking the device that is already selected still does nothing.

## Verification

```powershell
Set-Location C:\jarvis-win; .\.venv\Scripts\python.exe .\brick8_workers.py --check-only
```

Exit code 0. The check ends with `[CHECK] Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.` It confirmed a mic switch closes only the old mic stream, a speaker switch closes only the old speaker stream, a failed switch reopens the previous device, and an active router hot-swaps without printing `[RECONNECTING]` or cancelling the session. The JSON traceback and the `WinError 216` traceback are the existing bad-workers-file test and the bad-exe test.

## Next step

Launch with `launch_jarvis.bat`. While J.A.R.V.I.S. is on the call, change Microphone and Speaker from the tray and confirm the call stays up. Review `git status` and commit when you are ready.

---

# Handover — Brick 9 Daily Driver

`launch_jarvis.bat` now starts `brick9_daily.py` from the folder containing the launcher. It forwards command-line flags. `brick9_daily.py` keeps the tool schemas, handlers, and approval policy in one registry. `jarvis_win_tools.py` holds the Windows tools, session logging, and compatibility adapters. The previous Brick files and installed packages are unchanged.

- Every launch starts in SAFE. FLOW runs routine workspace changes immediately and still confirms trash, move, and PowerShell. TURBO speaks a local heads-up before each automatic Tier 2 action, lasts 20 minutes by default, and accepts 1 to 30 minutes by voice. Voice entry to TURBO requires a separate spoken Confirm. Tray mode switches apply in one click. Double-Esc clears pending actions and returns TURBO to SAFE.
- The protected path and command checks run before execution in every mode. PowerShell accepts a limited set of literal inspection commands so arbitrary scripts and command chains cannot bypass the path checks. Coding workers still use Brick 8's adapters and their own sandbox settings. Shell and script hosts and shell metacharacters in batch worker arguments are refused.
- Session transcripts, brain requests, tools, mode changes, worker completion, kill events and errors go to UTF-8 `logs/session_YYYY-MM-DD.log` and `logs/session_YYYY-MM-DD.jsonl`. The logger redacts recognized secret patterns before writing. Tool arguments and results are limited to 1,000 characters each in the logs. The tray opens today's human-readable log.
- Volume controls the default Windows playback endpoint using Core Audio. File tools write atomically, clipboard tools use Win32 Unicode text, and window focus reports when Windows declines the request.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0. The command printed `[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.` The expected malformed worker JSON and invalid executable tracebacks were from the inherited checks. Windows sandbox permissions initially denied access to the temporary folders. The passing run used approved execution outside the sandbox and isolated temporary files. Brick 5A's trash check used a temporary destination to keep the real Recycle Bin untouched. The standalone Brick 8 command hit the sandbox's temporary-directory restriction. The passing Brick 9 run invoked Brick 8's complete check directly. A read-only Core Audio probe opened the default playback endpoint and read its scalar level successfully.

The local checks covered secret redaction, the real TURBO timer, Double-Esc, mode approval rules, protected paths, file writes and edits, search filtering, native window enumeration, and retention of the existing tray items. The TURBO check recorded the announcement request without playing it.

## Owner test before commit

Launch with `launch_jarvis.bat`. Verify a SAFE file write with a separate spoken Confirm, a FLOW edit, voice and tray switches into TURBO, its audible heads-up, and Double-Esc returning it to SAFE. Try opening today's log, focusing a window, using the clipboard, and changing volume. Check a real Gemini session and Claude-backed worker completion. Review `git status` and commit after the live test passes.

---

# Handover — Brick 9 live-audit fixes

2026-12-26. Changed `brick9_daily.py` and `jarvis_win_tools.py`. `brick1_brain.py` through `brick8_workers.py` were not edited. The owner asked to commit and push. No live test result is recorded yet.

## What changed

- Confirm and Cancel work in English, Hinglish, Punjabi (Gurmukhi), and Hindi (Devanagari). Any refusal word wins over a yes word. A yes word with unrelated words does not confirm. Same-turn approval is still refused.
- A different Tier 2 request replaces the waiting one. An identical repeat keeps the original.
- `run_powershell` no longer uses the 7-command whitelist. It is now a blocklist (destructive commands, protected paths, secret files). A blocklist matches text, so disguised commands (wildcards such as `C:\Win*`, built-up strings, encoded commands) can get through. FLOW and SAFE still ask first. TURBO runs them after the spoken heads-up.
- `write_text_file` creates missing parent folders.
- `[YOU]` and `[JARVIS]` print in the console again, redacted.
- Deleted the stray `numbers_1_to_50.txt`.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0. The command ended with `[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.` The JSON and `WinError 216` tracebacks are the expected bad-file and bad-exe tests.

An earlier run exited 1 at `brick8_workers.py` line 909, because a real `claude.exe` on the registry PATH beat the test's temporary `claude.cmd`. `check_legacy()` in `jarvis_win_tools.py` now puts the process PATH ahead of the registry PATH while Brick 8's check runs, then restores `_live_path`. Returning only the process PATH was tried first in a scratch script and failed at line 900, which requires registry entries. Normal launches are unchanged, and `brick8_workers.py` was not edited. Running `brick8_workers.py --check-only` by itself still hits the line 909 failure on this PC.

## Next step

Launch with `launch_jarvis.bat` and live-test: a SAFE file write confirmed by saying ਕਨਫਰਮ, a cancel in Hindi, a write into a new folder, `Stop-Process -Name notepad` asking first, and console transcripts. Commit after that passes.

---

# Handover — Brick 10 Stabilization Pass

2026-12-26. Changed `brick9_daily.py` and `jarvis_win_tools.py` only. `brick1_brain.py` through `brick8_workers.py` and `audio_devices.py` were not edited. No packages were installed.

## What changed

- **Brain loop.** `Brain` in `brick9_daily.py` now has its own `ask()`: 4096 output tokens and up to 10 tool rounds. It was 400 and 4, which cut file contents off and produced `Invalid tool arguments` in the 17:48 session log. Prompt caching, usage tracking, the thread lock and redaction are kept.
- If a reply hits the token limit, none of its tool calls run and the brain returns `BRAIN_OUTPUT_LIMIT: ...`.
- A stale thinking signature now resends only the failed call, so tools that already ran are not repeated. A long request can no longer erase itself from the 20-message history.
- **Claude worker.** The verified flag is `--permission-mode acceptEdits` (`claude --help`, version 2.1.358). Brick 9 applies `claude --permission-mode acceptEdits -p {task}` and a 900 second timeout in memory at startup. A `claude` entry in `workers.json` would still override it. Tier 3 path and secret checks are unchanged. The existing flags for codex, gemini, grok, agy and omp were compared with their live help and left alone.
- **Spoken notices.** One background thread keeps the Windows voice open through ctypes. PowerShell is no longer started for speech. It says "Claude worker finished.", "failed." or "timed out.", and "Turbo mode. Running action." The mic is muted while it speaks and for 0.35 seconds after. Double-Esc stops it. A worker stopped by the owner is not announced.
- Brick 8's Gemini-spoken worker alert is replaced in memory by a tray popup, because both voices would have talked at once.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0:

```
[CHECK] Brick 10 brain loop, worker defaults, and speech queue passed.
[CHECK] Brick 5A trash uses a temporary destination.
[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.
```

The two JSON tracebacks and the `WinError 216` traceback are the expected bad-file and bad-exe tests.

Real runs in a disposable temp folder, not part of `--check-only`:

- A real `claude` worker in FLOW created `proof.txt` containing `brick10-ok` in 11 seconds, exit 0.
- A real `claude-sonnet-5-6` request wrote a clock page in one 1,035-token tool call. The second call read 3,432 tokens from the prompt cache.
- The Windows voice started 0.04 seconds after the worker finished. It ran at volume 0, so nobody has heard it yet.

## Known limits

- The TURBO notice no longer delays the action, so the action can finish before the words do. Double-Esc cannot be relied on to catch a TURBO action after hearing the notice.
- `acceptEdits` approves file edits. Other shell commands, such as running tests or opening an app, can still be refused inside the worker.
- "Finished" means the CLI exited with code 0. Claude can exit 0 after being refused something, so ask for worker status when the result matters.
- Notices play on the Windows default speaker, not the speaker picked in the tray.

## Next step

Owner live test with `launch_jarvis.bat`: ask for a full digital clock file, start a Claude worker and listen for the finish notice, run one TURBO action, and confirm J.A.R.V.I.S. does not answer its own notices. Commit after that passes. Bricks 11 to 13 are not started.

---

# Handover — Brick 10 live-test fixes

2026-12-26. Changed `brick9_daily.py` and `jarvis_win_tools.py` only. The owner's live test passed on 2026-12-26 and the owner approved the commit.

## What changed

- **Tray checkmark.** `watch_tray()` rebuilds the tray menu whenever the mode changes, including by voice, timer or Double-Esc.
- **`open_path` and `close_window`.** Both are `workspace_write` tools: they ask in SAFE and run directly in FLOW and TURBO. Tier 3 checks apply to `open_path`. `close_window` needs one matching title, sends `WM_CLOSE`, and refuses the Windows desktop.
- `open_path` on a program, script or shortcut (`.exe`, `.bat`, `.py`, `.lnk` and similar) also asks in FLOW, because opening it runs it. This matches the PowerShell rule.
- **Confirm.** A leading yes word is enough, so "Confirm. Anything you like." works. Refusal words still win. But, wait, why, par, lekin, ruko and kyun hold the action, also in Gurmukhi and Devanagari.
- **Gemini rules.** It must call `consult_brain` first for mode changes and PC actions, and for every Confirm or Cancel. It must not claim success without a result from that turn.
- The confirmation text now names the window for `close_window` and `focus_window`.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0:

```
[CHECK] Tray refresh, open_path, close_window, and leading Confirm passed.
[CHECK] Brick 10 brain loop, worker defaults, and speech queue passed.
[CHECK] Brick 5A trash uses a temporary destination.
[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.
```

Real runs, not part of `--check-only`:

- The real Windows tray menu kept its tick on SAFE without the fix and followed TURBO, FLOW and SAFE with it.
- A throwaway window and an Explorer window were opened and closed. The close request took 0.5 ms. `open_path` took 160 ms, not under 5 ms, because Windows itself takes that long to hand the folder over.
- Live Gemini, typed text: with the final wording it called the brain on 6 of 6 turns in 3 sessions and claimed no false success. The old wording also behaved in its 3 completed sessions, so the original failure was not reproduced and the rule is not proven to cure it.

## Known limits

- A PowerShell command that starts an app directly, such as `notepad.exe file`, can still block the brain until that app closes. The new tools avoid it for opening files. The cause is in `brick5a_power.py`.
- "par" also means "on", so "Confirm, desktop par save karo" is held and asks again.

## Next step

Owner live test with `launch_jarvis.bat`: switch to TURBO by voice and check the tray tick, open and close `jarvis_note.txt`, and say "Confirm. Anything you like." to a pending request. This passed. Bricks 11 to 13 are not started.

---

# Handover — Brick 11 Window Control, App Launcher, Web Search, Direct Voice Tools

2026-12-26. Changed `brick9_daily.py` and `jarvis_win_tools.py`. Added `jarvis_launcher.py` and `jarvis_search.py`. `brick1_brain.py` through `brick8_workers.py` and `audio_devices.py` were not edited. No packages were installed. Not committed.

**Partly replaced by the "Brick 11 polish pass" section below: web search now uses Claude and works, and "notepad" and "cmd" open the Windows apps.**

## What changed

- **Windows.** New `get_active_window` (Tier 1), `minimize_window` and `maximize_window` (`workspace_write`). `focus_window` now restores, attaches to the front window's input thread, falls back to an Alt key press, and checks the result. Several matches return the exact titles, and a full exact title wins. Hidden ghost windows, such as a suspended Settings app, are no longer listed.
- **`launch_app`** (`workspace_write`) opens This PC, Recycle Bin, Settings and Task Manager directly, then Start Menu shortcuts, then built-in apps. It refuses unknown apps and shortcuts whose program is missing. Uninstallers are never matched.
- Match order is exact name, whole word, then substring, with the shortest name first. Shortest alone would open Obsidian for "OBS".
- `open_app` is no longer offered to Claude, because it said "Launched" without checking. `launch_app` replaces it.
- **Direct voice tools.** Gemini Live calls 11 tools itself (`DIRECT_TOOLS` in `brick9_daily.py`). Every call goes through `registry.dispatch()` in a thread. `consult_brain` keeps multi-step, file, PowerShell, worker, PC stats and memory work.
- Confirm goes back to whoever asked: `confirm_pending_action` for a direct tool, `consult_brain` if Claude asked, so Claude can finish the remaining steps.

## Real Start Menu results on this PC

| Said | Opens |
|---|---|
| OBS | OBS Studio (`C:\Program Files\obs-studio\bin\64bit\obs64.exe`) |
| Everything | Everything (`C:\Program Files\Everything\Everything.exe`) |
| Brave / Chrome | Brave / Google Chrome |
| notepad | **Notepad++**, because a Start Menu match beats the built-in app |
| cmd | **Git CMD**, for the same reason |

Freefall, KiroCrew and Nod have broken shortcuts and are reported as not launched.

## Web search is blocked

- Model: `gemini-3.5-flash-lite`. It answered plain requests in about 1.1 seconds. `GEMINI_SEARCH_MODEL` in `.env` can override it. `gemini-2.5-flash` returns 404 for this account.
- With Google Search on, all six current Flash models tested returned `429 RESOURCE_EXHAUSTED`. `models/gemini-4-live` also refused search with a quota error, while it works without search.
- Google's pricing page lists Search grounding as not available on the free tier for Flash models. The API error does not say whether the cause here is the plan or a used-up quota.
- A successful grounded search has never been seen on this key, so its speed and real source output are unproven. J.A.R.V.I.S. says the search failed and does not guess.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0 in 11 seconds:

```
[CHECK] Real window test: Focused the test window after minimizing it.
[CHECK] Brick 11 window control, app launcher, direct voice tools, and web search passed.
[CHECK] Tray refresh, open_path, close_window, and leading Confirm passed.
[CHECK] Brick 10 brain loop, worker defaults, and speech queue passed.
[CHECK] Brick 5A trash uses a temporary destination.
[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.
```

The three tracebacks in the output are the same expected bad-file and bad-exe tests as before. The check briefly shows a small test window.

Real runs, not part of `--check-only`:

- With another app in front, the old focus call was refused 2 of 2 times and the new one worked 1 of 1. When a test window was already in front, both worked every time. One earlier run had failed focus attempts after the test window's 40 second lifetime had probably run out. That was not confirmed.
- This PC and Character Map were really launched and closed. OBS, Everything, Settings, Recycle Bin and Task Manager were resolved but not opened.
- Live Gemini with typed text and stubbed actions chose the right tool on 18 of 18 requests, asked for Confirm in SAFE, and reported failures honestly. No microphone test was done.

## Known limits

- Store apps without a Start Menu shortcut file, such as WhatsApp, are not found by `launch_app`.
- Windows on another virtual desktop are not listed.
- Apps running as administrator can refuse window control. The tool then says so.

## Next step

Turn on billing for the Gemini API key, or check its limits at `https://aistudio.google.com/rate-limit`, then ask a live question. Owner live test with `launch_jarvis.bat`: focus, minimize and maximize Brave or Chrome, launch OBS and Everything, change volume, and try one action in SAFE with Confirm. Commit after that passes. Bricks 12 and 13 are not started.

---

# Handover — Brick 11 polish pass

2026-12-26. Changed `jarvis_search.py`, `jarvis_launcher.py`, `jarvis_win_tools.py` and `brick9_daily.py`. `brick1_brain.py` through `brick8_workers.py` and `audio_devices.py` were not edited. No packages were installed. Not committed.

## What changed

- **Web search uses Claude.** `jarvis_search.py` calls Anthropic's `web_search_20250305` tool with at most 2 searches and the existing `ANTHROPIC_API_KEY`. The model is `claude-haiku-5-5`. `CLAUDE_SEARCH_MODEL` in `.env` can override it, but the model must accept the `effort` setting. `GEMINI_SEARCH_MODEL` is no longer read.
- It returns a short answer plus up to 3 cited sources. If every search fails, Claude's reply is discarded, so an answer from memory is never passed on as a search result. Answers with no search or no citation say so.
- **Built-in names first.** `notepad`, `cmd`, `calc`, `calculator`, `paint`, `mspaint` and `explorer` are matched exactly before Start Menu shortcuts. Notepad++ and Git CMD still open by their own names.
- **Store apps.** If no shortcut matches, `launch_app` looks in the Windows app list (`Get-StartApps`) and opens the app through `shell:AppsFolder`. The list is read once per session.
- **Minimize.** A window that hides in the tray now counts as minimized. A window that ignores the request is still reported as refused.
- **Direct tools.** `list_windows` was added, so Gemini has 12.
- **Repeat guard** (replaced, see "Repeat guard fix" below). `RepeatGuard` in `brick9_daily.py` skips a direct call identical to the latest one in the same turn, if that one is still running or ended less than 1 second ago. The repeat gets the first result plus a note that it ran once.
- **Rules.** Gemini must use the same verb the tool returned.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0:

```
[CHECK] Real window test: Focused the test window after minimizing it.
[CHECK] Brick 11 window control, app launcher, direct voice tools, repeat guard, and web search passed.
[CHECK] Tray refresh, open_path, close_window, and leading Confirm passed.
[CHECK] Brick 10 brain loop, worker defaults, and speech queue passed.
[CHECK] Brick 5A trash uses a temporary destination.
[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.
```

The three tracebacks in the output are the same expected bad-file and bad-exe tests as before.

Real runs, not part of `--check-only`:

- Live search, "What is the latest stable version of Python and when was it released?": 4.12 seconds, then 4.06 seconds after the answer wording was tightened. Both answered 3.15.3, December 8, 2026, with one source. An earlier test request with a different question took 3.75 seconds.
- "notepad" opened Windows Notepad, "cmd" opened Windows CMD, and "WhatsApp" opened WhatsApp. Notepad++ and Git CMD were resolved by name but not opened.
- Reading the Store app list took 0.88 seconds the first time and no measurable time after that. It found 29 apps.

## Known limits

- Anthropic charges $10 per 1,000 searches plus tokens. One request can use 2 searches, so expect about 2 cents each.
- Start Menu shortcuts beat Store apps, so "Media Player" opens VLC media player here.
- A window hidden in the tray is not in `list_windows`. Use `launch_app` to bring the app back.
- A Store app installed while J.A.R.V.I.S. is running is found after a restart.
- The tray fix was tested on a throwaway window that hides itself, not on Everything or OBS.
- The new Gemini rules and `list_windows` were not tested with live Gemini or a microphone.

## Next step

Owner live test with `launch_jarvis.bat`: ask a current question, open "notepad", "cmd" and WhatsApp, ask which windows are open, and minimize Everything and OBS. Commit after that passes. Bricks 12 and 13 are not started.

---

# Handover — Repeat guard fix

2026-12-26. Changed `brick9_daily.py` only. No packages were installed. The owner's live test passed and the owner approved the commit of all Brick 11 work.

## Cause, from the 22:36 to 22:39 live log

- The call was already recorded before it ran. The leak came from the turn check. Gemini ended the turn right after its first call, which cleared the turn marker, so the repeat looked like a new turn.
- One "Everything" launch also came more than 1 second after the first one ended.

## What changed

- For the 9 action tools (`ACTION_TOOLS`), an identical call counts as a repeat if it is in the same speech turn or within 3 seconds of the first one ending. A missing turn marker no longer matters.
- `web_search`, `list_windows` and `get_active_window` keep the 1 second window.
- The check and the record happen together under a lock before the tool runs. An overlapping repeat waits for the first result.
- A repeat gets exactly the first result. The added "ran once" note is gone, and Gemini is told to reply only once. The log still shows `REPEAT SKIPPED`.
- Two exceptions protect approvals. A Confirm or Cancel spoken in a new turn always counts while something is waiting. An old "please confirm" is not repeated once nothing is waiting.

## Verification

```powershell
.\.venv\Scripts\python.exe .\brick9_daily.py --check-only
```

Exit code 0, with the new line:

```
[CHECK] Repeat guard: overlapping and back-to-back calls ran once and shared one result.
```

The same test fails when the old rule is put back.

## Known limits

- Only a repeat of the latest direct call is skipped. Minimize, focus, minimize still runs three times.
- Asking for the same action again within 3 seconds, such as "volume up" twice, runs it once.
- Gemini speaking the same reply twice was not reproduced or tested live. Each skipped call still needs an answer, so a second spoken reply is less likely but not ruled out.
- **Everything still cannot be minimized.** It runs as administrator on this PC and J.A.R.V.I.S. does not, so Windows blocks it. The refusal message is correct. The tray change in the polish pass does not help here. Turning off "Run as administrator" in Everything's options should fix it. That was not tried.

## Next step

Brick 11 is done. Bricks 12 and 13 are not started.
