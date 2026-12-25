"""Brick 5A: Windows tools, 3-tier safety gate, double-Esc kill switch. No tray or hotkey."""
import asyncio, io, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback
from contextlib import redirect_stdout
from pathlib import Path
from anthropic import Anthropic
from google.genai import types
from pynput import keyboard
from send2trash import send2trash
import brick4_jarvis as b4
from brick1_brain import _as_dicts, get_pc_stats
from brick3_voice import Gate, _self_check as _gate_check, ask_guard, load_settings, mark, require_mme
from brick4_jarvis import MIC_QUEUE_MAX, enqueue, trim_history

ESC_S, PS_TIMEOUT, PS_CAP, READ_CAP = 0.45, 20, 3000, 4000
KILL_SAY = "Stopped by user kill switch. Stay silent and wait for the next instruction."
APPS = {"notepad": "notepad", "calc": "calc", "calculator": "calc", "explorer": "explorer", "chrome": "chrome", "edge": "msedge", "code": "code", "obs": "obs64", "filmora": "filmora", "cmd": "cmd", "powershell": "powershell"}
_PS_BAD = re.compile(r"format-volume|\bdiskpart\b|\bbcdedit\b|\bshutdown\b|restart-computer|stop-computer|reg(?:\.exe)?\s+delete\s+hklm", re.I)
_MUTATE = re.compile(r"remove-item|\bdel\b|\berase\b|\brmdir\b|\bmove-item\b|\brename-item\b|clear-content|set-content|out-file", re.I)
TIER2 = {"trash_file", "move_or_rename", "run_powershell"}

def _t(name, desc, *fields):
    props = {field: {"type": "string"} for field in fields}
    return {"name": name, "description": desc, "input_schema": {"type": "object", "properties": props, "required": list(fields)}}

TOOLS = [
    _t("get_pc_stats", "Tier 1. Live CPU, RAM, GPU temperature, and VRAM."),
    _t("open_app", "Tier 1. Launch notepad, calc, explorer, chrome, edge, code, obs, filmora, cmd, or powershell.", "app_name"),
    _t("open_url", "Tier 1. Open one http:// or https:// URL.", "url"),
    _t("list_directory", "Tier 1. List up to 50 names in a folder.", "path"),
    _t("read_text_file", "Tier 1. Read up to 4000 chars. Refuses .env and credential files.", "path"),
    _t("trash_file", "Tier 2. Stage a Recycle Bin move until confirm_pending_action.", "path"),
    _t("move_or_rename", "Tier 2. Stage a move or rename until confirm_pending_action.", "src", "dst"),
    _t("run_powershell", "Tier 2. Stage one PowerShell command until confirm_pending_action.", "command"),
    _t("confirm_pending_action", "approve after a spoken Confirm, or cancel. Do not call this in the staging turn.", "decision"),
]
SYSTEM = (
    "You are J.A.R.V.I.S., the operations brain on Karnvir's Windows PC. Reply in 1 or 2 short Roman Punjabi or Hinglish sentences. "
    "Inspect before acting. Tier 1 runs now: get_pc_stats, open_app, open_url, list_directory, read_text_file. "
    "Tier 2 only stages: trash_file, move_or_rename, run_powershell. On PENDING_APPROVAL, ask the user to say Confirm or Cancel and do not claim it is done. "
    "On a later reply, call confirm_pending_action with approve or cancel. Never confirm in the same turn that staged the action. "
    "On BLOCKED_TIER_3, refuse firmly and give one safer alternative. Never invent PC numbers."
)
BRAIN_SYSTEM = [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]
PERSONA = (
    "You are the voice of J.A.R.V.I.S. on Karnvir's Windows PC. Speak crisp Roman Punjabi or Hinglish in 1 or 2 short sentences. "
    "Answer a simple greeting yourself. For PC stats, apps, files, or PowerShell, call consult_brain and say its answer. "
    "If it says PENDING_APPROVAL, ask for Confirm or Cancel, then call consult_brain with that word. Never soften a BLOCKED_TIER_3 refusal."
)
VOICE_TOOL = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="consult_brain", description="Ask Claude to inspect before acting on this PC. Tier 2 waits for Confirm or Cancel.",
    parameters_json_schema={"type": "object", "properties": {"request": {"type": "string"}}, "required": ["request"]},
)])

