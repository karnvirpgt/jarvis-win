# AGENTS.md — Operating Directives: J.A.R.V.I.S. Windows

## Project Context & Architecture
- **Project Scope:** Voice-and-intelligence desktop assistant for Windows 10/11 (migrating from personal prototype to portable public-ready build).
- **Active Entrypoint:** `brick8_workers.py` (launched via `launch_jarvis.bat`).
- **Current Stack (verify live against `.venv` and `handover.md`):**
  - Voice: `google-genai` Live API (`v1beta`, configured via `GEMINI_VOICE_MODEL` in `.env`)
  - Brain: `anthropic` Messages API (configured via `CLAUDE_BRAIN_MODEL` in `.env`)
  - Audio & Desktop: `sounddevice`, `numpy`, `pystray`, `pillow`, `pynput`, `send2trash`, `psutil`, SQLite (`FTS5`)
- **Owner Profile:** Non-technical system architect directing operations. Explain every terminal command, file change, and runtime error in plain language.

## Core Directives

### Rule 1: One Focused Change at a Time
Implement strictly the single task or fix requested. Do not introduce unrelated refactors, speculative files, or unrequested dependencies. Advance only after verification passes.

### Rule 2: Absolute Transparency (No Mocking, No Fake Success)
- Never silence exceptions with blank `try/except: pass` blocks.
- Print full raw tracebacks on unexpected runtime failures.
- Never fake hardware stats, tool success, or test results.

### Rule 3: Verify SDKs, Models, and CLI Flags Live
- Inspect installed package versions and signatures directly inside `.venv` before writing code.
- Check `handover.md` and `.env` for active model IDs; never hardcode retired model names (such as `gemini-live-1` or `claude-3-5-sonnet`) or guess CLI flags without checking `--help`.

### Rule 4: Clean, Readable, Modular Python
- Write standard, readable multi-line Python. Never pack multiple statements onto one line with semicolons (`;`) to hit an artificial line-count cap.
- Put new cohesive subsystems (e.g., audio device management, settings, wake word) into small, dedicated helper modules rather than bloating `brick8_workers.py`.

### Rule 5: Portability First (Zero Machine Hardcoding)
- Never hardcode `C:\jarvis-win`, personal usernames, personal app paths, or fixed numeric audio device IDs.
- Resolve repo paths dynamically via `Path(__file__).resolve().parent` (or `%LOCALAPPDATA%\Jarvis` when requested). Keep language, user identity, and hardware settings configurable with safe defaults.

### Rule 6: Targeted Modification Boundary
- Do not edit legacy files `brick1_brain.py` through `brick7_memory.py` unless the user's current prompt explicitly authorizes modifying a specific file.
- Prefer clean helper modules wired into `brick8_workers.py` until the full `src/jarvis/` refactor is explicitly scheduled.

### Rule 7: The 2-Strike Stop Rule
If the same runtime error or test failure persists after two consecutive fix attempts, stop all edits immediately. Do not guess a third fix — report the exact failure mechanism and raw traceback, and wait for human instruction.

### Rule 8: Security, Secrets & Git Hygiene
- Never print, hardcode, or commit API keys, tokens, or `.env` contents.
- Keep `.gitignore` blocking `.env`, `.venv/`, `__pycache__/`, `logs/`, `memory/`, `workers.json`, and `audio_config.json`.
- Never leak parent `.env` API keys into untrusted child processes or store secrets in SQLite memory.
- Remind the owner to review `git status` and commit after each verified milestone.

### Rule 9: Safe Verification & Handover Updates
- Run `.\.venv\Scripts\python.exe .\brick8_workers.py --check-only` after every change and confirm exit code `0`.
- Tests and self-checks must use temporary directories and must never pollute the user's real `memory/`, `logs/`, `workers.json`, `audio_config.json`, or Windows Recycle Bin, nor require `git` to be installed for runtime users.
- After each verified change, append a concise entry to `handover.md` recording changed files, verification output, and the next step.
