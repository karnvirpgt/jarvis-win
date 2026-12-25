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

Build only Brick 2: `brick2_audio.py`. No AI. Record 4 seconds from the default microphone with `sounddevice` and `soundfile`, save the wav, play it back on the default speaker, and write the working device IDs and sample rates down. Do not add a tray icon, hotkey, or Gemini client yet. Do not modify `brick1_brain.py`.
