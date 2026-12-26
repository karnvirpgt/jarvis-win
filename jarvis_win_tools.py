"""Native Windows daily tools and the session log used by Brick 9."""

import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from fnmatch import fnmatch
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager
from uuid import UUID
from dotenv import dotenv_values

import brick5a_power as b5
import brick8_workers as legacy

_SECRET = re.compile(
    r"\b(?:sk-ant-|AIza|ghp_|xai-)[\w-]*"
    r"|[\x22']?(?:password|api[_-]?key)[\x22']?\s*[:=]\s*(?:\x22(?:\\.|[^\x22])*\x22|'[^']*'|[^\s,;&}]+)"
    r"|(?:-----)?BEGIN (?:[A-Z]+ )*PRIVATE KEY(?:-----)?.*?(?:(?:-----)?END (?:[A-Z]+ )*PRIVATE KEY(?:-----)?|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_SKIP = {".git", ".venv", "node_modules", "__pycache__"}


def redact(text):
    return _SECRET.sub("[REDACTED]", str(text))


def _scrub(value):
    if isinstance(value, dict):
        return {redact(key): ("[REDACTED]" if re.fullmatch(r"password|api[_-]?key", str(key), re.I)
                              else _scrub(item)) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    return redact(value) if isinstance(value, str) else value


class SessionLogger:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()

    def path(self, suffix, now=None):
        return self.folder / f"session_{(now or datetime.now()).date()}.{suffix}"

    def write(self, event, *, limit=None, **data):
        now = datetime.now().astimezone()
        record = {"timestamp": now.isoformat(timespec="milliseconds"), "event": event}
        for key, value in data.items():
            cleaned = redact(value) if isinstance(value, str) else json.dumps(_scrub(value), ensure_ascii=False, default=str)
            record[key] = cleaned if limit is None or len(cleaned) <= limit else cleaned[:limit - 3] + "..."
        details = " ".join(f"{key}={record[key]}" for key in data)
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            with self.path("log", now).open("a", encoding="utf-8") as human:
                human.write(f"{record['timestamp']} [{event}] {details}\n")
                human.flush()
            with self.path("jsonl", now).open("a", encoding="utf-8") as structured:
                structured.write(json.dumps(record, ensure_ascii=False) + "\n")
                structured.flush()

    def open_today(self):
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.path("log")
            path.touch(exist_ok=True)
        os.startfile(path)


def path_problem(path):
    text = os.fspath(path).strip().strip('"')
    if not text or text.startswith(("\\\\", "//")) or ":" in text[2:] or re.match(r"^[a-z]:[^\\/]", text, re.I):
        return "unsupported path"
    original = Path(b5._norm(text))
    for candidate in (original, original.resolve()):
        for part in candidate.parts[1:]:
            folded = part.rstrip(" .").lower()
            if folded in {"windows", "system32", "syswow64", "program files", "program files (x86)", ".ssh", ".aws"}:
                return "system or credential directory"
            if why := b5._secret_block(part.rstrip(" .")):
                return why
        if why := b5._path_block(str(candidate)):
            return why
        if candidate.is_file() and candidate.stat().st_nlink > 1:
            return "file with multiple hard links"
    return None


def _atomic(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_text_file(path, content):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic(target, content)
    return f"Wrote {target}."


def edit_file(path, old_text, new_text):
    target = Path(path)
    with target.open(encoding="utf-8", newline="") as handle:
        text = handle.read()
    first = text.find(old_text)
    if not old_text or first < 0 or text.find(old_text, first + 1) >= 0:
        return "Edit refused. The original text must match exactly once."
    _atomic(target, text[:first] + new_text + text[first + len(old_text):])
    return f"Edited {target}."


def search_files(folder, pattern, text_query=""):
    if not Path(folder).is_dir():
        return "Folder not found."
    matches = []
    for parent, dirs, files in os.walk(folder):
        dirs[:] = [name for name in dirs if name.lower() not in _SKIP
                   and not os.path.isjunction(Path(parent, name))
                   and not path_problem(Path(parent, name))]
        for name in files:
            path = Path(parent, name)
            if not fnmatch(name, pattern) or path_problem(path) or not path.is_file():
                continue
            if text_query:
                with path.open(encoding="utf-8", errors="replace") as handle:
                    if not any(text_query.casefold() in line.casefold() for line in handle):
                        continue
            matches.append(str(path))
            if len(matches) == 40:
                return "\n".join(matches)
    return "\n".join(matches) or "No matches."


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn


_user = c.WinDLL("user32", use_last_error=True)
_kernel = c.WinDLL("kernel32", use_last_error=True)
_ole = c.WinDLL("ole32", use_last_error=True)
_enum_callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def _windows():
    visible = _api(_user, "IsWindowVisible", w.BOOL, w.HWND)
    length = _api(_user, "GetWindowTextLengthW", c.c_int, w.HWND)
    title = _api(_user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
    windows = []

    @_enum_callback
    def visit(hwnd, _):
        if visible(hwnd) and (size := length(hwnd)):
            buffer = c.create_unicode_buffer(size + 1)
            if title(hwnd, buffer, len(buffer)):
                windows.append((hwnd, buffer.value))
        return True

    if not _api(_user, "EnumWindows", w.BOOL, _enum_callback, w.LPARAM)(visit, 0):
        raise c.WinError(c.get_last_error())
    return windows


def list_windows():
    return "\n".join(title for _, title in _windows()) or "No visible titled windows."


def focus_window(title_substring):
    query = title_substring.strip().casefold()
    matches = [(hwnd, title) for hwnd, title in _windows() if query and query in title.casefold()]
    if len(matches) != 1:
        return f"Found {len(matches)} matching windows. Use a unique title."
    hwnd, title = matches[0]
    if _api(_user, "IsIconic", w.BOOL, w.HWND)(hwnd):
        _api(_user, "ShowWindow", w.BOOL, w.HWND, c.c_int)(hwnd, 9)
    if _api(_user, "SetForegroundWindow", w.BOOL, w.HWND)(hwnd):
        return f"Focused {title}."
    return f"Windows refused to focus {title}."


@contextmanager
def _clipboard(owner=None):
    if not _api(_user, "OpenClipboard", w.BOOL, w.HWND)(owner):
        raise c.WinError(c.get_last_error())
    try:
        yield
    finally:
        _api(_user, "CloseClipboard", w.BOOL)()


def clipboard_read():
    with _clipboard():
        if not _api(_user, "IsClipboardFormatAvailable", w.BOOL, w.UINT)(13):
            return "Clipboard is empty or contains no text."
        handle = _api(_user, "GetClipboardData", w.HANDLE, w.UINT)(13)
        pointer = _api(_kernel, "GlobalLock", c.c_void_p, w.HGLOBAL)(handle)
        if not pointer:
            raise c.WinError(c.get_last_error())
        try:
            size = _api(_kernel, "GlobalSize", c.c_size_t, w.HGLOBAL)(handle)
            text = c.wstring_at(pointer, min(size // 2, 3000)).split("\0", 1)[0]
            return text or "Clipboard is empty."
        finally:
            _api(_kernel, "GlobalUnlock", w.BOOL, w.HGLOBAL)(handle)


def clipboard_write(text):
    if "\0" in text:
        return "Clipboard text cannot contain null characters."
    # A message-only window owns the clipboard even when running without a console.
    create = _api(_user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR,
                  w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
    owner = create(0, "STATIC", None, 0, 0, 0, 0, 0, c.c_void_p(-3), None, None, None)
    if not owner:
        raise c.WinError(c.get_last_error())
    memory = None
    try:
        data = (text + "\0").encode("utf-16-le")
        memory = _api(_kernel, "GlobalAlloc", w.HGLOBAL, w.UINT, c.c_size_t)(2, len(data))
        pointer = _api(_kernel, "GlobalLock", c.c_void_p, w.HGLOBAL)(memory)
        if not pointer:
            raise c.WinError(c.get_last_error())
        c.memmove(pointer, data, len(data))
        _api(_kernel, "GlobalUnlock", w.BOOL, w.HGLOBAL)(memory)
        with _clipboard(owner):
            if not _api(_user, "EmptyClipboard", w.BOOL)() or not _api(_user, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)(13, memory):
                raise c.WinError(c.get_last_error())
            memory = None  # Windows owns it after SetClipboardData succeeds.
        return "Copied text to the clipboard."
    finally:
        if memory:
            _api(_kernel, "GlobalFree", w.HGLOBAL, w.HGLOBAL)(memory)
        _api(_user, "DestroyWindow", w.BOOL, w.HWND)(owner)


def _guid(text):
    return (c.c_ubyte * 16).from_buffer_copy(UUID(text).bytes_le)


def _hr(code):
    if code < 0:
        raise OSError(f"Windows Core Audio HRESULT 0x{code & 0xffffffff:08X}")


def _com(obj, slot, result, *types):
    table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
    return c.WINFUNCTYPE(result, c.c_void_p, *types)(table[slot])


@contextmanager
def _endpoint_volume():
    ptr, out = c.c_void_p, c.POINTER(c.c_void_p)
    enum, device, volume = ptr(), ptr(), ptr()
    _hr(_api(_ole, "CoInitializeEx", c.c_long, ptr, w.DWORD)(None, 2))
    try:
        cls = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
        iid = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
        _hr(_api(_ole, "CoCreateInstance", c.c_long, ptr, ptr, w.DWORD, ptr, out)(cls, None, 1, iid, c.byref(enum)))
        _hr(_com(enum, 4, c.c_long, c.c_int, c.c_int, out)(enum, 0, 0, c.byref(device)))
        iid = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")
        _hr(_com(device, 3, c.c_long, ptr, w.DWORD, ptr, out)(device, iid, 23, None, c.byref(volume)))
        yield volume
    finally:
        for obj in (volume, device, enum):
            if obj:
                _com(obj, 2, w.ULONG)(obj)
        _api(_ole, "CoUninitialize", None)()


def set_volume(action, level=None):
    action = action.strip().lower()
    if action not in {"mute", "unmute", "up", "down", "set"}:
        return "Use mute, unmute, up, down, or set."
    if action == "set" and (type(level) is not int or not 0 <= level <= 100):
        return "Volume must be an integer from 0 to 100."
    with _endpoint_volume() as volume:
        if action in {"mute", "unmute"}:
            _hr(_com(volume, 14, c.c_long, w.BOOL, c.c_void_p)(volume, action == "mute", None))
            return "Muted." if action == "mute" else "Unmuted."
        current = c.c_float()
        read = _com(volume, 9, c.c_long, c.POINTER(c.c_float))
        if action != "set":
            _hr(read(volume, c.byref(current)))
            level = max(0, min(100, round(current.value * 100) + (5 if action == "up" else -5)))
        _hr(_com(volume, 7, c.c_long, c.c_float, c.c_void_p)(volume, level / 100, None))
        _hr(read(volume, c.byref(current)))
        return f"Volume is {round(current.value * 100)}%."


class RedactingStream:
    """Mirror legacy traceback writes, filtering before either sink."""

    def __init__(self, console, logger=None):
        self.console, self.logger, self.local = console, logger, threading.local()

    def write(self, text):
        pem = getattr(self.local, "pem", False)
        if re.search(r"BEGIN (?:[A-Z]+ )*PRIVATE KEY", text, re.I):
            pem = True
        clean = "[REDACTED]" if pem else redact(text)
        self.local.pem = pem and not re.search(r"END (?:[A-Z]+ )*PRIVATE KEY", text, re.I)
        self.console.write(clean)
        if self.logger and clean.strip():
            self.logger.write("ERROR", traceback=clean)
        return len(text)

    def flush(self):
        self.console.flush()


def receiver(turn_context):
    async def receive(session, gate, live_status, brain, tasks):
        cancelled, heard, spoken = set(), [], []
        turn = None
        logger = brain.logger

        def flush(parts, event):
            if parts:
                logger.write(event, text="".join(parts))
                parts.clear()

        try:
            while True:
                async for msg in session.receive():
                    content = msg.server_content
                    if content is not None:
                        for field, parts in (("input_transcription", heard), ("output_transcription", spoken)):
                            transcript = getattr(content, field)
                            if transcript and transcript.text:
                                if field == "input_transcription" and turn is None:
                                    turn = object()
                                if field == "input_transcription" or not b5.HOST.drop_turn:
                                    parts.append(transcript.text)
                                # Brick 5A prints this as [YOU] or [JARVIS], so redact it first.
                                transcript.text = redact(transcript.text)
                    utterance = re.sub(r"[.!?]+$", "", "".join(heard).strip()).strip().lower()
                    token = turn_context.set((turn, utterance))
                    try:
                        b5._on_live(msg, gate, live_status, brain, tasks, cancelled, session)
                    finally:
                        turn_context.reset(token)
                    if content and (content.turn_complete or content.interrupted):
                        flush(heard, "YOU")
                        flush(spoken, "JARVIS")
                        turn = None
        finally:
            flush(heard, "YOU")
            flush(spoken, "JARVIS")

    return receive


def worker_output(job):
    job.log_path.parent.mkdir(parents=True, exist_ok=True)
    with job.log_path.open("w", encoding="utf-8") as handle:
        pem = False
        for line in job.proc.stdout:
            pem = pem or bool(re.search(r"BEGIN (?:[A-Z]+ )*PRIVATE KEY", line, re.I))
            cleaned = "[REDACTED]\n" if pem else redact(line)
            pem = pem and not re.search(r"END (?:[A-Z]+ )*PRIVATE KEY", line, re.I)
            handle.write(cleaned)
            handle.flush()
            with legacy.MGR.lock:
                job.tail = (job.tail + cleaned)[-legacy.TAIL:]



PATH_KEYS = ("path", "folder", "src", "dst", "workdir")
_PS_PROTECTED = re.compile(
    r"\.ssh\b|\.aws\b|syswow64"
    r"|\$\{?env:(?:windir|systemroot|programfiles|programw6432)"
    r"|%(?:windir|systemroot|programfiles)",
    re.IGNORECASE,
)


def command_problem(command):
    """Tier 3 checks for one PowerShell command. Ordinary cmdlets pass through."""
    plain = command.replace("`", "").replace("/", "\\")
    for text in (command, plain):
        if why := b5._why("run_powershell", {"command": text}):
            return why
    if b5._protected_cmd(plain.lower()) or _PS_PROTECTED.search(plain):
        return "PowerShell touches a protected path or credential directory"
    for token in re.split(r"[\s'\x22;|&(){}=,<>]+", plain):
        if not token.startswith("$") and (why := b5._secret_block(token)):
            return why
        if re.match(r"(?:[a-z]:\\|~|\.\.?\\)", token, re.I) and (why := path_problem(token)):
            return why
    return None


def protected(name, args):
    for key in PATH_KEYS:
        if key in args and (why := path_problem(args[key])):
            return why
    if name in {"move_or_rename", "trash_file"}:
        source = Path(args.get("src", args.get("path")))
        if source.is_dir():
            for parent, dirs, files in os.walk(source, followlinks=False):
                for entry in (*dirs, *files):
                    child = Path(parent, entry)
                    if child.is_symlink() or os.path.isjunction(child) or path_problem(child):
                        return "folder contains a protected path or link"
        if name == "move_or_rename" and Path(args["dst"]).is_dir():
            if why := path_problem(Path(args["dst"], source.name)):
                return why
    if name == "run_powershell":
        return command_problem(args["command"])
    if name == "start_coding_worker":
        task = args["task"]
        if b5._protected_cmd(task.lower()) or redact(task) != task:
            return "protected worker target or secret in worker task"
        return legacy._task_block(task)
    if name == "register_worker" and (redact(args["args_json"]) != args["args_json"] or
                                      b5._protected_cmd(args["args_json"].lower()) or b5._PS_BAD.search(args["args_json"])):
        return "protected data or command in worker arguments"
    return None


def spoken_notice():
    # SAPI speaks locally and synchronously. No tool arguments enter this command.
    script = "(New-Object -ComObject SAPI.SpVoice).Speak('Turbo mode. Running action.')"
    gate = b5.HOST.gate
    if gate is not None:
        gate.trigger_warmup(9)
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, timeout=8, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    finally:
        if gate is not None:
            gate.trigger_warmup(0.35)




def escape_listener(registry):
    watch, down = b5.EscWatch(registry.trip), set()

    def press(key):
        if key == b5.keyboard.Key.esc and key not in down:
            down.add(key)
            watch.press(time.monotonic())

    return b5.keyboard.Listener(on_press=press, on_release=down.discard)


def check_legacy():
    live_path = legacy._live_path

    def process_path_first():
        # Brick 8's temp bin_dir is on the process PATH. It must beat CLIs installed on this PC.
        # The registry entries stay behind it because Brick 8 also checks that they are merged.
        return os.pathsep.join((os.environ.get("PATH", ""), live_path()))

    try:
        legacy._live_path = process_path_first
        legacy._self_check()
    finally:
        legacy._live_path = live_path
    legacy.b7._self_check()
    legacy.b6._self_check()
    legacy.b5b._self_check()
    root = Path(tempfile.mkdtemp(prefix="jarvis9-trash-"))
    native = b5.send2trash

    def isolated_trash(path):
        shutil.move(path, root / Path(path).name)

    try:
        print("[CHECK] Brick 5A trash uses a temporary destination.")
        b5.send2trash = isolated_trash
        b5._self_check()
    finally:
        b5.send2trash = native
        shutil.rmtree(root)
    print("[CHECK] Brick 9, Brick 8, Brick 7, Brick 6, Brick 5B, and Brick 5A passed.")




def worker_command_problem(command):
    exe = Path(command[0])
    if exe.stem.lower() in {"cmd", "powershell", "powershell_ise", "pwsh", "wscript", "cscript", "mshta"}:
        return "shells and script hosts cannot run as coding workers"
    if exe.suffix.lower() in {".cmd", ".bat"}:
        if any(re.search(r'[%!^&|<>()"\r\n]', arg) for arg in command[1:]):
            return "command-shell metacharacters in a batch worker argument"
    return None


def load_config(root):
    config = dotenv_values(root / ".env")
    for key in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY"):
        if value := os.environ.pop(key, None):
            config[key] = value
    for key in config:
        if re.search(r"(?:key|token|secret|password|credential)", key, re.I):
            os.environ.pop(key, None)
    for key in ("MIC_DEVICE_ID", "SPEAKER_DEVICE_ID"):
        if config.get(key):
            os.environ.setdefault(key, config[key])
    return config


def watch_tray(state, registry, status):
    last_title, last_guard = None, None
    while not state.quitting:
        try:
            guard = state.guard
            legacy.b6._paint(state)
            title = status(state, registry)
            if title != last_title or state.icon.title != title:
                state.icon.title = last_title = title
            if guard != last_guard:
                registry.logger.write("MODE", audio="Speakers" if guard else "Headphones")
                last_guard = guard
        except Exception:
            traceback.print_exc()
        time.sleep(0.2)
