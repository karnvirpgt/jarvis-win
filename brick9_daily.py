"""Brick 9 daily driver. The tool registry owns approval and execution."""

import argparse
import contextvars
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import traceback
import unicodedata

import brick8_workers as legacy
from brick8_workers import b4, b5, b5b, b6, b7
import jarvis_win_tools as win

ROOT = Path(__file__).resolve().parent
MODES = {"SAFE": "Manual", "FLOW": "Smart Auto", "TURBO": "20m Bypass"}
TURN = contextvars.ContextVar("speech_turn", default=(None, ""))
PAUSE = {"trash_file", "move_or_rename", "run_powershell"}
RULES = (
    " Use consult_brain for Windows tools and execution modes. Say Confirm or Cancel only when "
    "the tool result says PENDING_APPROVAL. Forward the user's actual confirmation on the next speech turn. "
    "SAFE confirms Tier 2, FLOW runs workspace actions automatically and confirms trash, move and PowerShell, "
    "and TURBO runs Tier 2 automatically. Voice entry to TURBO always requires Confirm. "
    "Tier 3 stays blocked in every mode. Follow the tool result and never claim success prematurely."
)


def _words(text):
    """Split speech into words. Nukta and apostrophe spellings compare equal."""
    plain = unicodedata.normalize("NFD", text.casefold())
    plain = re.sub("[\u093c\u0a3c\u200c\u200d'’]", "", plain)
    return [word for word in re.split(r"[\s.,!?;:।॥\"“”()\-]+", plain) if word]


# English, Roman Punjabi or Hinglish, Gurmukhi, and Devanagari.
YES_WORDS = set(_words(
    "confirm confirmed approve approved yes yeah haan han haanji hanji "
    "ਕਨਫਰਮ ਕੰਫਰਮ ਹਾਂ ਹਾਂਜੀ कन्फर्म कनफर्म कंफर्म हाँ हां हाँजी हांजी"
))
NO_WORDS = set(_words(
    "cancel cancelled canceled no nope not dont never stop nahi nahin nai na mat "
    "ਕੈਂਸਲ ਕੈਂਸਿਲ ਨਹੀਂ ਨਹੀ ਨਾ ਰੱਦ ਮਤ कैंसल कैंसिल नहीं नही ना रद्द मत"
))
FILLER_WORDS = set(_words(
    "please it that this now ok okay go ahead sir ji jarvis kar karo karde de do dijiye kijiye hai "
    "ਜੀ ਕਰ ਕਰੋ ਕਰਦੇ ਦੇ ਦੋ ਦਿਓ ਹੈ जी कर करो दे दो दीजिए कीजिए है"
))


def spoken_choice(utterance):
    """Return "confirm", "cancel", or None. Any refusal word wins over a yes word."""
    words = set(_words(utterance))
    if words & NO_WORDS:
        return "cancel"
    if words & YES_WORDS and words <= YES_WORDS | FILLER_WORDS:
        return "confirm"
    return None


def legacy_worker(name, args):
    result = legacy._dispatch(name, args)
    if not result.startswith("PENDING_APPROVAL"):
        return result
    with b5.HOST.lock:
        if not b5.HOST.pending or b5.HOST.pending["name"] != name:
            return "Worker action stopped."
        pending = b5.HOST.pending
        if name == "start_coding_worker":
            if why := win.worker_command_problem(pending["args"]["cmd"]):
                b5.HOST.pending = None
                return b5._deny(why)
        b5.HOST.same_turn = False
    return legacy._confirm("approve")


