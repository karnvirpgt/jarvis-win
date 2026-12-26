"""Native Windows daily tools and the session log used by Brick 9."""

import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from fnmatch import fnmatch
import json
import os
from pathlib import Path
import queue
import re
import shutil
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
_dwm = c.WinDLL("dwmapi")
_enum_callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def _cloaked(hwnd):
    """True for ghosts such as a suspended Settings app, which Windows calls visible but never draws."""
    state = w.DWORD()
    read = _api(_dwm, "DwmGetWindowAttribute", c.c_long, w.HWND, w.DWORD, c.c_void_p, w.DWORD)
    return read(hwnd, 14, c.byref(state), c.sizeof(state)) == 0 and state.value != 0


def _windows():
    visible = _api(_user, "IsWindowVisible", w.BOOL, w.HWND)
    length = _api(_user, "GetWindowTextLengthW", c.c_int, w.HWND)
    title = _api(_user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
    windows = []

    @_enum_callback
    def visit(hwnd, _):
        if visible(hwnd) and (size := length(hwnd)) and not _cloaked(hwnd):
            buffer = c.create_unicode_buffer(size + 1)
            if title(hwnd, buffer, len(buffer)):
                windows.append((hwnd, buffer.value))
        return True

    if not _api(_user, "EnumWindows", w.BOOL, _enum_callback, w.LPARAM)(visit, 0):
        raise c.WinError(c.get_last_error())
    return windows


def list_windows():
    return "\n".join(title for _, title in _windows()) or "No visible titled windows."


def _match_windows(title_substring):
    query = title_substring.strip().casefold()
    return [(hwnd, title) for hwnd, title in _windows() if query and query in title.casefold()]


def _one_window(title_substring):
    """Return (hwnd, title) for the only match, or (None, reason). A full exact title beats partial ones."""
    matches = _match_windows(title_substring)
    exact = [match for match in matches if match[1].casefold() == title_substring.strip().casefold()]
    if len(exact) == 1:
        matches = exact
    if not matches:
        return None, "Found 0 matching windows. Use list_windows to see the open titles."
    if len(matches) > 1:
        titles = "\n".join(title for _, title in matches)
        return None, f"Found {len(matches)} matching windows. Use one of these exact titles:\n{titles}"
    if matches[0][0] == _api(_user, "GetShellWindow", w.HWND)():
        return None, "That is the Windows desktop, not an app window. Nothing was changed."
    return matches[0]


def close_window(title_substring):
    hwnd, title = _one_window(title_substring)
    if hwnd is None:
        return title
    # WM_CLOSE is a request, the same as clicking X. The app may still ask to save.
    if _api(_user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(hwnd, 0x0010, 0, 0):
        return f"Asked {title} to close. It may ask about unsaved work first."
    return f"Windows refused to close {title}: {c.FormatError(c.get_last_error())}"


# Opening one of these runs it instead of showing it.
_RUNNABLE = set(
    ".appinstaller .application .appref-ms .appx .bat .chm .cmd .com .cpl .exe .hta .inf .jar .js .jse .lnk "
    ".msc .msi .msix .msp .pif .ps1 .py .pyc .pyw .pyz .pyzw .reg .scf .scr .sct .url .vbe .vbs .wsc .wsf .wsh".split()
)


def runs_code(path):
    return Path(path).suffix.lower() in _RUNNABLE | set(os.environ.get("PATHEXT", "").lower().split(os.pathsep))


def open_path(path):
    target = Path(path)
    if not target.exists():
        return f"Path not found: {target}"
    os.startfile(target)
    return f"Opened {target}."


def _foreground():
    return _api(_user, "GetForegroundWindow", w.HWND)()


def get_active_window():
    hwnd = _foreground()
    if not hwnd:
        return "No window is in front right now."
    buffer = c.create_unicode_buffer(512)
    _api(_user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)(hwnd, buffer, len(buffer))
    return f"Active window: {buffer.value or '(no title)'}"


def _soon(ready, seconds=0.6):
    """Wait briefly, because window changes finish a moment after the call returns."""
    limit = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > limit:
            return False
        time.sleep(0.02)
    return True


def _hung(hwnd):
    return bool(_api(_user, "IsHungAppWindow", w.BOOL, w.HWND)(hwnd))


def _show_window(hwnd, command):
    _api(_user, "ShowWindow", w.BOOL, w.HWND, c.c_int)(hwnd, command)


def _bring_to_front(hwnd):
    """Windows 11 ignores SetForegroundWindow from a background app, so borrow the front window's input."""
    set_front = _api(_user, "SetForegroundWindow", w.BOOL, w.HWND)
    attach = _api(_user, "AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
    # This creates the thread's message queue, which AttachThreadInput requires.
    _api(_user, "PeekMessageW", w.BOOL, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)(c.byref(w.MSG()), None, 0, 0, 0)
    current = _api(_kernel, "GetCurrentThreadId", w.DWORD)()
    front = _foreground()
    other = 0
    if front and not _hung(front):
        other = _api(_user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.c_void_p)(front, None)
    attached = other not in (0, current) and attach(current, other, True)
    try:
        _api(_user, "BringWindowToTop", w.BOOL, w.HWND)(hwnd)
        set_front(hwnd)
    finally:
        if attached:
            attach(current, other, False)
    if _soon(lambda: _foreground() == hwnd, 0.2):
        return
    # An Alt key press makes Windows accept the request. Always release the key.
    key = _api(_user, "keybd_event", None, w.BYTE, w.BYTE, w.DWORD, c.c_size_t)
    key(0x12, 0, 0, 0)
    try:
        set_front(hwnd)
    finally:
        key(0x12, 0, 2, 0)


def focus_window(title_substring):
    hwnd, title = _one_window(title_substring)
    if hwnd is None:
        return title
    if _hung(hwnd):
        return f"{title} is not responding, so it was not focused."
    if _api(_user, "IsIconic", w.BOOL, w.HWND)(hwnd):
        _show_window(hwnd, 9)
    if _foreground() != hwnd:
        _bring_to_front(hwnd)
    if _soon(lambda: _foreground() == hwnd):
        return f"Focused {title}."
    return f"Windows refused to focus {title}. {get_active_window()}"


def _state(name, hwnd):
    return bool(_api(_user, name, w.BOOL, w.HWND)(hwnd))


def _resize_window(title_substring, command, done, verb):
    hwnd, title = _one_window(title_substring)
    if hwnd is None:
        return title
    if _hung(hwnd):
        return f"{title} is not responding, so Windows cannot {verb} it."
    _show_window(hwnd, command)
    if _soon(lambda: done(hwnd)):
        return f"{verb.capitalize()}d {title}."
    return f"Windows refused to {verb} {title}."


def minimize_window(title_substring):
    # Apps such as Everything and OBS can hide in the system tray instead of becoming a taskbar button.
    return _resize_window(title_substring, 6, lambda hwnd: _state("IsIconic", hwnd) or not _state("IsWindowVisible", hwnd),
                          "minimize")


def maximize_window(title_substring):
    return _resize_window(title_substring, 3, lambda hwnd: _state("IsZoomed", hwnd), "maximize")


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
        raise OSError(f"Windows COM HRESULT 0x{code & 0xffffffff:08X}")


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


class SapiVoice:
    """The built-in Windows voice (SAPI.SpVoice). Create, use, and close it on one thread."""

    def __init__(self):
        ptr = c.c_void_p
        self.ptr = ptr()
        _hr(_api(_ole, "CoInitializeEx", c.c_long, ptr, w.DWORD)(None, 2))
        try:
            cls = _guid("96749377-3391-11D2-9EE3-00C04F797396")
            iid = _guid("6C44DF74-72B9-4992-A1EC-EF996E0422D4")
            _hr(_api(_ole, "CoCreateInstance", c.c_long, ptr, ptr, w.DWORD, ptr, c.POINTER(ptr))(
                cls, None, 23, iid, c.byref(self.ptr)))
        except BaseException:
            _api(_ole, "CoUninitialize", None)()
            raise

    def _speak(self, text, flags):
        _hr(_com(self.ptr, 20, c.c_long, w.LPCWSTR, w.DWORD, c.c_void_p)(self.ptr, text, flags, None))

    def speak(self, text):
        # Follow the current Windows default speaker, then speak plain text in the background.
        _hr(_com(self.ptr, 13, c.c_long, c.c_void_p, w.BOOL)(self.ptr, None, True))
        self._speak(text, 1 | 16)

    def wait(self, milliseconds):
        """Return True once speech has finished."""
        code = _com(self.ptr, 32, c.c_long, w.ULONG)(self.ptr, milliseconds)
        _hr(code)
        return code == 0

    def stop(self):
        self._speak(None, 1 | 2)

    def close(self):
        _com(self.ptr, 2, w.ULONG)(self.ptr)
        _api(_ole, "CoUninitialize", None)()


class Speaker:
    """Speaks short notices from a queue on one background thread. Callers never wait."""

    LIMIT_S = 8

    def __init__(self, voice=SapiVoice):
        self.voice, self.queue, self.lock = voice, queue.Queue(), threading.Lock()
        self.waiting, self.thread, self.error = set(), None, None

    def start(self):
        with self.lock:
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="jarvis-speech", daemon=True)
                self.thread.start()

    def say(self, text):
        self.start()
        with self.lock:
            if self.error:
                raise RuntimeError("Windows speech is unavailable.") from self.error
            # A burst of actions needs one waiting copy of a notice, not a backlog.
            if text not in self.waiting:
                self.waiting.add(text)
                self.queue.put((text, b5.HOST.generation))

    def close(self):
        if self.thread is not None:
            self.queue.put(None)
            self.thread.join(timeout=2)

    def _run(self):
        try:
            voice = self.voice()
        except Exception as exc:
            traceback.print_exc()
            with self.lock:
                self.error = exc
            return
        try:
            while (item := self.queue.get()) is not None:
                text, generation = item
                with self.lock:
                    self.waiting.discard(text)
                try:
                    self._play(voice, text, generation)
                except Exception:
                    traceback.print_exc()
        finally:
            voice.close()

    def _play(self, voice, text, generation):
        if b5.HOST.generation != generation:
            return  # Double-Esc was pressed after this was queued.
        deadline = time.monotonic() + self.LIMIT_S
        try:
            _mute_mic(0.6)
            voice.speak(text)
            while not voice.wait(100):
                if b5.HOST.generation != generation:
                    voice.stop()
                    return
                if time.monotonic() > deadline:
                    voice.stop()
                    raise TimeoutError(f"Speech ran past {self.LIMIT_S} seconds: {text}")
                _mute_mic(0.6)
        finally:
            _mute_mic(0.35)


def _mute_mic(seconds):
    # Read the gate each time, because a reconnect replaces it.
    gate = b5.HOST.gate
    if gate is not None:
        gate.trigger_warmup(seconds)


SPEAKER = Speaker()
_WORKER_OUTCOME = {"done": "finished", "failed": "failed", "timeout": "timed out"}


def spoken_notice(speaker=SPEAKER):
    speaker.say("Turbo mode. Running action.")


def worker_notice(job, speaker=SPEAKER):
    # A worker the user stopped is not announced.
    if outcome := _WORKER_OUTCOME.get(job.status):
        speaker.say(f"{job.engine.capitalize()} worker {outcome}.")


def worker_popup(job):
    """Replaces Brick 8's Gemini alert, which would talk over worker_notice. Keeps the tray popup."""
    line = f"Worker {job.job_id} ({job.engine}) {job.status}."
    if job.status != "done" and (error := legacy._snippet(job.tail)):
        line += f" Error: {error}"
    legacy._tray(legacy.MGR.state, line)


# Checked against `claude --help` 2.1.358: --permission-mode accepts "acceptEdits".
CLAUDE_WORKER_ARGS = ["--permission-mode", "acceptEdits", "-p", "{task}"]
WORKER_TIMEOUT_S = 900


def apply_worker_defaults():
    """Adjust Brick 8's worker settings in memory. An entry in workers.json still wins."""
    legacy._BUILTIN["claude"] = {**legacy._BUILTIN["claude"], "args": list(CLAUDE_WORKER_ARGS)}
    legacy.WORKER_TIMEOUT_S = WORKER_TIMEOUT_S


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
    last_title, last_guard, last_mode = None, None, None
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
            mode = registry.mode
            if mode != last_mode:
                # Windows shows a prebuilt menu, so a voice or timer change needs a rebuild.
                last_mode = mode
                state.icon.update_menu()
        except Exception:
            traceback.print_exc()
        time.sleep(0.2)