class Host:
    def __init__(self):
        self.pending = self.proc = self.gate = self.loop = self.status = None
        self.lock, self.tasks = threading.Lock(), set()
        self.same_turn, self.generation = False, 0
        self.in_model_turn = self.drop_turn = False

HOST = Host()

class EscWatch:
    def __init__(self, on_trip):
        self.on_trip, self.last = on_trip, 0.0
    def press(self, now):
        if self.last and now - self.last <= ESC_S:
            self.last, _ = 0.0, self.on_trip()
        else:
            self.last = now

def _deny(reason):
    return f"BLOCKED_TIER_3: {reason}"

def _pending_text(summary):
    return f"PENDING_APPROVAL: {summary}. Ask the user verbally to say Confirm or Cancel. Do NOT claim it is done yet."

def _norm(path):
    return os.path.normcase(os.path.abspath(os.path.expandvars(os.path.expanduser(path.strip().strip('"')))))

def _path_block(path):
    text = path.strip().strip('"')
    if not text:
        return "empty path"
    norm = _norm(text)
    base = os.path.basename(norm).lower()
    if base == ".env" or base.startswith(".env"):
        return ".env"
    drive, tail = os.path.splitdrive(norm)
    if drive and tail in ("\\", "/"):
        return f"root drive {drive.upper()}\\"
    if norm == "c:\\windows" or norm.startswith("c:\\windows\\"):
        return "C:\\Windows"
    if norm.startswith("c:\\program files"):
        return "C:\\Program Files"
    if norm.endswith("\\system32") or "\\system32\\" in norm:
        return "System32"
    return None

def _secret_block(path):
    name = os.path.basename(path.strip().strip('"')).lower()
    if name == ".env" or name.startswith(".env"):
        return ".env"
    if "credential" in name or name.endswith((".pem", ".key", ".pfx", ".p12")):
        return "credential file"
    return None

def _protected_cmd(low):
    if any(bit in low for bit in (".env", "credential", "\\windows", "\\program files", "system32")):
        return True
    return re.search(r"(?:^|[\s'\"])[a-z]:\\(?:$|[\s'\"])", low) is not None

def _why(name, args):
    if name == "trash_file":
        return _path_block(str(args.get("path", "")))
    if name == "move_or_rename":
        return _path_block(str(args.get("src", ""))) or _path_block(str(args.get("dst", "")))
    if name == "run_powershell":
        cmd = str(args.get("command", ""))
        if _PS_BAD.search(cmd):
            return "destructive PowerShell pattern"
        low = cmd.lower()
        if ".env" in low or "credential" in low:
            return ".env or credential file"
        if _MUTATE.search(cmd) and _protected_cmd(low):
            return "PowerShell touches a protected path"
    return None

