"""Brick 8: async coding workers on the Brick 7 daily driver. Earlier brick files stay untouched."""
import asyncio, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback, winreg
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import audio_devices
import brick4_jarvis as b4
import brick5a_power as b5
import brick5b_tray as b5b
import brick6_resilient as b6
import brick7_memory as b7
from dotenv import load_dotenv
import numpy as np
from google import genai
from google.genai import types
ROOT, LOG_DIR = Path(__file__).resolve().parent, Path(__file__).resolve().parent / "logs"
MAX_CONCURRENT, WORKER_TIMEOUT_S, TAIL = 2, 300, 3000
WORKERS_FILE = ROOT / "workers.json"
AUDIO_CONFIG = ROOT / "audio_config.json"
_LIVE, _ASK, _DISPATCH, _CONFIRM = {"session": None}, b5.Brain.ask, b5.dispatch, b5.confirm_pending_action
_RULES = " Worker tools list_workers, worker_status, stop_worker, and inspect_cli_worker are Tier 1 and run now. start_coding_worker and register_worker are Tier 2. If the user asks for a worker that list_workers does not show, call inspect_cli_worker first, read its real flags, then offer register_worker. On PENDING_APPROVAL, ask for Confirm or Cancel and do not say it started. On a later reply, call confirm_pending_action. Never run a third worker while two are active. Never aim a worker at C:\\Windows, Program Files, System32, a drive root, .env, credentials, or a destructive OS command. Never put secrets in workers.json. Double-Esc stops speech and PowerShell only. Stop workers with stop_worker."
STATIC_BLOCK = {"type": "text", "text": b7.STATIC_BLOCK["text"] + _RULES, "cache_control": {"type": "ephemeral"}}  # block 2 stays uncached
PERSONA = b7.PERSONA + " For background coding, a worker, worker status, or stopping a worker, always call consult_brain and speak its answer."
WORKER_TOOLS = [
    b5._t("list_workers", "Tier 1. Installed coding CLIs and recent workers."), b5._t("worker_status", "Tier 1. State, exit code, log path, and recent output for one job.", "job_id"),
    b5._t("stop_worker", "Tier 1. Stop one running worker, or all.", "job_id"), b5._t("inspect_cli_worker", "Tier 1. Read live --help for one CLI name. No spaces or shell characters.", "command_name"),
    b5._t("start_coding_worker", "Tier 2. Stage one coding worker until confirm_pending_action.", "engine", "workdir", "task"),
    {"name": "register_worker", "description": "Tier 2. Stage a workers.json entry until confirm_pending_action. args_json is a JSON list of strings and must contain {task} unless interactive is true.", "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "cmd": {"type": "string"}, "args_json": {"type": "string"}, "interactive": {"type": "boolean"}}, "required": ["name", "cmd", "args_json"]}},
]
# Flags from this PC's --help. -a never is a codex root option, so it stays before exec. --approve-for-me selects the workspace-write sandbox and cannot be combined with -s. agy -p needs a prompt.
_BUILTIN = {
    "grok": {"cmd": "grok", "args": ["--always-approve", "-p", "{task}"], "headless": True},
    "codex": {"cmd": "codex", "args": ["-a", "never", "exec", "--skip-git-repo-check", "--approve-for-me", "{task}"], "headless": True},
    "gemini": {"cmd": "gemini", "args": ["-p", "{task}", "--approval-mode", "auto_edit"], "headless": True},
    "claude": {"cmd": "claude", "args": ["-p", "{task}"], "headless": True},
    "agy": {"cmd": "agy", "args": ["--mode", "auto", "-p", "{task}"], "headless": True},
    "omp": {"cmd": "omp", "args": ["--auto-approve", "--no-session", "-p", "{task}"], "headless": True},
}
_CLI_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_SLUG = re.compile(r"^[a-z0-9._-]+$")
def _reg_text(root, subkey):
    try:
        with winreg.OpenKey(root, subkey) as key:
            value, _kind = winreg.QueryValueEx(key, "Path")
    except FileNotFoundError:
        return ""
    except Exception:
        traceback.print_exc(); return ""
    return os.path.expandvars(value) if isinstance(value, str) else ""
def _live_path():
    try:
        chunks = [
            _reg_text(winreg.HKEY_CURRENT_USER, r"Environment"),
            _reg_text(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            os.environ.get("PATH", ""),
        ]
        seen, out = set(), []
        for chunk in chunks:
            for part in (chunk or "").split(os.pathsep):
                item = part.strip().strip('"')
                if not item: continue
                key = os.path.normcase(os.path.normpath(item))
                if key in seen: continue
                seen.add(key); out.append(item)
        return os.pathsep.join(out) if out else os.environ.get("PATH", "")
    except Exception:
        traceback.print_exc(); return os.environ.get("PATH", "")
def _custom():
    path = WORKERS_FILE
    if not path.is_file(): return {}
    try: data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        traceback.print_exc(); print(f"[WORKERS] Ignoring malformed {path}"); return {}
    if not isinstance(data, dict):
        print(f"[WORKERS] Ignoring malformed {path}"); return {}
    out = {}
    for raw, spec in data.items():
        name = str(raw).strip().lower()
        if not name or not isinstance(spec, dict):
            print(f"[WORKERS] Ignoring {raw} in {path}"); continue
        cmd = spec.get("cmd")
        if not isinstance(cmd, str) or not cmd.strip():
            print(f"[WORKERS] Ignoring {name} in {path}"); continue
        if spec.get("interactive") is True:
            out[name] = {"cmd": cmd.strip(), "args": [], "headless": False}; continue
        args = spec.get("args")
        if not isinstance(args, list) or not args or not all(isinstance(part, str) for part in args) or not any("{task}" in part for part in args):
            print(f"[WORKERS] Ignoring {name} in {path}"); continue
        out[name] = {"cmd": cmd.strip(), "args": list(args), "headless": True}
    return out
def _adapters():
    found = dict(_BUILTIN); found.update(_custom()); return found
def _scan():
    path = _live_path(); rows = []
    for name, spec in _adapters().items():
        exe = shutil.which(spec["cmd"], path=path)
        if exe: rows.append((name, spec, exe))
    return rows
def _label(name, spec): return name if spec.get("headless", True) else f"{name} detected (interactive only)"
def _command(spec, exe, task): return [exe, *[part.replace("{task}", task) for part in spec["args"]]]
def _task_block(task):
    if b5._PS_BAD.search(task or ""): return "destructive PowerShell pattern"
    low = (task or "").lower()
    return ".env or credential file" if ".env" in low or "credential" in low else b5._secret_block(task or "")
def _short(task):
    text = " ".join((task or "").split())
    return text[:77] + "..." if len(text) > 80 else text
def _snippet(tail):
    for line in reversed((tail or "").splitlines()):
        clean = " ".join(line.split())
        if clean: return clean[:120]
    return ""
def _kill_tree(proc):
    if proc is None or proc.poll() is not None: return
    try: subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=8, check=False)
    except Exception: traceback.print_exc()
    if proc.poll() is None:
        try: proc.kill()
        except Exception: traceback.print_exc()
class Job:
    def __init__(self, job_id, engine, workdir, task, cmd, log_path):
        self.job_id, self.engine, self.workdir, self.task, self.cmd, self.log_path = job_id, engine, workdir, task, cmd, log_path
        self.status, self.exit_code, self.t0, self.ended, self.tail, self.proc, self.thread = "running", None, time.monotonic(), None, "", None, None
    def elapsed(self): return (self.ended or time.monotonic()) - self.t0
class WorkerManager:
    def __init__(self):
        self.lock, self.jobs, self.hooks, self.alerts, self.state, self.log_dir, self._n = threading.Lock(), {}, [], [], None, LOG_DIR, 0
    def installed(self): return [_label(name, spec) for name, spec, _exe in _scan()]
    def running(self):
        with self.lock: return sum(job.status == "running" for job in self.jobs.values())
    def launch(self, args):
        if self.running() >= MAX_CONCURRENT: return f"BLOCKED: {MAX_CONCURRENT} workers already running. Stop one first."
        why = b5._path_block(args["workdir"]) or _task_block(args["task"])
        if why: return b5._deny(why)
        with self.lock:
            self._n += 1; job_id = f"w{self._n:04d}"
            job = Job(job_id, args["engine"], args["workdir"], args["task"], args["cmd"], self.log_dir / f"worker_{job_id}.log")
            self.jobs[job_id] = job
            try: job.proc = subprocess.Popen(args["cmd"], cwd=args["workdir"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
            except Exception as exc:
                traceback.print_exc(); job.tail = f"{type(exc).__name__}: {exc}"; _end(job, "failed")
                return f"Failed to start {job_id}: {job.tail}"
        job.thread = threading.Thread(target=_watch, args=(job,), name=f"worker-{job_id}", daemon=True); job.thread.start()
        return f"Started {job_id} ({job.engine}). Log: {job.log_path}"
    def status_text(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            return f"No worker {job_id}." if job is None else f"{job.job_id} {job.engine} {job.status} exit={job.exit_code} {job.elapsed():.0f}s\nlog: {job.log_path}\n{job.tail[-1200:]}"
    def list_text(self):
        with self.lock: jobs, alerts = list(self.jobs.values())[-8:], list(self.alerts[-3:])
        lines = [f"Engines: {', '.join(self.installed()) or 'none'}"] + [f"{job.job_id} {job.engine} {job.status} {job.workdir} {job.elapsed():.0f}s" for job in jobs]
        if alerts: lines.append("Unspoken: " + " | ".join(alerts))
        return "\n".join(lines)
    def stop(self, job_id):
        if str(job_id).strip().lower() == "all":
            with self.lock: ids = [job.job_id for job in self.jobs.values() if job.status == "running"]
            return "\n".join(self.stop(one) for one in ids) or "No running workers."
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None: return f"No worker {job_id}."
            if job.status != "running": return f"{job_id} is {job.status}."
            proc = job.proc; _end(job, "stopped")
        _kill_tree(proc); return f"Stopped {job_id}."
    def note(self, text):
        with self.lock:
            self.alerts.append(text); del self.alerts[:-8]
MGR = WorkerManager()
def _spoken(job):
    line = f"Worker {job.job_id} ({job.engine}) {job.status}."
    if job.status != "done":
        err = _snippet(job.tail)
        if err: line += f" Error: {err}."
    return line + " Say one short Roman Punjabi or Hinglish sentence. Do not call tools."
async def _say(session, line):
    await session.send_client_content(turns=b5.types.Content(role="user", parts=[b5.types.Part(text=line)]), turn_complete=True)
def _logged(done):
    err = None if done.cancelled() else done.exception()
    if err: traceback.print_exception(type(err), err, err.__traceback__)
def _queue_say(session, line): asyncio.create_task(_say(session, line)).add_done_callback(_logged)
def _tray(state, text):
    notify = getattr(getattr(state, "icon", None), "notify", None)
    if notify is None: return
    try: notify(text, "J.A.R.V.I.S.")
    except Exception: traceback.print_exc()
def _alert(job):
    line, state, session, loop = _spoken(job), MGR.state, _LIVE["session"], b5.HOST.loop
    if session is not None and state is not None and not state.muted and not b5.HOST.in_model_turn and loop is not None and loop.is_running():
        try: loop.call_soon_threadsafe(_queue_say, session, line); return
        except Exception: traceback.print_exc()
    MGR.note(line); _tray(state, line)
def _finish(job):
    print(f"[WORKER DONE] {job.job_id} ({job.engine}) status={job.status} exit={job.exit_code} ({job.elapsed():.0f}s)"); _alert(job)
    for fn in list(MGR.hooks):
        try: fn(job)
        except Exception: traceback.print_exc()
def _pump(job):
    job.log_path.parent.mkdir(parents=True, exist_ok=True)
    with job.log_path.open("w", encoding="utf-8", newline="\n") as handle:
        for line in job.proc.stdout:
            handle.write(line); handle.flush()
            with MGR.lock: job.tail = (job.tail + line)[-TAIL:]
def _watch(job):
    try:
        reader = threading.Thread(target=_pump, args=(job,), name=f"log-{job.job_id}", daemon=True); reader.start()
        try: code = job.proc.wait(timeout=WORKER_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            with MGR.lock:
                if job.status == "running": _end(job, "timeout")
            _kill_tree(job.proc); job.proc.wait(timeout=5); code = job.proc.returncode
        with MGR.lock:
            if job.status == "running": job.exit_code = code; _end(job, "done" if code == 0 else "failed")
            elif job.exit_code is None:
                job.exit_code = job.proc.returncode
                if job.ended is None: job.ended = time.monotonic()
        reader.join(timeout=2)
    except Exception:
        traceback.print_exc(); _kill_tree(job.proc)
        with MGR.lock:
            if job.status == "running": _end(job, "failed")
            elif job.ended is None: job.ended = time.monotonic()
    finally: _finish(job)
def _end(job, status):
    job.status = status
    if job.ended is None: job.ended = time.monotonic()
def _strip_thinking(history):
    if not isinstance(history, list): return history
    for msg in history:
        if not isinstance(msg, dict) or msg.get("role") != "assistant" or not isinstance(msg.get("content"), list): continue
        kept = [block for block in msg["content"] if not (isinstance(block, dict) and block.get("type") in {"thinking", "redacted_thinking"})]
        msg["content"] = kept or [{"type": "text", "text": "(ok)"}]
    return history
def _signature_error(exc):
    text = str(exc).lower()
    return "thinking" in text and "signature" in text
def _thinking_left(history):
    if not isinstance(history, list): return False
    for msg in history:
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list) and any(isinstance(block, dict) and block.get("type") in {"thinking", "redacted_thinking"} for block in content): return True
    return False
def inspect_cli_worker(command_name):
    name = (command_name or "").strip()
    if not _CLI_NAME.fullmatch(name): return f"Rejected command name: {name or '(empty)'}"
    exe = shutil.which(name, path=_live_path())
    if not exe: return f"{name} is not installed."
    try:
        proc = subprocess.run([exe, "--help"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        help_text = (proc.stdout or "")[:2500]
    except Exception as exc:
        traceback.print_exc(); return f"{name} at {exe} failed --help: {type(exc).__name__}: {exc}"
    return f"{name} at {exe}\n{help_text}"
def _as_bool(value):
    return value is True or (isinstance(value, str) and value.strip().lower() in {"1", "true", "yes"})
def register_worker(name, cmd, args_json, interactive=False):
    slug, command = (name or "").strip(), (cmd or "").strip()
    if not _SLUG.fullmatch(slug): return f"Rejected worker name: {slug or '(empty)'}"
    if not _CLI_NAME.fullmatch(command): return f"Rejected command: {command or '(empty)'}"
    if shutil.which(command, path=_live_path()) is None: return f"{command} is not installed."
    try: args = json.loads(args_json if args_json is not None else "[]")
    except Exception:
        traceback.print_exc(); return "args_json must be a JSON list of strings."
    if not isinstance(args, list) or not all(isinstance(part, str) for part in args): return "args_json must be a JSON list of strings."
    flag = _as_bool(interactive)
    if not flag and not any("{task}" in part for part in args): return "args_json must include {task} unless interactive is true."
    entry = {"cmd": command, "interactive": True} if flag else {"cmd": command, "args": list(args)}
    shown = command if flag else " ".join([command, *args])
    summary = f"register worker {slug} in workers.json using {shown}"
    with b5.HOST.lock:
        if b5.HOST.pending: return b5._pending_text(b5.HOST.pending["summary"])
        b5.HOST.pending, b5.HOST.same_turn = {"name": "register_worker", "args": {"name": slug, "entry": entry}, "summary": summary}, True
    return b5._pending_text(summary)
def _commit_worker(args):
    path = WORKERS_FILE
    try:
        current = {}
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict): raise ValueError("workers.json must be a JSON object")
            current = loaded
        current[args["name"]] = args["entry"]
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        traceback.print_exc(); return f"Failed to register {args.get('name', 'worker')}: {type(exc).__name__}: {exc}"
    return f"Registered {args['name']}."
def start_coding_worker(engine, workdir, task):
    engine, task = (engine or "").strip().lower(), task or ""
    row = next((item for item in _scan() if item[0] == engine), None)
    if row is None: return f"{engine or 'that engine'} is not installed."
    _name, spec, exe = row
    if not spec.get("headless", True): return f"{engine} detected (interactive only)."
    cmd = _command(spec, exe, task)
    folder = Path(workdir)
    if not folder.is_dir(): return f"Not a folder: {workdir}"
    if MGR.running() >= MAX_CONCURRENT: return f"BLOCKED: {MAX_CONCURRENT} workers already running. Stop one first."
    why = b5._path_block(str(folder)) or _task_block(task)
    if why: return b5._deny(why)
    summary = f"run {engine} worker in {folder}: {_short(task)}"
    with b5.HOST.lock:
        if b5.HOST.pending: return b5._pending_text(b5.HOST.pending["summary"])
        b5.HOST.pending, b5.HOST.same_turn = {"name": "start_coding_worker", "args": {"engine": engine, "workdir": str(folder), "task": task, "cmd": cmd}, "summary": summary}, True
    return b5._pending_text(summary)
def _confirm(decision):
    choice = "approve" if (choice := (decision or "").strip().lower()) == "confirm" else choice
    with b5.HOST.lock:
        action = b5.HOST.pending
        if not (action and action.get("name") in {"start_coding_worker", "register_worker"}): action = None
        elif b5.HOST.same_turn: return b5._pending_text(action["summary"])
        elif choice in {"approve", "cancel"}: b5.HOST.pending = None
        else: return "Say approve or cancel. The action is still waiting."
    if action is None: return _CONFIRM(decision)
    if choice == "cancel": return f"Cancelled: {action['summary']}"
    return _commit_worker(action["args"]) if action["name"] == "register_worker" else MGR.launch(action["args"])
def _dispatch(name, args):
    args = args or {}
    if name == "list_workers": return MGR.list_text()
    if name == "worker_status": return MGR.status_text(str(args.get("job_id", "")))
    if name == "stop_worker": return MGR.stop(str(args.get("job_id", "")))
    if name == "inspect_cli_worker": return inspect_cli_worker(str(args.get("command_name", "")))
    if name == "start_coding_worker": return start_coding_worker(str(args.get("engine", "")), str(args.get("workdir", "")), str(args.get("task", "")))
    if name == "register_worker": return register_worker(str(args.get("name", "")), str(args.get("cmd", "")), str(args.get("args_json", "")), args.get("interactive", False))
    return _confirm(str(args.get("decision", ""))) if name == "confirm_pending_action" else b7._dispatch(name, args)
def _blocks():
    return [STATIC_BLOCK, {"type": "text", "text": b7.STORE.prompt_block() if b7.STORE is not None else "Live memory: none saved yet."}]
def _ask(self, request):
    with b7._ASK_LOCK:
        b5.BRAIN_SYSTEM = _blocks()
        history = getattr(self, "history", None)
        try:
            _strip_thinking(history)
            try: return _ASK(self, request)
            except Exception as exc:
                if not _signature_error(exc): raise
                snapshot = json.dumps(history, default=str) if isinstance(history, list) else None
                _strip_thinking(history)
                changed = isinstance(history, list) and json.dumps(history, default=str) != snapshot
                if not changed or _thinking_left(history):
                    if isinstance(history, list): history.clear()
                    print("[BRAIN RECOVERY] Cleared stale thinking history")
                return _ASK(self, request)
        finally: _strip_thinking(getattr(self, "history", None))
def _install(store):
    b7._install(store); b5.PERSONA = PERSONA
    extra = [tool for tool in WORKER_TOOLS if tool["name"] not in {item["name"] for item in b5.TOOLS}]
    if extra: b5.TOOLS = [*b5.TOOLS, *extra]
    b5.dispatch, b5.confirm_pending_action, b5.Brain.ask = _dispatch, _confirm, _ask
async def _recv(session, gate, status, brain, tasks):
    _LIVE["session"] = session
    try: await b5.recv(session, gate, status, brain, tasks)
    finally:
        if _LIVE["session"] is session: _LIVE["session"] = None
class WarmupGate(b5.KillGate):
    """Drop mic audio for 0.8s after the capture callback first runs.

    brick4 constructs the gate before the Live WebSocket connects, so a
    deadline set in __init__ can expire during the handshake. The window
    starts on the first drop_mic() call, which is the open microphone.
    """

    def __init__(self, enabled):
        super().__init__(enabled)
        self._warmup_until = None

    def drop_mic(self):
        now = time.monotonic()
        if self._warmup_until is None:
            self._warmup_until = now + 0.8
        if now < self._warmup_until:
            return True
        return super().drop_mic()

    def trigger_warmup(self, seconds=0.6):
        """Mute the mic briefly while a new capture device opens."""
        self._warmup_until = time.monotonic() + float(seconds)

def _arm():
    b5._arm_voice()
    b4.Gate = WarmupGate
    b4.recv = _recv
def _open_logs():
    try: LOG_DIR.mkdir(parents=True, exist_ok=True); os.startfile(os.fspath(LOG_DIR))
    except Exception: traceback.print_exc()
def _is_selected(state, kind, device_id):
    with state.lock:
        current = getattr(state, "mic_id" if kind == "mic" else "speaker_id", None)
    return current == device_id
def _select_audio(state, kind, device_id, device_name):
    with state.lock:
        current = state.mic_id if kind == "mic" else state.speaker_id
        if current == device_id:
            return
        if kind == "mic":
            state.mic_id = device_id
            state.mic_name = device_name
        else:
            state.speaker_id = device_id
            state.speaker_name = device_name
        mic_name = state.mic_name
        speaker_name = state.speaker_name
        router = getattr(state, "router", None)
    audio_devices.save_audio_config(AUDIO_CONFIG, mic_name, speaker_name)
    label = "Mic" if kind == "mic" else "Speaker"
    print(f"[AUDIO] {label} -> {device_name}")
    icon = getattr(state, "icon", None)
    refresh = getattr(icon, "update_menu", None)
    if refresh is not None:
        try:
            refresh()
        except Exception:
            traceback.print_exc()
    # The Live socket stays up. Swap one stream, or let the next connect use the saved id.
    if router is None:
        return
    if kind == "mic":
        gate = b5.HOST.gate
        if gate is not None and not gate.closed:
            gate.trigger_warmup(0.6)
        router.switch_mic(device_id)
        return
    router.switch_speaker(device_id)
def _device_item(state, kind, device):
    device_id, device_name = device["id"], device["name"]
    def choose(_icon, _item):
        _select_audio(state, kind, device_id, device_name)
    def checked(_item):
        return _is_selected(state, kind, device_id)
    return b5b.pystray.MenuItem(device_name, choose, checked=checked, radio=True)
def _device_submenu(state, kind):
    def items():
        listed = audio_devices.list_mme_devices("input" if kind == "mic" else "output")
        for device in listed:
            yield _device_item(state, kind, device)
    return b5b.pystray.Menu(items)
def _menu(state):
    items, item = list(b7._menu(state).items), b5b.pystray.MenuItem
    insert_at = 0
    for index, entry in enumerate(items):
        if str(entry.text).startswith("Audio Mode:"):
            insert_at = index + 1
    items[insert_at:insert_at] = [
        item("Microphone", _device_submenu(state, "mic")),
        item("Speaker", _device_submenu(state, "speaker")),
    ]
    items.insert(-1, item(lambda _i: f"Stop All Workers ({MGR.running()} running)", lambda: MGR.stop("all")))
    items.insert(-1, item("Open Worker Logs Folder", lambda: _open_logs()))
    return b5b.pystray.Menu(*items)
async def _run_live(state, key, model, guard, brain):
    """One Gemini Live call. Device changes swap streams and keep this socket."""
    loop = asyncio.get_running_loop()
    b5.HOST.loop = loop
    tasks = set()
    mic_q = asyncio.Queue(maxsize=b4.MIC_QUEUE_MAX)
    gate = WarmupGate(guard)
    status = {"now": ""}
    router = None

    def on_mic(indata, frames, time_info, sd_status):
        if sd_status:
            print(f"[MIC] {sd_status}")
        if gate.closed or gate.drop_mic():
            return
        try:
            loop.call_soon_threadsafe(b4.enqueue, mic_q, indata.tobytes())
        except RuntimeError:
            traceback.print_exc()

    def on_speaker(outdata, frames, time_info, sd_status):
        if sd_status:
            print(f"[SPEAKER] {sd_status}")
        outdata[:] = np.frombuffer(gate.take(frames * 2), dtype=np.int16).reshape(-1, 1)

    try:
        client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=b4.PERSONA,
            tools=[b4.VOICE_TOOL],
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )
        async with client.aio.live.connect(model=model, config=config) as session:
            print("[CONNECTED]")
            try:
                with state.lock:
                    router = audio_devices.AudioRouter(
                        state.mic_id, state.speaker_id, on_mic, on_speaker,
                    )
                    state.router = router
                router.start()
                b4.mark(status, "LISTENING")
                await asyncio.gather(
                    b4.send_mic(session, mic_q),
                    _recv(session, gate, status, brain, tasks),
                )
            finally:
                gate.closed = True
                for task in list(tasks):
                    task.cancel()
                with state.lock:
                    if getattr(state, "router", None) is router:
                        state.router = None
                if router is not None:
                    router.close()
    finally:
        b5.HOST.loop = None
        b5.HOST.gate = None
        b5.HOST.status = None
        b5.HOST.tasks = set()

def _voice(state, key, model, brain):
    def run(guard, same):
        asyncio.run(_run_live(state, key, model, guard, same))
    try:
        b6._loop(state, run, brain)
    finally:
        print("[VOICE STOPPED]")
def _join_workers():
    MGR.stop("all"); [job.thread.join(timeout=3) for job in list(MGR.jobs.values()) if job.thread not in (None, threading.current_thread())]
def _stamp(path): return path.stat().st_mtime_ns if path.exists() else None
def _names(): return [name for name, _spec, _exe in _scan()]
def _put_env(name, value):
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value
def _audio_self_check(root):
    global AUDIO_CONFIG, _run_live
    folder = root / "audio"
    folder.mkdir()
    real_audio = ROOT / "audio_config.json"
    before = _stamp(real_audio)
    saved_query = audio_devices.sd.query_devices
    saved_hosts = audio_devices.sd.query_hostapis
    saved_default = audio_devices._default_device_id
    saved_replace = audio_devices.os.replace
    saved_mic = os.environ.get("MIC_DEVICE_ID")
    saved_speaker = os.environ.get("SPEAKER_DEVICE_ID")
    saved_run, saved_loop, saved_live = b5.run, b6._loop, _run_live
    saved_config, saved_host_loop = AUDIO_CONFIG, b5.HOST.loop
    devices = [
        {"name": "WASAPI Mic", "index": 0, "hostapi": 1, "max_input_channels": 2, "max_output_channels": 0},
        {"name": "USB Condenser", "index": 1, "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0},
        {"name": "Headset Mic", "index": 2, "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0},
        {"name": "WASAPI Speaker", "index": 3, "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2},
        {"name": "Headphones", "index": 4, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
        {"name": "Speakers", "index": 5, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
        {"name": "MME Idle", "index": 6, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 0},
        {"name": "Microsoft Sound Mapper - Input", "index": 7, "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0},
        {"name": "Microsoft Sound Mapper - Output", "index": 8, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
    ]
    apis = (
        {"name": "Windows MME", "devices": [1, 2, 4, 5, 7, 8], "default_input_device": 1, "default_output_device": 4},
        {"name": "Windows WASAPI", "devices": [0, 3], "default_input_device": 0, "default_output_device": 3},
    )
    fake = {"devices": devices, "apis": apis, "default": {"input": 0, "output": 3}}
    def query_devices(device=None, kind=None):
        if device is not None or kind is not None:
            raise AssertionError("device listing must call query_devices() with no arguments")
        return fake["devices"]
    def query_hostapis(index=None):
        if index is None:
            return fake["apis"]
        return fake["apis"][index]
    def default_device_id(kind):
        return fake["default"][kind]
    try:
        audio_devices.sd.query_devices = query_devices
        audio_devices.sd.query_hostapis = query_hostapis
        audio_devices._default_device_id = default_device_id
        listed_in = [item["name"] for item in audio_devices.list_mme_devices("input")]
        listed_out = [item["name"] for item in audio_devices.list_mme_devices("output")]
        assert listed_in == ["USB Condenser", "Headset Mic"]
        assert listed_out == ["Headphones", "Speakers"]
        assert "Microsoft Sound Mapper - Input" not in listed_in
        assert "Microsoft Sound Mapper - Output" not in listed_out
        held_devices = fake["devices"]
        fake["devices"] = [devices[-2], devices[-1]]
        assert [item["name"] for item in audio_devices.list_mme_devices("input")] == ["Microsoft Sound Mapper - Input"]
        assert [item["name"] for item in audio_devices.list_mme_devices("output")] == ["Microsoft Sound Mapper - Output"]
        fake["devices"] = held_devices
        target = folder / "audio_config.json"
        _put_env("MIC_DEVICE_ID", "1")
        _put_env("SPEAKER_DEVICE_ID", "4")
        audio_devices.save_audio_config(target, "Headset Mic", "Speakers")
        assert audio_devices.resolve_devices(target) == (2, "Headset Mic", 5, "Speakers")
        audio_devices.save_audio_config(target, "Gone Mic", "Gone Speaker")
        _put_env("MIC_DEVICE_ID", "2")
        _put_env("SPEAKER_DEVICE_ID", "3")
        assert audio_devices.resolve_devices(target) == (2, "Headset Mic", 4, "Headphones")
        target.unlink()
        _put_env("MIC_DEVICE_ID", None)
        _put_env("SPEAKER_DEVICE_ID", None)
        fake["default"] = {"input": 1, "output": 4}
        assert audio_devices.resolve_devices(target) == (1, "USB Condenser", 4, "Headphones")
        _put_env("MIC_DEVICE_ID", "2")
        assert audio_devices.resolve_devices(target) == (2, "Headset Mic", 4, "Headphones")
        fake["devices"] = [devices[0], devices[3]]
        try:
            audio_devices.resolve_devices(target)
            raise AssertionError("WASAPI-only devices must fail")
        except RuntimeError as exc:
            assert "MME" in str(exc) and "microphone" in str(exc).lower()
        fake["devices"] = [devices[1]]
        try:
            audio_devices.resolve_devices(target)
            raise AssertionError("missing MME output must fail")
        except RuntimeError as exc:
            assert "MME" in str(exc) and "speaker" in str(exc).lower()
        fake["devices"] = devices
        replaced = []
        def spy_replace(src, dst):
            replaced.append((Path(src).name, Path(dst).name))
            return saved_replace(src, dst)
        audio_devices.os.replace = spy_replace
        audio_devices.save_audio_config(target, "Headset Mic", "Speakers")
        audio_devices.os.replace = saved_replace
        assert replaced == [("audio_config.json.tmp", "audio_config.json")]
        assert not target.with_name(target.name + ".tmp").exists()
        assert json.loads(target.read_text(encoding="utf-8")) == {"mic_name": "Headset Mic", "speaker_name": "Speakers"}
        audio_devices.sd.query_devices = saved_query
        audio_devices.sd.query_hostapis = saved_hosts
        audio_devices._default_device_id = saved_default
        _put_env("MIC_DEVICE_ID", saved_mic)
        _put_env("SPEAKER_DEVICE_ID", saved_speaker)
        mics = audio_devices.list_mme_devices("input")
        speakers = audio_devices.list_mme_devices("output")
        assert mics and speakers
        live = folder / "live-audio.json"
        audio_devices.save_audio_config(live, mics[-1]["name"], speakers[-1]["name"])
        assert audio_devices.resolve_devices(live) == (mics[-1]["id"], mics[-1]["name"], speakers[-1]["id"], speakers[-1]["name"])
        audio_devices.save_audio_config(live, "missing-mic-name", "missing-speaker-name")
        fallback = audio_devices.resolve_devices(live)
        assert fallback[0] in {item["id"] for item in mics} and fallback[1] != "missing-mic-name"
        assert fallback[2] in {item["id"] for item in speakers} and fallback[3] != "missing-speaker-name"
        state = b6._state(True)
        with state.lock:
            state.mic_id, state.mic_name = mics[0]["id"], mics[0]["name"]
            state.speaker_id, state.speaker_name = speakers[0]["id"], speakers[0]["name"]
            state.guard = True
        menu_items = list(_menu(state).items)
        assert [entry.text for entry in menu_items].index("Microphone") == 4
        assert [entry.text for entry in menu_items].index("Speaker") == 5
        mic_rows = list(menu_items[4].submenu.items)
        speaker_rows = list(menu_items[5].submenu.items)
        assert [row.text for row in mic_rows] == [item["name"] for item in mics]
        assert [row.text for row in speaker_rows] == [item["name"] for item in speakers]
        assert [row.checked for row in mic_rows] == [item["id"] == mics[0]["id"] for item in mics]
        assert [row.checked for row in speaker_rows] == [item["id"] == speakers[0]["id"] for item in speakers]
        assert all(row.radio for row in mic_rows) and all(row.radio for row in speaker_rows)
        AUDIO_CONFIG = folder / "clicked.json"
        class Icon:
            def __init__(self):
                self.refreshed = 0
            def update_menu(self):
                self.refreshed += 1
        state.icon = Icon()
        b5.HOST.loop = None
        picked = mics[-1]
        heard = speakers[-1]
        same = io.StringIO()
        with redirect_stdout(same):
            _select_audio(state, "mic", mics[0]["id"], mics[0]["name"])
            _select_audio(state, "speaker", speakers[0]["id"], speakers[0]["name"])
        assert "[RECONNECTING]" not in same.getvalue()
        assert not AUDIO_CONFIG.exists()
        assert state.icon.refreshed == 0
        out = io.StringIO()
        with redirect_stdout(out):
            _select_audio(state, "mic", picked["id"], picked["name"])
            _select_audio(state, "speaker", heard["id"], heard["name"])
        text = out.getvalue()
        assert f"[AUDIO] Mic -> {picked['name']}" in text and f"[AUDIO] Speaker -> {heard['name']}" in text
        assert "[RECONNECTING]" not in text and state.phase != "RECONNECTING" and state.guard is True
        with state.lock:
            assert state.mic_id == picked["id"] and state.mic_name == picked["name"]
            assert state.speaker_id == heard["id"] and state.speaker_name == heard["name"]
        saved = json.loads(AUDIO_CONFIG.read_text(encoding="utf-8"))
        assert saved == {"mic_name": picked["name"], "speaker_name": heard["name"]}
        assert state.icon.refreshed == 2 and not (folder / "clicked.json.tmp").exists()
        written = AUDIO_CONFIG.read_bytes()
        repeat = io.StringIO()
        with redirect_stdout(repeat):
            _select_audio(state, "mic", picked["id"], picked["name"])
            _select_audio(state, "speaker", heard["id"], heard["name"])
        assert "[RECONNECTING]" not in repeat.getvalue()
        assert AUDIO_CONFIG.read_bytes() == written
        assert state.icon.refreshed == 2
        made = []
        class FakeStream:
            def __init__(self, kind, device_id, callback, fail):
                self.kind, self.device_id, self.callback, self.fail = kind, device_id, callback, fail
                self.started = self.stopped = self.closed = False
            def start(self):
                if self.fail:
                    raise RuntimeError(f"cannot open {self.kind} {self.device_id}")
                self.started = True
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True
        def factory(kind, device_id, callback):
            stream = FakeStream(kind, device_id, callback, fail=(kind == "input" and device_id == 99))
            made.append(stream)
            return stream
        on_mic, on_speaker = lambda *_a: None, lambda *_a: None
        router = audio_devices.AudioRouter(1, 4, on_mic, on_speaker, stream_factory=factory)
        router.start()
        router.switch_mic(2)
        assert made[0].stopped and made[0].closed
        assert made[1].started and not made[1].stopped and not made[1].closed
        assert made[2].device_id == 2 and made[2].started and made[2].callback is on_mic
        router.switch_speaker(5)
        assert made[2].started and not made[2].stopped and not made[2].closed
        assert made[1].stopped and made[1].closed
        assert made[3].device_id == 5 and made[3].started and made[3].callback is on_speaker
        failed = io.StringIO()
        with redirect_stderr(failed):
            router.switch_mic(99)
        assert "RuntimeError" in failed.getvalue()
        assert made[2].stopped and made[2].closed
        assert made[4].device_id == 99 and made[4].closed and not made[4].started
        assert made[5].device_id == 2 and made[5].started and made[5].callback is on_mic
        assert made[3].started and not made[3].stopped and not made[3].closed
        assert router.mic_id == 2 and router.speaker_id == 5
        router.close()
        assert made[5].stopped and made[5].closed and made[3].stopped and made[3].closed
        router.close()
        seen = []
        class Stub:
            def start(self):
                self.started = True
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True
        def spy_input(**kwargs):
            seen.append(("input", kwargs))
            return Stub()
        def spy_output(**kwargs):
            seen.append(("output", kwargs))
            return Stub()
        saved_input, saved_output = audio_devices.sd.InputStream, audio_devices.sd.OutputStream
        audio_devices.sd.InputStream, audio_devices.sd.OutputStream = spy_input, spy_output
        try:
            bare = audio_devices.AudioRouter(3, 6, on_mic, on_speaker)
            bare.start()
            bare.close()
        finally:
            audio_devices.sd.InputStream, audio_devices.sd.OutputStream = saved_input, saved_output
        assert seen[0][1]["device"] == 3 and seen[0][1]["samplerate"] == 16000
        assert seen[0][1]["channels"] == 1 and seen[0][1]["dtype"] == "int16" and seen[0][1]["blocksize"] == 1600
        assert seen[1][1]["device"] == 6 and seen[1][1]["samplerate"] == 24000 and seen[1][1]["blocksize"] == 2400
        assert "sd._terminate" not in Path(audio_devices.__file__).read_text(encoding="utf-8")
        class HotRouter:
            def __init__(self):
                self.mics, self.speakers = [], []
            def switch_mic(self, device_id):
                self.mics.append(device_id)
            def switch_speaker(self, device_id):
                self.speakers.append(device_id)
        class HotLoop:
            def __init__(self):
                self.calls = []
            def is_running(self):
                return True
            def call_soon_threadsafe(self, fn, *args):
                self.calls.append(fn)
        class HotGate:
            def __init__(self):
                self.closed, self.warmups = False, []
            def trigger_warmup(self, seconds=0.6):
                self.warmups.append(seconds)
        hot_router, hot_loop, hot_gate = HotRouter(), HotLoop(), HotGate()
        saved_gate, saved_tasks, sentinel = b5.HOST.gate, b5.HOST.tasks, object()
        b5.HOST.gate, b5.HOST.loop, b5.HOST.tasks = hot_gate, hot_loop, {sentinel}
        state.router, state.phase, state.force = hot_router, "LISTENING", False
        mic_alt = next((item for item in mics if item["id"] != state.mic_id), {"id": state.mic_id + 1, "name": "Alt Mic"})
        spk_alt = next((item for item in speakers if item["id"] != state.speaker_id), {"id": state.speaker_id + 1, "name": "Alt Speaker"})
        try:
            hot_out = io.StringIO()
            with redirect_stdout(hot_out):
                _select_audio(state, "mic", mic_alt["id"], mic_alt["name"])
                _select_audio(state, "speaker", spk_alt["id"], spk_alt["name"])
            assert "[RECONNECTING]" not in hot_out.getvalue() and not hot_loop.calls
            assert state.phase == "LISTENING" and state.force is False and not state.quitting
            assert sentinel in b5.HOST.tasks and b5.HOST.tasks == {sentinel}
            assert hot_router.mics == [mic_alt["id"]] and hot_router.speakers == [spk_alt["id"]]
            assert hot_gate.warmups == [0.6]
        finally:
            state.router = None
            b5.HOST.gate, b5.HOST.tasks, b5.HOST.loop = saved_gate, saved_tasks, None
        captured = {}
        async def fake_live(live_state, key, model, guard, brain):
            with live_state.lock:
                captured["ids"] = (live_state.mic_id, live_state.speaker_id)
            captured["guard"] = guard
        def once(live_state, run, brain, now=None, pause=None):
            run(True, brain)
        _run_live, b6._loop = fake_live, once
        with state.lock:
            state.mic_id, state.speaker_id = picked["id"], heard["id"]
        with redirect_stdout(io.StringIO()):
            _voice(state, "key", "model", object())
        assert captured["ids"] == (picked["id"], heard["id"]) and captured["guard"] is True
        with state.lock:
            state.mic_id, state.speaker_id = mics[0]["id"], speakers[0]["id"]
        with redirect_stdout(io.StringIO()):
            _voice(state, "key", "model", object())
        assert captured["ids"] == (mics[0]["id"], speakers[0]["id"])
        saved_b4 = {
            name: getattr(b4, name)
            for name in ("PERSONA", "VOICE_TOOL", "Gate", "handle_tools", "recv", "mark")
        }
        saved_host_gate = b5.HOST.gate
        try:
            _arm()
            assert b4.Gate is WarmupGate
            gate = WarmupGate(True)
            assert gate._warmup_until is None
            assert gate.drop_mic() is True
            assert gate._warmup_until is not None and time.monotonic() < gate._warmup_until
            gate._warmup_until = time.monotonic() - 1
            assert gate.drop_mic() is False
            gate.trigger_warmup(0.6)
            assert gate.drop_mic() is True and time.monotonic() < gate._warmup_until
        finally:
            for name, value in saved_b4.items():
                setattr(b4, name, value)
            b5.HOST.gate = saved_host_gate
    finally:
        audio_devices.sd.query_devices = saved_query
        audio_devices.sd.query_hostapis = saved_hosts
        audio_devices._default_device_id = saved_default
        audio_devices.os.replace = saved_replace
        b5.run, b6._loop, _run_live = saved_run, saved_loop, saved_live
        b5.HOST.loop = saved_host_loop
        AUDIO_CONFIG = saved_config
        _put_env("MIC_DEVICE_ID", saved_mic)
        _put_env("SPEAKER_DEVICE_ID", saved_speaker)
        assert _stamp(real_audio) == before
def _self_check():
    global WORKERS_FILE, _ASK, AUDIO_CONFIG
    root, store = Path(tempfile.mkdtemp(prefix="jarvis8-")), None
    real = {name: _stamp(b7.MEMORY_DIR / name) for name in ("jarvis_memory.db", "MEMORY.md")}
    saved = {name: getattr(b5, name) for name in ("PERSONA", "TOOLS", "dispatch", "confirm_pending_action", "BRAIN_SYSTEM")}
    saved_ask, saved_store, saved_file, saved_path, opened = b5.Brain.ask, b7.STORE, WORKERS_FILE, os.environ.get("PATH", ""), None
    saved_inner, real_workers = _ASK, _stamp(saved_file)
    saved_audio, real_audio = AUDIO_CONFIG, _stamp(ROOT / "audio_config.json")
    try:
        assert MAX_CONCURRENT == 2 and WORKER_TIMEOUT_S == 300 and ROOT == Path(__file__).resolve().parent
        assert ("C:" + "\\jarvis-win") not in Path(__file__).read_text(encoding="utf-8")
        codex = _command(_BUILTIN["codex"], "codex", "say hi")
        assert codex == ["codex", "-a", "never", "exec", "--skip-git-repo-check", "--approve-for-me", "say hi"] and codex.index("-a") < codex.index("exec")
        assert _BUILTIN["grok"]["args"] == ["--always-approve", "-p", "{task}"] and _BUILTIN["claude"]["args"] == ["-p", "{task}"]
        assert _BUILTIN["gemini"]["args"] == ["-p", "{task}", "--approval-mode", "auto_edit"] and _BUILTIN["agy"]["args"] == ["--mode", "auto", "-p", "{task}"]
        assert _command(_BUILTIN["omp"], "omp", "say hi") == ["omp", "--auto-approve", "--no-session", "-p", "say hi"] and _BUILTIN["omp"]["headless"] is True
        sample = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": [{"type": "thinking", "thinking": "secret", "signature": "stale"}, {"type": "text", "text": "keep-me"}, {"type": "tool_use", "id": "t1", "name": "list_workers", "input": {}}, {"type": "redacted_thinking", "data": "hide"}]},
            {"role": "assistant", "content": [{"type": "thinking", "signature": "only"}]},
            {"role": "assistant", "content": "plain"},
        ]
        _strip_thinking(sample)
        assert sample[0]["content"] == "hi" and sample[3]["content"] == "plain"
        assert sample[1]["content"] == [{"type": "text", "text": "keep-me"}, {"type": "tool_use", "id": "t1", "name": "list_workers", "input": {}}]
        assert sample[2]["content"] == [{"type": "text", "text": "(ok)"}]
        brain = type("B", (), {})(); brain.history = [{"role": "assistant", "content": [{"type": "thinking", "thinking": "x", "signature": "bad"}, {"type": "text", "text": "keep-me"}]}]
        calls = {"n": 0}
        def _fake_ask(self, request):
            calls["n"] += 1
            if calls["n"] == 1: raise RuntimeError("Invalid signature in thinking block")
            return "healed"
        _ASK = _fake_ask
        healed = io.StringIO()
        with redirect_stdout(healed):
            assert _ask(brain, "ping") == "healed"
        assert calls["n"] == 2 and brain.history == [] and "[BRAIN RECOVERY] Cleared stale thinking history" in healed.getvalue()
        _ASK = saved_inner
        bin_dir, work = root / "bin", root / "repo"; bin_dir.mkdir(); work.mkdir(); MGR.log_dir, b5.confirm_pending_action = root / "logs", _confirm
        shim = f'@echo off\r\n"{sys.executable}" -c "%~1"\r\n'
        (bin_dir / "jb8py.cmd").write_bytes(shim.encode("mbcs")); (bin_dir / "jb8gui.cmd").write_text("@echo off\r\n", encoding="ascii"); (bin_dir / "jb8bad.exe").write_text("not a pe", encoding="ascii")
        (bin_dir / "claude.cmd").write_text("@echo off\r\n", encoding="ascii")
        (bin_dir / "jb8help.cmd").write_text("@echo off\r\necho JB8-HELP-OK\r\n", encoding="ascii")
        os.environ["PATH"] = str(bin_dir) + os.pathsep + saved_path; WORKERS_FILE = root / "workers.json"
        help_text = inspect_cli_worker("jb8help")
        assert "JB8-HELP-OK" in help_text and "jb8help.cmd" in help_text.lower() and inspect_cli_worker("omp & dir").startswith("Rejected command name:") and "not installed" in inspect_cli_worker("jb8missing")
        good = {"jb8py": {"cmd": "jb8py", "args": ["{task}"]}, "jb8gui": {"cmd": "jb8gui", "interactive": True}, "jb8bad": {"cmd": "jb8bad", "args": ["{task}"]}}
        WORKERS_FILE.write_text(json.dumps(good), encoding="utf-8")
        live = _live_path()
        assert os.path.normcase(str(bin_dir)) in {os.path.normcase(os.path.normpath(part)) for part in live.split(os.pathsep) if part}
        reg_hit = False
        for hive, sub in ((winreg.HKEY_CURRENT_USER, r"Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            text = _reg_text(hive, sub)
            if not text: continue
            os.environ["PATH"] = str(bin_dir)
            narrowed = {os.path.normcase(os.path.normpath(part)) for part in _live_path().split(os.pathsep) if part}
            reg_hit = any(os.path.normcase(os.path.normpath(part.strip().strip('"'))) in narrowed for part in text.split(os.pathsep) if part.strip())
            os.environ["PATH"] = str(bin_dir) + os.pathsep + saved_path
            if reg_hit: break
        assert reg_hit
        opened = winreg.OpenKey
        winreg.OpenKey = lambda *_a, **_k: (_ for _ in ()).throw(FileNotFoundError("registry offline"))
        try: assert "jb8py" in _names()
        finally: winreg.OpenKey = opened
        assert "jb8py" in _names() and "jb8gui detected (interactive only)" in MGR.installed()
        (bin_dir / "jb8py.cmd").unlink(); assert "jb8py" not in _names() and "not installed" in start_coding_worker("jb8py", str(work), "print('x')") and b5.HOST.pending is None
        (bin_dir / "jb8py.cmd").write_bytes(shim.encode("mbcs")); assert "jb8py" in _names()
        hit = next((exe for name, _spec, exe in _scan() if name == "claude"), None)
        assert hit is not None and os.path.normcase(hit).startswith(os.path.normcase(str(bin_dir)))
        (bin_dir / "claude.cmd").unlink()
        hit = next((exe for name, _spec, exe in _scan() if name == "claude"), None)
        assert hit is None or not os.path.normcase(hit).startswith(os.path.normcase(str(bin_dir)))
        buf = io.StringIO()
        WORKERS_FILE.write_text("{", encoding="utf-8")
        with redirect_stdout(buf): _scan()
        assert "Ignoring malformed" in buf.getvalue() and "jb8py" not in _names()
        WORKERS_FILE.write_text(json.dumps({**good, "bad-entry": "nope"}), encoding="utf-8")
        noted = io.StringIO()
        with redirect_stdout(noted): _scan()
        assert "Ignoring bad-entry" in noted.getvalue() and "jb8py" in _names()
        WORKERS_FILE.write_text(json.dumps(good), encoding="utf-8")
        assert "interactive only" in start_coding_worker("jb8gui", str(work), "hello") and b5.HOST.pending is None
        for folder, task in ((r"C:\Windows", "list files"), ("C:\\", "list files"), (str(work), "Get-Content .env")):
            assert start_coding_worker("jb8py", folder, task).startswith("BLOCKED_TIER_3") and b5.HOST.pending is None
        ev, icon, state = threading.Event(), type("Icon", (), {"message": "", "title": ""})(), b6._state(True)
        icon.notify = lambda message, title=None: setattr(icon, "message", message) or setattr(icon, "title", title)
        state.icon, state.muted, MGR.state = icon, True, state
        MGR.hooks.append(lambda job: ev.set() if job.task.startswith("print") else None)
        staged = start_coding_worker("jb8py", str(work), "print('brick8-ok')")
        assert staged.startswith("PENDING_APPROVAL") and "run jb8py worker in" in staged and "Confirm or Cancel" in staged
        assert b5.HOST.pending["args"]["cmd"][0].lower().endswith("jb8py.cmd") and b5.HOST.pending["args"]["cmd"][1] == "print('brick8-ok')"
        assert b5.confirm_pending_action("approve").startswith("PENDING_APPROVAL") and MGR.running() == 0
        b5.HOST.same_turn = False
        out = io.StringIO()
        with redirect_stdout(out):
            assert b5.confirm_pending_action("approve").startswith("Started") and ev.wait(15)
        done = next(job for job in MGR.jobs.values() if job.task.startswith("print"))
        assert "[WORKER DONE]" in out.getvalue() and done.status == "done" and done.exit_code == 0 and "brick8-ok" in done.log_path.read_text(encoding="utf-8") and "brick8-ok" in MGR.status_text(done.job_id)
        assert "Error:" not in _spoken(done) and icon.message and done.job_id in icon.message and MGR.alerts
        assert done.ended is not None; frozen = done.elapsed(); time.sleep(0.05); assert done.elapsed() == frozen
        running_before = MGR.running()
        bad_staged = start_coding_worker("jb8bad", str(work), "nope")
        assert bad_staged.startswith("PENDING_APPROVAL"); b5.HOST.same_turn = False
        failed_text = b5.confirm_pending_action("approve")
        bad = next(job for job in MGR.jobs.values() if job.engine == "jb8bad")
        assert failed_text.startswith("Failed to start") and bad.status == "failed" and bad.thread is None and MGR.running() == running_before and bad.tail and "Error:" in _spoken(bad) and len(_snippet(bad.tail)) <= 120
        assert bad.ended is not None; bad_frozen = bad.elapsed(); time.sleep(0.05); assert bad.elapsed() == bad_frozen
        def launch(task, count):
            assert start_coding_worker("jb8py", str(work), task).startswith("PENDING_APPROVAL") and b5.confirm_pending_action("approve").startswith("PENDING_APPROVAL") and MGR.running() == count
            b5.HOST.same_turn = False
            assert b5.confirm_pending_action("approve").startswith("Started") and MGR.running() == count + 1
        launch("import time; time.sleep(30)", 0); launch("import time; time.sleep(30)", 1)
        third = start_coding_worker("jb8py", str(work), "import time; time.sleep(30)")
        assert third.startswith("BLOCKED:") and "2" in third and b5.HOST.pending is None and MGR.running() == 2
        sleeps = [job for job in MGR.jobs.values() if job.status == "running"]
        with redirect_stdout(io.StringIO()): b5.trip()
        assert all(job.proc.poll() is None for job in sleeps) and MGR.running() == 2
        t0 = time.monotonic(); assert MGR.stop(sleeps[0].job_id).startswith("Stopped"); sleeps[0].proc.wait(timeout=3)
        assert time.monotonic() - t0 < 3 and "Stopped" in MGR.stop("all")
        for job in sleeps: job.proc.wait(timeout=3); assert job.proc.poll() is not None and job.ended is not None
        (bin_dir / "jb8reg.cmd").write_text("@echo off\r\n", encoding="ascii")
        staged_reg = register_worker("jb8reg", "jb8reg", json.dumps(["--go", "{task}"]), False)
        assert staged_reg.startswith("PENDING_APPROVAL") and "register worker jb8reg in workers.json using jb8reg --go {task}" in staged_reg
        assert b5.HOST.pending["name"] == "register_worker" and "jb8reg" not in json.loads(WORKERS_FILE.read_text(encoding="utf-8"))
        assert b5.confirm_pending_action("approve").startswith("PENDING_APPROVAL") and "jb8reg" not in _names()
        b5.HOST.same_turn = False
        assert b5.confirm_pending_action("approve").startswith("Registered jb8reg") and b5.HOST.pending is None
        assert json.loads(WORKERS_FILE.read_text(encoding="utf-8"))["jb8reg"] == {"cmd": "jb8reg", "args": ["--go", "{task}"]} and "jb8reg" in _names()
        texts = [item.text for item in _menu(b6._state(True)).items]
        assert len(texts) == 13 and texts[4] == "Microphone" and texts[5] == "Speaker"
        assert texts[-3].startswith("Stop All Workers (") and texts[-2] == "Open Worker Logs Folder" and texts[-1] == "Exit J.A.R.V.I.S."
        assert {"Toggle Voice (Ctrl+Shift+Space)", "Audio Mode: Speakers (Half-Duplex)", "Audio Mode: Headphones (Full-Duplex)", "Microphone", "Speaker", "Reconnect Voice Now", "Kill / Stop Speech (Double-Esc)", "Open Memory File (MEMORY.md)"} <= set(texts)
        assert any(text.startswith("Open ") and text.endswith(" Folder") and "Logs" not in text and "Memory" not in text for text in texts)
        proc = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "logs/worker_test.log"], capture_output=True, text=True)
        assert proc.returncode == 0 and proc.stdout.strip() == "logs/worker_test.log", proc.stdout + proc.stderr
        store = b7.MemoryStore(root / "mem"); b7.STORE = store
        assert store.remember("desk", "Fenda speakers", "hardware").startswith("Remembered")
        blocks = _blocks()
        assert blocks[0] is STATIC_BLOCK and blocks[0]["cache_control"] == {"type": "ephemeral"} and "start_coding_worker" in blocks[0]["text"] and "inspect_cli_worker" in blocks[0]["text"] and "register_worker" in blocks[0]["text"] and "remember_fact" in blocks[0]["text"]
        assert "cache_control" not in blocks[1] and "desk" in blocks[1]["text"] and "desk" not in blocks[0]["text"] and PERSONA.startswith(b7.PERSONA) and "consult_brain" in PERSONA
        async def _send(self, *, turns, turn_complete=True): self.turns, self.turn_complete = turns, turn_complete
        sess, loop = type("S", (), {})(), type("L", (), {"is_running": lambda self: True, "call_soon_threadsafe": lambda self, fn, *a: setattr(self, "hit", (fn, a))})()
        sess.send_client_content, state.muted = _send.__get__(sess, type(sess)), False
        _LIVE["session"], b5.HOST.loop, b5.HOST.in_model_turn = sess, loop, False
        _alert(done); assert loop.hit == (_queue_say, (sess, _spoken(done)))
        asyncio.run(_say(sess, "Worker w0001 (grok) done."))
        assert sess.turn_complete is True and sess.turns.role == "user" and sess.turns.parts[0].text.startswith("Worker w0001")
        _audio_self_check(root)
    finally:
        WORKERS_FILE, os.environ["PATH"], _LIVE["session"], _ASK = saved_file, saved_path, None, saved_inner
        AUDIO_CONFIG = saved_audio
        if opened is not None: winreg.OpenKey = opened
        _join_workers(); MGR.jobs.clear(); MGR.hooks.clear(); MGR.alerts.clear(); MGR.state, MGR.log_dir = None, LOG_DIR
        if store is not None: store.close()
        b7.STORE = saved_store
        for name, value in saved.items(): setattr(b5, name, value)
        b5.Brain.ask = saved_ask; b5._reset_host(); shutil.rmtree(root, ignore_errors=True)
        assert {name: _stamp(b7.MEMORY_DIR / name) for name in real} == real and _stamp(saved_file) == real_workers
        assert _stamp(ROOT / "audio_config.json") == real_audio
def _close_memory():
    store = b7.STORE
    if store is None: return
    try:
        with store.lock: store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception: traceback.print_exc()
    store.close()
def _boot():
    load_dotenv(ROOT / ".env")
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_VOICE_MODEL", "").strip()
    if not key or not model:
        raise RuntimeError("Set GEMINI_API_KEY and GEMINI_VOICE_MODEL in .env.")
    flag = os.environ.get("SPEAKER_ECHO_GUARD", "true").strip().lower()
    guard = flag in {"1", "true", "yes", "on"}
    mic_id, mic_name, speaker_id, speaker_name = audio_devices.resolve_devices(AUDIO_CONFIG)
    store = b7.MemoryStore(b7.MEMORY_DIR)
    _install(store)
    _arm()
    brain, state = b5.Brain(), b6._state(guard)
    with state.lock:
        state.mic_id = mic_id
        state.mic_name = mic_name
        state.speaker_id = speaker_id
        state.speaker_name = speaker_name
    MGR.state = state
    b5._start_kill_switch()
    mode = "Half-Duplex, echo guard ON" if guard else "Full-Duplex, barge-in ON"
    memory = "FTS5" if store.fts5 else "LIKE"
    print(f"[MODE] {mode}\n[MODEL] {model}\n[BRAIN] {brain.model}\n[MEMORY] {memory} {store.db_path}")
    print("[KILL] Esc twice within 450 ms stops speech and PowerShell. It does not stop coding workers.\n[HOTKEY] Ctrl+Shift+Space pauses or resumes the mic.\n[RECONNECT] Live drops wait 2, 4, 8, then 15s. A muted drop waits in STANDBY.")
    print(f"[AUDIO] Mic -> {mic_name} (ID {mic_id})")
    print(f"[AUDIO] Speaker -> {speaker_name} (ID {speaker_id})")
    print(f"[WORKERS] {', '.join(MGR.installed()) or 'none'} | max {MAX_CONCURRENT} | logs {LOG_DIR}")
    state.voice = threading.Thread(target=_voice, name="jarvis-voice", daemon=True, args=(state, key, model, brain))
    state.voice.start()
    state.hotkeys = b5b.keyboard.GlobalHotKeys({b5b.HOTKEY: lambda: b6.toggle_voice(state, True)})
    state.hotkeys.start()
    threading.Thread(target=b6._watch, args=(state,), name="jarvis-icon", daemon=True).start()
    state.icon = b5b.pystray.Icon("jarvis", b5b.draw_icon(b6._color(state)), b6._status_text(state), _menu(state))
    state.icon.run()
    return state
def main():
    argv, state = sys.argv[1:], None
    try:
        if "--check" in argv or "--check-only" in argv:
            _self_check(); b7._self_check(); b6._self_check(); b5b._self_check(); b5._self_check()
            print("[CHECK] Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.")
            if "--check-only" in argv: return
        else: print("[START] Daily launch. --check runs the full safety check.")
        state = _boot()
    except KeyboardInterrupt: print("\n[STOPPED]")
    finally:
        _join_workers(); b6.stop_session(state) if state is not None else None; _close_memory()
if __name__ == "__main__":
    try: main()
    except Exception: traceback.print_exc(); sys.exit(1)