class ToolRegistry(dict):
    def __init__(self, logger, notice=win.spoken_notice):
        super().__init__()
        self.logger, self.notice, self.lock = logger, notice, threading.RLock()
        self.mode, self.timer, self.pending = "SAFE", None, None
        daily = (win.write_text_file, win.edit_file, win.search_files, win.clipboard_read,
                 win.clipboard_write, win.list_windows, win.focus_window, win.set_volume)
        fields = ("path content", "path old_text new_text", "folder pattern text_query", "",
                  "text", "", "title_substring", "action level")
        descriptions = ("Write UTF-8 text atomically.", "Replace one exact unique match.",
                        "Search up to 40 files with an optional text query.", "Read clipboard text.",
                        "Copy text to the clipboard.", "List visible titled windows.",
                        "Focus one window by its title.", "Mute, unmute, up, down, or set 0–100.")
        auto = {"search_files", "clipboard_read", "list_windows"}
        for fn, params, desc in zip(daily, fields, descriptions):
            self.add(b5._t(fn.__name__, desc, *params.split()), fn,
                     "tier1" if fn.__name__ in auto else "workspace_write")
        self.add(b5._t("set_execution_mode", "Set SAFE, FLOW, or TURBO. TURBO requires verbal confirmation.",
                       "mode", "minutes"), self.set_mode, "mode")
        for name, key in (("search_files", "text_query"), ("set_volume", "level"), ("set_execution_mode", "minutes")):
            schema = self[name]["schema"]["input_schema"]
            schema["required"].remove(key)
            if key != "text_query":
                schema["properties"][key] = {"type": "integer"}
        for schema in [*b5.TOOLS, *b7.MEM_TOOLS, *legacy.WORKER_TOOLS]:
            name = schema["name"]
            if name in PAUSE or name in {"start_coding_worker", "register_worker"}:
                description = schema["description"].replace("Stage", "Request")
                description = description.replace(" until confirm_pending_action", " under the active execution mode")
                schema = {**schema, "description": description}
            if name == "confirm_pending_action":
                self.add(schema, self.confirm, "tier1")
            elif name in PAUSE:
                self.add(schema, lambda _name=name, **args: b5._execute(_name, args), "confirm")
            elif name in {"start_coding_worker", "register_worker"}:
                self.add(schema, lambda _name=name, **args: legacy_worker(_name, args), "workspace_write")
            else:
                self.add(schema, lambda _name=name, **args: legacy._dispatch(_name, args), "tier1")

    def add(self, schema, handler, group):
        self[schema["name"]] = {"schema": schema, "handler": handler, "policy_group": group}

    def set_mode(self, mode, minutes=20, source="voice"):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.mode, self.timer, self.pending = mode, None, None
            if mode == "TURBO":
                timer = threading.Timer(minutes * 60, lambda: self.expire(timer))
                self.timer = timer
                timer.daemon = True
                timer.start()
            self.logger.write("MODE", mode=mode, source=source)
        return f"Mode is {mode}." if mode != "TURBO" else f"Mode is TURBO for {minutes} minutes."

    def expire(self, timer):
        with self.lock:
            if timer is self.timer:
                self.set_mode("SAFE", source="timer")

    def trip(self):
        with self.lock:
            self.pending = None
            try:
                b5.trip()
            finally:
                if self.mode == "TURBO":
                    self.set_mode("SAFE", source="kill switch")
                self.logger.write("KILL SWITCH", mode=self.mode)

    def confirm(self, decision):
        with self.lock:
            if not self.pending:
                return "No pending action."
            name, args, turn, summary = self.pending
            current, heard = TURN.get()
            choice = spoken_choice(decision)
            if current is None or current == turn or not choice or spoken_choice(heard) != choice:
                return b5._pending_text(summary)
            self.pending = None
        return self.dispatch(name, args, confirmed=True) if choice == "confirm" else f"Cancelled: {summary}"

    def dispatch(self, name, args, *, confirmed=False):
        try:
            output = self._dispatch(name, dict(args or {}), confirmed)
        except Exception:
            traceback.print_exc()
            output = f"{name} failed. See the session error log."
        self.logger.write(f"TOOL {win.redact(name)}", limit=1000, arguments=args, output=output)
        return output

    def _dispatch(self, name, args, confirmed):
        if name not in self:
            return "Unknown tool."
        entry = self[name]
        schema = entry["schema"]["input_schema"]
        properties = schema["properties"]
        kinds = {"integer": int, "string": str, "boolean": bool}
        if not set(schema["required"]) <= args.keys() or any(
            key not in properties or type(val) is not kinds[properties[key]["type"]] for key, val in args.items()
        ):
            return "Invalid tool arguments."
        if why := win.protected(name, args):
            return b5._deny(why)
        for key in win.PATH_KEYS:
            if key in args:
                args[key] = str(Path(b5._norm(args[key])).resolve())
        group = entry["policy_group"]
        if group == "mode":
            args["mode"] = args["mode"].strip().upper()
            if args["mode"] not in MODES or not 1 <= args.get("minutes", 20) <= 30:
                return "Use SAFE, FLOW, or TURBO, with 1–30 minutes."
        with self.lock:
            tier2 = group in {"workspace_write", "confirm"}
            announce = tier2 and self.mode == "TURBO" and not confirmed
            approval = (group == "mode" and args["mode"] == "TURBO") or (
                tier2 and (self.mode == "SAFE" or (self.mode == "FLOW" and group == "confirm"))
            )
            if approval and not confirmed:
                # A different request replaces the old one. An identical repeat keeps its turn,
                # so a re-request during the Confirm turn does not restart the wait.
                if not self.pending or self.pending[:2] != (name, args):
                    summary = b5._summary(name, args) if name in PAUSE else f"{name} {args.get('path', args.get('mode', ''))}".strip()
                    self.pending = name, args, TURN.get()[0], win.redact(summary)
                return b5._pending_text(self.pending[3])
            generation, timer = b5.HOST.generation, self.timer
        if announce:
            self.notice()
            if self.timer is not timer:
                return "TURBO ended before the action. Ask again."
        if b5.HOST.generation != generation:
            return "Stopped by the kill switch."
        return entry["handler"](**args)