def open_app(app_name):
    target = APPS.get(app_name.strip().lower())
    if not target:
        return "Unknown app. Allowed: notepad, calc, explorer, chrome, edge, code, obs, filmora, cmd, powershell."
    try:
        subprocess.Popen(["cmd.exe", "/c", "start", "", target], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        traceback.print_exc()
        return "open_app failed. The raw traceback is printed above."
    return f"Launched {target}."

def open_url(url):
    url = url.strip()
    if not re.fullmatch(r"https?://\S+", url, re.I):
        return "BLOCKED: only one http:// or https:// URL."
    try:
        os.startfile(url)
    except Exception:
        traceback.print_exc()
        return "open_url failed. The raw traceback is printed above."
    return f"Opened {url}"

def list_directory(path):
    try:
        folder = Path(path)
        if not folder.is_dir():
            return f"Not a folder: {path}"
        lines = []
        for child in folder.iterdir():
            lines.append(child.name + ("\\" if child.is_dir() else ""))
            if len(lines) >= 50:
                lines.append("... 50 entry cap")
                break
        return "\n".join(lines) or "(empty)"
    except Exception:
        traceback.print_exc()
        return "list_directory failed. The raw traceback is printed above."

def read_text_file(path):
    why = _secret_block(path)
    if why:
        return _deny(f"reading {why} is refused")
    try:
        with Path(path).open("r", encoding="utf-8", errors="replace") as handle:
            return handle.read(READ_CAP)
    except Exception:
        traceback.print_exc()
        return "read_text_file failed. The raw traceback is printed above."

def _summary(name, args):
    if name == "trash_file":
        return f"move {args.get('path')} to the Recycle Bin"
    if name == "move_or_rename":
        return f"move {args.get('src')} to {args.get('dst')}"
    return f"run PowerShell: {args.get('command')}"

def _stage(name, args):
    with HOST.lock:
        if HOST.pending:
            return _pending_text(HOST.pending["summary"])
        summary = _summary(name, args)
        HOST.pending, HOST.same_turn = {"name": name, "args": dict(args), "summary": summary}, True
        return _pending_text(summary)

def _execute(name, args):
    try:
        if name == "trash_file":
            path = str(args.get("path", ""))
            if not os.path.exists(path):
                return f"Path not found: {path}"
            send2trash(_norm(path))
            return f"Recycle Bin: {path}"
        if name == "move_or_rename":
            src, dst = str(args.get("src", "")), str(args.get("dst", ""))
            shutil.move(src, dst)
            return f"Moved to {dst}."
        gen = HOST.generation
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", str(args.get("command", ""))],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        )
        with HOST.lock:
            HOST.proc = proc
        try:
            try:
                out, _ = proc.communicate(timeout=PS_TIMEOUT)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
                out = (out or "") + "\nTIMED_OUT"
        finally:
            with HOST.lock:
                if HOST.proc is proc:
                    HOST.proc = None
        if HOST.generation != gen:
            return "PowerShell was stopped by the kill switch."
        return ((out or "").strip()[:PS_CAP]) or f"PowerShell exited {proc.returncode}."
    except Exception:
        traceback.print_exc()
        return f"{name} failed. The raw traceback is printed above."

def confirm_pending_action(decision):
    choice = decision.strip().lower()
    choice = "approve" if choice == "confirm" else choice
    with HOST.lock:
        if HOST.same_turn and HOST.pending:
            return _pending_text(HOST.pending["summary"])
        action = HOST.pending
        if choice in {"approve", "cancel"}:
            HOST.pending = None
    if action is None:
        return "No pending action."
    if choice == "cancel":
        return f"Cancelled: {action['summary']}"
    if choice != "approve":
        with HOST.lock:
            HOST.pending = action
        return "Say approve or cancel. The action is still waiting."
    why = _why(action["name"], action["args"])
    return _deny(why) if why else _execute(action["name"], action["args"])

def dispatch(name, args):
    args = args or {}
    if name == "get_pc_stats":
        return get_pc_stats()
    if name == "open_app":
        return open_app(str(args.get("app_name", "")))
    if name == "open_url":
        return open_url(str(args.get("url", "")))
    if name == "list_directory":
        return list_directory(str(args.get("path", "")))
    if name == "read_text_file":
        return read_text_file(str(args.get("path", "")))
    if name == "confirm_pending_action":
        return confirm_pending_action(str(args.get("decision", "")))
    if name in TIER2:
        why = _why(name, args)
        return _deny(why) if why else _stage(name, args)
    return f"Unknown tool: {name}"

def _cancel_tasks():
    with HOST.lock:
        running = list(HOST.tasks)
    for task in running:
        task.cancel()

def trip():
    print("[KILL SWITCH ACTIVATED]")
    HOST.generation += 1
    if HOST.gate is not None:
        HOST.gate.clear()
    with HOST.lock:
        # Idle double-Esc must not mute the next turn. Only the live model turn or a running tool is dropped.
        HOST.drop_turn = bool(HOST.in_model_turn or HOST.tasks)
        proc, HOST.pending, HOST.same_turn = HOST.proc, None, False
    if proc is not None and proc.poll() is None:
        proc.kill()
    if HOST.status is not None:
        mark(HOST.status, "LISTENING")
    if HOST.loop is not None and HOST.loop.is_running():
        HOST.loop.call_soon_threadsafe(_cancel_tasks)

def _start_kill_switch():
    # Per-user pynput hook. No admin. Listener thread is already a daemon.
    watch, down = EscWatch(trip), {"esc": False}
    def on_press(key):
        if key == keyboard.Key.esc and not down["esc"]:
            down["esc"] = True
            watch.press(time.monotonic())
    def on_release(key):
        if key == keyboard.Key.esc:
            down["esc"] = False
    keyboard.Listener(on_press=on_press, on_release=on_release).start()

class Brain:
    def __init__(self):
        self.model = os.environ.get("CLAUDE_BRAIN_MODEL", "").strip()
        if not os.environ.get("ANTHROPIC_API_KEY") or not self.model:
            raise RuntimeError("Set ANTHROPIC_API_KEY and CLAUDE_BRAIN_MODEL in .env.")
        self.client, self.history, self.usage, self._lock = Anthropic(), [], None, threading.Lock()
    def ask(self, request):
        with self._lock:
            HOST.same_turn = False
            print(f"[BRAIN CALL] {request}")
            saved_len = len(self.history)
            self.history.append({"role": "user", "content": request})
            try:
                reply, gen = "Tool loop stopped after 4 rounds.", HOST.generation
                for _ in range(4):
                    if HOST.generation != gen:
                        reply = "Kill switch stopped this request."
                        break
                    response = self.client.messages.create(model=self.model, max_tokens=400, system=BRAIN_SYSTEM, tools=TOOLS, messages=self.history)
                    self.usage = response.usage
                    self.history.append({"role": "assistant", "content": _as_dicts(response.content)})
                    uses = [block for block in response.content if block.type == "tool_use"]
                    if not uses:
                        reply = "".join(block.text for block in response.content if block.type == "text").strip()
                        break
                    results = []
                    for block in uses:
                        output = "Kill switch stopped this request." if HOST.generation != gen else dispatch(block.name, block.input)
                        shown = f"{len(output)} chars" if block.name == "read_text_file" else output
                        print(f"[TOOL {block.name}] {shown[:180]}")
                        results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
                    self.history.append({"role": "user", "content": results})
                else:
                    self.history.append({"role": "assistant", "content": reply})
                trim_history(self.history)
                print(f"[BRAIN REPLY] {reply}")
                return reply or "Brain returned no text."
            except Exception:
                del self.history[saved_len:]
                raise

class KillGate(Gate):
    """Records the live Gate so trip() can clear audio already queued."""
    def __init__(self, enabled):
        super().__init__(enabled)
        HOST.gate = self

def _killed_response(call):
    print("[TOOL CANCELLED]")
    with HOST.lock:
        HOST.drop_turn = True
    return types.FunctionResponse(id=call.id, name=call.name or "", response={"result": KILL_SAY})

async def _send_tools(session, responses):
    if not responses:
        return
    try:
        await session.send_tool_response(function_responses=responses)
    except Exception:
        traceback.print_exc()

async def handle_tools(session, calls, brain, cancelled):
    task, gen, responses = asyncio.current_task(), HOST.generation, []
    with HOST.lock:
        HOST.tasks.add(task)
    try:
        for call in calls:
            if call.will_continue or (call.id and call.id in cancelled):
                continue
            try:
                if (call.name or "") == "consult_brain":
                    result = await asyncio.to_thread(brain.ask, str((call.args or {}).get("request", "")))
                else:
                    result = f"Unknown tool: {call.name}"
            except asyncio.CancelledError:
                responses.append(_killed_response(call))
                while task.cancelling():
                    task.uncancel()
                await _send_tools(session, responses)
                return
            except Exception:
                traceback.print_exc()
                result = "consult_brain failed. The raw traceback is printed above."
            if HOST.generation != gen or (call.id and call.id in cancelled):
                responses.append(_killed_response(call))
                continue
            responses.append(types.FunctionResponse(id=call.id, name=call.name or "", response={"result": result}))
        await _send_tools(session, responses)
    finally:
        with HOST.lock:
            HOST.tasks.discard(task)

def _on_live(msg, gate, status, brain, tasks, cancelled, session):
    cancel = msg.tool_call_cancellation
    if cancel and cancel.ids:
        cancelled.update(cancel.ids)
        print("[TOOL CANCELLED] " + ", ".join(cancel.ids))
    calls = msg.tool_call.function_calls if msg.tool_call else None
    if calls and session is not None:
        task = asyncio.create_task(handle_tools(session, calls, brain, cancelled))
        tasks.add(task)
        task.add_done_callback(lambda done: b4._finish(tasks, done))
    content = msg.server_content
    if msg.data:
        with HOST.lock:
            HOST.in_model_turn = True
            dropping = HOST.drop_turn
        if not dropping:
            gate.push(msg.data)
            mark(status, "SPEAKING")
    if not content:
        return
    spoken = content.output_transcription
    if spoken:
        with HOST.lock:
            HOST.in_model_turn = True
            dropping = HOST.drop_turn
        if spoken.text and not dropping:
            print(f"[JARVIS] {spoken.text}")
    heard = content.input_transcription
    if heard and heard.text:
        print(f"[YOU] {heard.text}")
        with HOST.lock:
            ended = HOST.drop_turn
            if ended:
                HOST.drop_turn = False
        if ended:
            mark(status, "LISTENING")
    if content.interrupted or content.turn_complete:
        with HOST.lock:
            HOST.in_model_turn = False
            HOST.drop_turn = False
        if content.interrupted:
            gate.clear()
        mark(status, "LISTENING")

async def recv(session, gate, status, brain, tasks):
    cancelled = set()
    while True:
        async for msg in session.receive():
            _on_live(msg, gate, status, brain, tasks, cancelled, session)

def _arm_voice():
    # brick4.run reads these names from its module. Swap them here; do not edit that file.
    b4.PERSONA, b4.VOICE_TOOL, b4.Gate = PERSONA, VOICE_TOOL, KillGate
    b4.handle_tools, b4.recv = handle_tools, recv
    real_mark = b4.mark
    def marked(status, name):
        HOST.status = status
        real_mark(status, name)
    b4.mark = marked

async def run(key, model, mic_id, speaker_id, guard, brain):
    HOST.loop = asyncio.get_running_loop()
    try:
        await b4.run(key, model, mic_id, speaker_id, guard, brain)
    finally:
        HOST.loop = HOST.gate = HOST.status = None
        HOST.tasks = set()

def _reset_host():
    with HOST.lock:
        proc, HOST.proc, HOST.pending = HOST.proc, None, None
    if proc is not None and proc.poll() is None:
        proc.kill()
    HOST.same_turn = HOST.in_model_turn = HOST.drop_turn = False
    HOST.gate = HOST.loop = HOST.status = None
    HOST.tasks = set()

def _self_check():
    try:
        _gate_check()
        assert MIC_QUEUE_MAX == 25
        mic_q = asyncio.Queue(maxsize=MIC_QUEUE_MAX)
        for i in range(30):
            enqueue(mic_q, bytes([i]))
        assert mic_q.qsize() == 25 and mic_q.get_nowait() == bytes([5])
        hits = []
        watch = EscWatch(lambda: hits.append(1))
        for stamp in (10.0, 10.2, 12.0, 12.5):
            watch.press(stamp)
        assert hits == [1]
        blocked = ("Format-Volume -DriveLetter C", "shutdown /s", "reg delete HKLM\\SOFTWARE\\x", "diskpart", "bcdedit /enum", "Restart-Computer", "Stop-Computer", "Remove-Item -Recurse C:\\", "Get-Content .env")
        assert all(dispatch("run_powershell", {"command": cmd}).startswith("BLOCKED_TIER_3") and HOST.pending is None for cmd in blocked)
        assert _why("run_powershell", {"command": "Get-Date"}) is None
        assert dispatch("trash_file", {"path": r"C:\Windows\System32\cmd.exe"}).startswith("BLOCKED_TIER_3")
        assert dispatch("move_or_rename", {"src": "C:\\", "dst": r"C:\Users\Public\x"}).startswith("BLOCKED_TIER_3")
        assert dispatch("move_or_rename", {"src": r"C:\Users\Public\a.txt", "dst": r"C:\Program Files\a.txt"}).startswith("BLOCKED_TIER_3")
        assert dispatch("trash_file", {"path": r"C:\Program Files (x86)\app"}).startswith("BLOCKED_TIER_3")
        assert HOST.pending is None and _secret_block(r"C:\jarvis-win\.env") == ".env"
        assert read_text_file(r"C:\no\such\folder\.env").startswith("BLOCKED_TIER_3")
        assert read_text_file(r"C:\no\such\credentials.json").startswith("BLOCKED_TIER_3")
        assert open_url("file:///C:/Windows").startswith("BLOCKED") and open_app("notepad & calc").startswith("Unknown")
        folder = tempfile.mkdtemp(prefix="jarvis5a_")
        src = os.path.join(folder, "note.txt")
        try:
            Path(src).write_text("ok", encoding="utf-8")
            assert dispatch("trash_file", {"path": src}).startswith("PENDING_APPROVAL")
            assert confirm_pending_action("approve").startswith("PENDING_APPROVAL") and os.path.exists(src)
            HOST.same_turn = False
            assert confirm_pending_action("cancel").startswith("Cancelled") and HOST.pending is None and os.path.exists(src)
            dispatch("trash_file", {"path": src})
            HOST.same_turn = False
            assert confirm_pending_action("approve").startswith("Recycle Bin") and not os.path.exists(src)
        finally:
            if os.path.exists(src):
                send2trash(src)
            os.rmdir(folder)
        proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "Start-Sleep -Seconds 30"], stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        gate = Gate(True)
        gate.push(b"\x01\x00" * 8)
        HOST.proc, HOST.pending, HOST.gate, HOST.status = proc, {"name": "x", "args": {}, "summary": "x"}, gate, {"now": "SPEAKING"}
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                trip()
            proc.wait(timeout=5)
            assert "[KILL SWITCH ACTIVATED]" in buf.getvalue() and "[LISTENING]" in buf.getvalue()
            assert HOST.pending is None and proc.poll() is not None and gate.take(2) == b"\x00\x00"
            assert HOST.drop_turn is False
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        _check_drop_turn()
        _check_history_rollback()
    finally:
        _reset_host()

