J.A.R.V.I.S. Windows — Master Engineering Plan & AGENTS.md
Autonomous voice-and-intelligence interface engineered strictly for Windows 11 environments.
Section 1: Why This Attempt Will Succeed (Senior Engineer Rules)
AI coding agents trap non-technical users in endless hallucination loops when asked to build complex systems all at once. These 5 absolute rules eliminate loop vectors entirely by constraining development to verifiable, single-responsibility units.

Rule 1: One Brick at a Time
Never attempt to build the voice loop, cognitive engine, global hotkeys, system tray shell, and PowerShell execution layer simultaneously. Build, debug, and verify exactly one small, single-purpose Python file per Brick. Do not advance until the current Brick runs cleanly on the bare system.
Rule 2: Terminal First, Polish Last
Do not introduce PySide/Tkinter UI overlays, System Tray icons, porcupine wake-word listeners, or PyInstaller EXE bundles until every underlying operational module executes with absolute stability inside a standard Windows PowerShell console.
Rule 3: The 2-Strike Stop Rule
If an automated coding agent fails to fix a runtime bug or syntax issue twice consecutively, all development stops immediately. No third attempt is permitted. Revert uncommitted edits via Git and surface the exact raw exception traceback to the Auditor agent (Gemini) for deterministic diagnosis.
Rule 4: Video Game Save Points (Git + Private GitHub)
Maintain a strict git checkpoint discipline. Stage, commit, and push directly to a private GitHub repository the exact moment a Brick reaches verified working status. Under no circumstance may an existing verified Brick be modified without an explicit rollback point established.
Rule 5: Local SSD for Code, Cloud for Control Room
The execution layer, Python virtual environment (.venv), temporary runtime files, and sensitive credentials (.env) must live exclusively on the local NVMe drive (C:\jarvis-win). Cloud synchronizers (Google Drive / OneDrive) introduce file-lock contention and token leak risks; they are strictly reserved for documentation, engineering blueprints, handovers, and system prompt drafts.
Section 2: Architecture & Model Stack (Voice-to-Brain Split)
The system rejects monolithic all-in-one models. Conversational responsiveness demands millisecond-grade audio streaming, whereas autonomous command execution demands cold reasoning and strict boundary enforcement.

Component / Layer
Primary Engine
Assigned Responsibilities
Ears & Voice
Gemini API (gemini-live-1)
Handles sub-second bi-directional conversational audio streaming, real-time barge-in detection, native code-switching (Roman Punjabi / Hinglish / English), and spoken status reporting.
Central Cognition
Claude 3.5 Sonnet (anthropic API)
Serves as the primary operational brain ("Khud Di Akal"). Evaluates intent, validates safety thresholds, plans multi-step executions, enforces pushback against destructive actions, and parses tool invocations.
Worker Sub-Agents
Claude Code CLI / Codex CLI
Asynchronous background execution pool (Phase 2). Dispatched by the Central Cognition layer to perform multi-file repo sweeps, write boilerplate modules, and run terminal diagnostic jobs without stalling the voice loop.
Heartbeat Daemon
DeepSeek API / Local Ollama (RTX 3090)
Low-cost/zero-cost 24/7 background sentinel (Phase 3). Periodically inspects system telemetry, tracks idle resource states, indexes persistent session logs, and builds rolling context summaries.
Host Native Runtime
Windows Local Python (3.11+)
Bare-metal access: collects hardware stats (CPU/RAM/GPU via NVML), wraps PowerShell subprocess execution, coordinates the 3-Tier Safety Gate, and anchors the hardware Double-Esc Kill Switch.

Section 3: The 5-Brick Build Roadmap (Phase 1 Core)
The implementation sequence enforces a linear ladder of dependencies: cognition, audio hardware, voice loop, bridge integration, and operating system control.
Brick 1: Cognitive Brain (brick1_brain.py)
Establish an isolated terminal-driven interaction loop using the Claude API (anthropic). Bind exactly one live native tool: real-time system resource reporting (CPU usage, memory allocation, and NVIDIA GPU temperature queried via pynvml). Inject the core non-yes-man system prompt enforcing independent critical assessment and structured technical pushback.
Brick 2: Audio Loopback Verification (brick2_audio.py)
Implement a zero-AI, bare-metal hardware validation harness utilizing sounddevice and soundfile. Record a deterministic 4-second audio sample from the system default input channel, save it locally, and immediately play it through the active output channel. Log and lock the exact, working Windows Device IDs and sample rates directly to configuration.
Brick 3: Low-Latency Voice Engine (brick3_voice.py)
Build a standalone live conversational client using the official google-genai SDK and the gemini-live-1 endpoint. Incorporate the verified audio device parameters determined in Brick 2. Implement strict software echo guards (muting microphone ingestion buffers during active speaker playback) to eradicate feedback loops.
Brick 4: Voice-to-Brain Gateway (brick4_jarvis.py)
Unify Brick 3 and Brick 1 by registering a single Gemini tool declaration: consult_brain. When conversational queries require logic, command execution, or system state awareness, Gemini defers processing to Claude 3.5 Sonnet. Gemini acts as an articulate audio transceiver, translating Sonnet's complex operational decisions into concise spoken Roman Punjabi/Hinglish.
Brick 5: OS Automation & Safety Enclosure (brick5_power.py)
Implement the host execution subsystem:

PowerShell Tooling: Secure subprocess wrapper enabling controlled command execution and filesystem navigation.
3-Tier Safety Gate: Tier 1 (Read-only operations executed silently), Tier 2 (State-altering operations require clear verbal/text confirmation), Tier 3 (Destructive system operations blocked outright).
Hardware Kill Switch: A global asynchronous keyboard listener that immediately terminates all child processes and audio streams upon pressing Esc twice within 400 milliseconds.
Shell Integration: Wrap verified terminal mechanics inside a low-overhead System Tray launcher and assign a persistent global activation hotkey.
Subsequent Milestones (Post Phase 1)
Phase 2: Launch background async execution channels using Claude Code CLI and Codex CLI; mount local persistent episodic memory via SQLite and Markdown context trees.
Phase 3: Activate the 24/7 Proactive Heartbeat Daemon using local Ollama models on the host RTX 3090, supported by on-demand screenshot acquisition and visual desktop automation.
Section 4: Copy-Paste AGENTS.md
The operational blueprint below governs coding agent interactions within the project root. Copy the text block directly into C:\jarvis-win\AGENTS.md.

# AGENTS.md — System Operating Directives: J.A.R.V.I.S. Windows

## Project Context & User Profile
- **Project Scope:** Modular voice-to-brain assistant operating natively on Windows 11.
- **Architectural Pattern:** Real-time conversational audio interface (Gemini Live) coupled to a central reasoning core (Claude Sonnet), managing native Windows OS subsystems.
- **Owner Profile:** Non-technical system architect directing local operations. Every proposed terminal command, file modification, and runtime error must be explained in plain, accessible language before or immediately after execution.

## Core Directives for Autonomous Agents

### Rule 1: One Brick at a Time
Build strictly the single Brick currently under active development. Do not generate speculative support files, unrequested directory trees, premature abstraction layers, or GUI/packaging code. Advance to the next Brick only when the current module passes complete terminal verification.

### Rule 2: Absolute Transparency (No Mocking, No Fake Success)
- Never silence exceptions or bypass failures using blank `try/except: pass` blocks.
- Output full, raw exception tracebacks to stdout whenever a failure occurs.
- Never hardcode mock payloads or synthetic hardware values; query live native APIs and hardware interfaces directly.

### Rule 3: Verify SDKs and Models Before Writing Code
- Inspect installed package versions via pip within the target `.venv` prior to generating code.
- For `google-genai` and `anthropic`, verify concrete method signatures and valid model IDs directly against the live environment. Do not synthesize deprecations or guess API parameters from outdated training data.

### Rule 4: Small, Flat, Single-Purpose Files
- Retain all logic for an active Brick within a single, flat Python script (under 150 lines) executable via Windows PowerShell.
- Do not decompose logic across complex custom packages until Phase 1 core verification is complete.

### Rule 5: The 2-Strike Stop Rule
If an identical runtime exception or logical fault persists across two consecutive automated remediation attempts, halt all file operations immediately. Do not guess a third fix. Detail the exact failure mechanism, provide the terminal traceback, and wait for human instruction.

### Rule 6: Credential Security & Git Checkpoints
- Never print, hardcode, or track `.env` configuration files or secret tokens.
- Ensure `.gitignore` explicitly blocks `.env`, `__pycache__`, and `.venv` before running any git commands.
- Alert the owner to stage and commit changes to the private GitHub repository following each successful Brick milestone.

### Rule 7: Immutability of Verified Bricks
Never modify code inside an established, verified Brick file (e.g., modifying `brick1_brain.py` while implementing `brick2_audio.py`) unless explicit permission is granted by the owner.

### Rule 8: Personality Profile & Pushback Protocol
- Output brief, razor-sharp responses using Roman Punjabi or Hinglish interspersed with standard English technical terms (1 to 3 sentences maximum, optimized for audio synthesis).
- Act as a protective, competent technical partner. Inspect operational context before taking actions.
- Push back firmly against ambiguous, inefficient, or destructive commands before executing system modifications.

### Rule 9: Handover Documentation Standard
Immediately upon satisfying the validation conditions of any Brick, record an entry in `C:\jarvis-win\handover.md` logging:
1. Exact command required to run the module via PowerShell.
2. Verified Model IDs and active SDK versions.
3. Locked hardware device IDs (mic/speaker indices, GPU indicators).
4. Direct instructions defining the immediate next Brick.