def menu(state, registry):
    items = list(legacy._menu(state).items)
    item = b5b.pystray.MenuItem
    items[0] = item(lambda _: status(state, registry), None, enabled=False)
    for index, entry in enumerate(items):
        if entry.text == "Kill / Stop Speech (Double-Esc)":
            items[index] = item(entry.text, registry.trip)
    def mode_item(mode, label):
        return item(f"Mode: {mode} ({label})", lambda: registry.set_mode(mode, source="tray"),
                    checked=lambda _: registry.mode == mode, radio=True)

    items[-1:-1] = [mode_item(mode, label) for mode, label in MODES.items()]
    items.insert(-1, item("Open Today's Session Log", registry.logger.open_today))
    return b5b.pystray.Menu(*items)


def status(state, registry):
    return f"{b6._status_text(state)} / {registry.mode}"


def boot(config, registry):
    key, model = config.get("GEMINI_API_KEY"), config.get("GEMINI_VOICE_MODEL")
    if not all((key, model, config.get("ANTHROPIC_API_KEY"), config.get("CLAUDE_BRAIN_MODEL"))):
        raise RuntimeError("Set the Gemini and Claude credentials and model IDs in .env.")
    guard = (config.get("SPEAKER_ECHO_GUARD") or "true").lower() in {"1", "true", "yes", "on"}
    state = b6._state(guard)
    state.mic_id, state.mic_name, state.speaker_id, state.speaker_name = legacy.audio_devices.resolve_devices(legacy.AUDIO_CONFIG)
    b7.STORE = b7.MemoryStore(b7.MEMORY_DIR)

    class Brain(b5.Brain):
        logger = registry.logger

        def __init__(self):
            self.model = config["CLAUDE_BRAIN_MODEL"]
            self.client = b5.Anthropic(api_key=config["ANTHROPIC_API_KEY"])
            self.history, self.usage, self._lock = [], None, threading.Lock()

        def ask(self, request):
            self.logger.write("BRAIN CALL", request=request)
            return legacy._ask(self, win.redact(request))

    # Single integration point for the globals consumed by the legacy runtime.
    b5.dispatch = registry.dispatch
    b5.TOOLS = [entry["schema"] for entry in registry.values()]
    legacy.STATIC_BLOCK = {**legacy.STATIC_BLOCK, "text": RULES + " These execution rules override earlier tier descriptions. " + legacy.STATIC_BLOCK["text"]}
    voice_tool = b5.types.Tool(function_declarations=[b5.types.FunctionDeclaration(
        name="consult_brain", description="Use Claude for Windows tools. Follow any confirmation request.",
        parameters_json_schema={"type": "object", "properties": {"request": {"type": "string"}}, "required": ["request"]},
    )])
    b4.PERSONA, b4.VOICE_TOOL, b5.recv = legacy.PERSONA + RULES, voice_tool, win.receiver(TURN)

    def mark(live_status, name):
        b5.HOST.status = live_status
        b5.mark(live_status, name)

    b4.mark = mark
    legacy._pump = win.worker_output
    legacy.MGR.state = state
    legacy.MGR.hooks.append(lambda job: registry.logger.write(
        "WORKER DONE", job=job.job_id, engine=job.engine, status=job.status, exit_code=job.exit_code))

    escape = win.escape_listener(registry)
    state.icon = b5b.pystray.Icon("jarvis", b5b.draw_icon(b6._color(state)), status(state, registry), menu(state, registry))
    state.voice = threading.Thread(target=legacy._voice, args=(state, key, model, Brain()), daemon=True)
    state.hotkeys = b5b.keyboard.GlobalHotKeys({b5b.HOTKEY: lambda: b6.toggle_voice(state, True)})
    try:
        registry.set_mode("SAFE", source="startup")
        escape.start()
        state.hotkeys.start()
        state.voice.start()
        threading.Thread(target=win.watch_tray, args=(state, registry, status), daemon=True).start()
        state.icon.run()
    finally:
        escape.stop()
        b6.stop_session(state)
        legacy._join_workers()
        legacy._close_memory()
        if registry.timer:
            registry.timer.cancel()