def _check_drop_turn():
    class _Bit:
        def __init__(self, text):
            self.text = text
    class _Content:
        def __init__(self, jarvis="", you="", done=False):
            self.output_transcription = _Bit(jarvis) if jarvis else None
            self.input_transcription = _Bit(you) if you else None
            self.interrupted, self.turn_complete = False, done
    class _Live:
        def __init__(self, data=None, content=None):
            self.data, self.server_content = data, content
            self.tool_call = self.tool_call_cancellation = None
    def feed(msg, gate, status):
        _on_live(msg, gate, status, None, set(), set(), None)

    gate, status = Gate(True), {"now": "LISTENING"}
    HOST.proc = HOST.pending = None
    HOST.gate, HOST.status, HOST.tasks = gate, status, set()
    HOST.in_model_turn, HOST.drop_turn = True, False
    gate.push(b"\x01\x00" * 8)
    with redirect_stdout(io.StringIO()):
        trip()
    assert HOST.drop_turn is True and gate.take(2) == b"\x00\x00"
    spoken = io.StringIO()
    with redirect_stdout(spoken):
        feed(_Live(b"\x02\x00" * 4, _Content(jarvis="still going")), gate, status)
    assert "still going" not in spoken.getvalue() and status["now"] != "SPEAKING"
    assert gate.take(2) == b"\x00\x00" and HOST.drop_turn is True
    with redirect_stdout(io.StringIO()):
        feed(_Live(content=_Content(done=True)), gate, status)
    assert HOST.drop_turn is False and HOST.in_model_turn is False and status["now"] == "LISTENING"
    heard = io.StringIO()
    with redirect_stdout(heard):
        feed(_Live(content=_Content(jarvis="next line")), gate, status)
    assert "[JARVIS] next line" in heard.getvalue()
    HOST.in_model_turn, HOST.drop_turn, HOST.tasks = False, True, set()
    with redirect_stdout(io.StringIO()):
        trip()
    assert HOST.drop_turn is False

