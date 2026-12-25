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