def _self_check():
    root = Path(tempfile.mkdtemp(prefix="jarvis9-"))
    registry = None
    try:
        logger = win.SessionLogger(root / "logs")
        registry = ToolRegistry(logger, notice=lambda: logger.write("TURBO NOTICE", text="Test announcement requested"))
        workspace = root / "workspace"
        workspace.mkdir()
        logger.write("YOU", text="sk-ant-secret123 and AIzaSyFakeKey")
        for suffix in ("log", "jsonl"):
            assert "[REDACTED] and [REDACTED]" in logger.path(suffix).read_text(encoding="utf-8")
        path = workspace / "test.txt"
        write = {"path": str(path), "content": "alpha"}
        dispatch = registry.dispatch
        assert dispatch("write_text_file", write).startswith("PENDING_APPROVAL") and not path.exists()
        assert dispatch("confirm_pending_action", {"decision": "approve"}).startswith("PENDING_APPROVAL")
        registry.set_mode("FLOW", source="check")
        assert dispatch("write_text_file", write).startswith("Wrote")
        assert dispatch("edit_file", dict(path=str(path), old_text="alpha", new_text="beta")).startswith("Edited")
        assert path.read_text(encoding="utf-8") == "beta"
        (workspace / ".env").write_text("beta", encoding="utf-8")
        assert dispatch("search_files", dict(folder=str(workspace), pattern="*", text_query="beta")).lower() == str(path).lower()
        assert dispatch("trash_file", {"path": str(path)}).startswith("PENDING_APPROVAL")
        registry.set_mode("FLOW", source="check")
        assert dispatch("run_powershell", {"command": "Get-Date"}).startswith("PENDING_APPROVAL")
        registry.set_mode("SAFE", source="check")
        token = TURN.set((object(), "turbo"))
        try:
            assert dispatch("set_execution_mode", {"mode": "TURBO"}).startswith("PENDING_APPROVAL")
            assert dispatch("confirm_pending_action", {"decision": "confirm"}).startswith("PENDING_APPROVAL")
        finally:
            TURN.reset(token)
        token = TURN.set((object(), "confirm"))
        try:
            assert dispatch("confirm_pending_action", {"decision": "confirm"}).startswith("Mode is TURBO")
        finally:
            TURN.reset(token)
        assert dispatch("write_text_file", write).startswith("Wrote") and registry.pending is None
        assert "TURBO NOTICE" in logger.path("log").read_text(encoding="utf-8")
        for name, args in (("write_text_file", {**write, "path": r"C:\Windows\note.txt"}),
                           ("read_text_file", {"path": str(workspace / ".env")}),
                           ("run_powershell", {"command": "Format-Volume -DriveLetter C"})):
            assert dispatch(name, args).startswith("BLOCKED_TIER_3")
        registry.set_mode("TURBO", minutes=0.005, source="check")
        expiry = registry.timer
        expiry.join(timeout=3)
        assert registry.mode == "SAFE" and not expiry.is_alive()
        registry.set_mode("TURBO", source="check")
        esc = b5.EscWatch(registry.trip)
        esc.press(10)
        esc.press(10.4)
        assert registry.mode == "SAFE" and registry.pending is None

        def said(text, turn, name, args):
            token = TURN.set((turn, text))
            try:
                return dispatch(name, args)
            finally:
                TURN.reset(token)

        for text in ("confirm", "approve", "yes", "haan", "haanji", "haan ji, kar do", "ਕਨਫਰਮ",
                     "ਹਾਂ", "ਹਾਂਜੀ।", "कन्फर्म", "कन्फ़र्म", "हाँ"):
            assert spoken_choice(text) == "confirm", text
        for text in ("cancel", "no", "stop", "nahi", "ਕੈਂਸਲ", "ਨਹੀਂ", "ਰੱਦ", "कैंसल", "नहीं",
                     "don't confirm", "ਕਨਫਰਮ ਨਾ ਕਰੋ"):
            assert spoken_choice(text) == "cancel", text
        for text in ("", "turbo", "yes but wait", "what time is it"):
            assert spoken_choice(text) is None, text

        # A newer request replaces the stale one; Gurmukhi approves it on the next turn only.
        stale = workspace / "stale.txt"
        nested = workspace / "new" / "deeper" / "note.txt"
        first, second = object(), object()
        approve = {"decision": "approve"}
        assert said("", first, "write_text_file", {"path": str(stale), "content": "old"}).startswith("PENDING_APPROVAL")
        assert "note.txt" in said("ਕਨਫਰਮ", first, "write_text_file", {"path": str(nested), "content": "gamma"})
        assert said("ਕਨਫਰਮ", first, "confirm_pending_action", approve).startswith("PENDING_APPROVAL")
        assert not nested.parent.exists()
        assert said("ਕਨਫਰਮ", second, "confirm_pending_action", approve).startswith("Wrote")
        assert nested.read_text(encoding="utf-8") == "gamma" and not stale.exists()

        # These only ever stay pending or blocked here. Nothing is confirmed, so nothing runs.
        for mode in ("SAFE", "FLOW"):
            registry.set_mode(mode, source="check")
            for command in ("Stop-Process -Name notepad", "Get-CimInstance Win32_OperatingSystem",
                            "Start-Process notepad", "git status"):
                assert dispatch("run_powershell", {"command": command}).startswith("PENDING_APPROVAL"), command
            assert dispatch("run_powershell", {"command": "Format-Volume -DriveLetter C"}).startswith("BLOCKED_TIER_3")
        registry.set_mode("SAFE", source="check")
        # protected() runs before the mode is looked at, so a block here holds in TURBO too.
        for command in ("Format-Volume -DriveLetter C", "shutdown /s", r"Get-ChildItem C:\Windows",
                        "New-Item C:/Windows/x.txt", r"dir C:\Win`dows", r"dir $env:windir", r"dir C:\x\System32",
                        "Get-Content .env", "type credentials.json", "Get-Content server.pem",
                        "Get-Content ~/.ssh/id_rsa", "Remove-Item C:\\ -Recurse"):
            assert win.protected("run_powershell", {"command": command}), command

        assert isinstance(win.list_windows(), str)
        state = b6._state(True)
        entries = {item.text: item for item in menu(state, registry).items}
        assert set(item.text for item in legacy._menu(state).items[1:]) <= entries.keys()
        assert entries["Open Today's Session Log"]
        for mode, label in MODES.items():
            item = entries[f"Mode: {mode} ({label})"]
            assert item.radio and item.checked == (mode == "SAFE")
        assert all(json.loads(line)["event"] for line in logger.path("jsonl").read_text(encoding="utf-8").splitlines())
    finally:
        if registry and registry.timer:
            registry.timer.cancel()
        b5._reset_host()
        shutil.rmtree(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--check", action="store_true", help="Run checks, then launch.")
    flags.add_argument("--check-only", action="store_true", help="Run checks and exit.")
    options = parser.parse_args()
    if options.check or options.check_only:
        _self_check()
        win.check_legacy()
    if options.check_only:
        return
    logger = win.SessionLogger(ROOT / "logs")
    with redirect_stderr(win.RedactingStream(sys.stderr, logger)), redirect_stdout(win.RedactingStream(sys.stdout)):
        try:
            boot(win.load_config(ROOT), ToolRegistry(logger))
        except KeyboardInterrupt:
            print("[STOPPED]")
        except Exception:
            traceback.print_exc()
            sys.exit(1)


if __name__ == "__main__":
    main()