def _check_history_rollback():
    brain = Brain.__new__(Brain)
    brain.history, brain._lock, brain.model = [{"role": "user", "content": "keep"}], threading.Lock(), "x"
    class _Boom:
        def create(self, **kwargs):
            raise RuntimeError("boom")
    brain.client = type("C", (), {"messages": _Boom()})()
    try:
        with redirect_stdout(io.StringIO()):
            brain.ask("new")
    except RuntimeError:
        pass
    else:
        raise AssertionError("ask should raise")
    assert brain.history == [{"role": "user", "content": "keep"}]

def main():
    try:
        _self_check()
        key, model, mic_id, speaker_id, env_guard = load_settings()
        require_mme(mic_id, "Mic", True)
        require_mme(speaker_id, "Speaker", False)
        brain, guard = Brain(), ask_guard(env_guard)
        _arm_voice()
        _start_kill_switch()
        print(f"[MODE] {'Half-Duplex, echo guard ON' if guard else 'Full-Duplex, barge-in ON'}")
        print(f"[MODEL] {model}")
        print(f"[BRAIN] {brain.model}")
        print("[KILL] Esc twice within 450 ms stops speech and PowerShell.")
        asyncio.run(run(key, model, mic_id, speaker_id, guard, brain))
    except KeyboardInterrupt:
        print("\n[STOPPED]")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
