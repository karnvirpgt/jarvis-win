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

Brick 2 script is written. Run it and fill the device IDs below before anyone starts Brick 3. Do not modify `brick1_brain.py`.

---

# Handover — Brick 2 Audio Loopback

Script is on disk. Device IDs are not locked yet. The owner must run the script, speak during the 4 seconds, and hear the playback plus the short beep.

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

## 3. Device IDs — fill these after you hear yourself

One unattended run on 2026-12-25 used Enter/Enter (Windows defaults) and answered headphones. Playback and the 24 kHz beep finished with no error. Peak volume was 3 / 32767, so the mic is not verified. Speak on the next run, or pick another input ID if the peak stays near 0.

Windows defaults from that run (not locked):

- Input: ID 1, Microphone (USB Condenser Micro, MME
- Output: ID 4, Headphones (Fenda F7700X), MME

Verified lines (leave blank until you hear your own voice):

```
MIC_DEVICE_ID=
SPEAKER_DEVICE_ID=
SPEAKER_ECHO_GUARD=
```

`SPEAKER_ECHO_GUARD=true` for speakers. `SPEAKER_ECHO_GUARD=false` for headphones.

## 4. Next brick

After the IDs above are filled, build only Brick 3: `brick3_voice.py`. No system tray, hotkey, or change to `brick1_brain.py`.
