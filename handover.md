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
