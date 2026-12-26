"""Brick 9 daily driver. The tool registry owns approval and execution."""

import argparse
import asyncio
import contextvars
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from types import SimpleNamespace
import unicodedata

import brick8_workers as legacy
from brick8_workers import b4, b5, b5b, b6, b7
import jarvis_launcher as launcher
import jarvis_search as search
import jarvis_win_tools as win

ROOT = Path(__file__).resolve().parent
MODES = {"SAFE": "Manual", "FLOW": "Smart Auto", "TURBO": "20m Bypass"}
TURN = contextvars.ContextVar("speech_turn", default=(None, ""))
PAUSE = {"trash_file", "move_or_rename", "run_powershell"}
# Gemini calls these itself. Everything else goes through consult_brain (Claude).
DIRECT_TOOLS = ("get_active_window", "list_windows", "focus_window", "minimize_window", "maximize_window", "close_window",
                "launch_app", "open_path", "set_volume", "set_execution_mode", "confirm_pending_action", "web_search")
# These change something, so a repeated call from Gemini is held back for longer than a repeated lookup.
ACTION_TOOLS = {"launch_app", "open_path", "close_window", "focus_window", "minimize_window", "maximize_window",
                "set_volume", "set_execution_mode", "confirm_pending_action"}
ACTION_REPEAT_S, LOOKUP_REPEAT_S = 3.0, 1.0
POLICY = (
    " Say Confirm or Cancel only when the tool result says PENDING_APPROVAL. "
    "SAFE confirms Tier 2, FLOW runs workspace actions automatically and confirms trash, move and PowerShell, "
    "and TURBO runs Tier 2 automatically. Voice entry to TURBO always requires Confirm. "
    "Tier 3 stays blocked in every mode. Follow the tool result and never claim success prematurely. "
    "Launch apps with launch_app, open files and folders with open_path, and close windows with close_window. "
    "Do not use run_powershell for any of these. "
)
RULES = POLICY + (
    "Voice rule: these rules replace any earlier instruction to use consult_brain for apps, windows or Confirm. "
    "For ONE simple action, call the direct tool yourself: " + ", ".join(DIRECT_TOOLS) + ". "
    "Call web_search for news, prices, facts or anything current. Speak its answer and name a source, but never read a URL aloud. "
    "If you do not know which window the user means, call get_active_window first. "
    "Call list_windows to see which windows are open, including minimized ones. "
    "If a tool lists several matching windows, pick the exact title the user meant or ask. "
    "Call consult_brain for everything else: several steps in one request, reading, writing, editing, moving or deleting files, "
    "PowerShell, coding workers, PC stats, memory, the clipboard, opening a website, and complex reasoning. "
    "Call the tool first. Do not ask for Confirm yourself. "
    "Every time the user says Confirm or Cancel, in any language, you MUST call a tool with their exact words before you answer, "
    "even if you just asked or think it is already done. Use confirm_pending_action if your own direct tool returned PENDING_APPROVAL. "
    "Use consult_brain if consult_brain asked for it, so Claude can finish the remaining steps. "
    "NEVER say that a mode changed or an action succeeded unless a tool result in this same turn says so. "
    "Describe the action with the same verb the tool returned. If it returned Minimized, say minimized, never maximized or closed. "
    "If the result does not match what the user asked for, say what really happened. "
    "Call each tool once per request. If the same result arrives twice, it is one action, so reply only once."
)
BRAIN_RULES = POLICY + (
    "launch_app replaces open_app, which is no longer available. "
    "When the request is the user's Confirm or Cancel, pass it to confirm_pending_action, then finish any remaining steps. "
    "Use web_search for current facts."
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
# But, wait, and why. These hold the action even after a yes word.
HOLD_WORDS = set(_words(
    "but wait why par lekin ruko kyun kyon ਪਰ ਲੇਕਿਨ ਰੁਕੋ ਕਿਉਂ पर लेकिन रुको क्यों"
))


def spoken_choice(utterance):
    """Return "confirm", "cancel", or None. Any refusal word wins over a yes word."""
    spoken = _words(utterance)
    words = set(spoken)
    if words & NO_WORDS:
        return "cancel"
    if words & HOLD_WORDS:
        return None
    # The yes word comes first, or second after a filler such as "ok" or "please".
    if spoken and spoken[0] in FILLER_WORDS:
        spoken = spoken[1:]
    if spoken and spoken[0] in YES_WORDS:
        return "confirm"
    return "confirm" if words & YES_WORDS and words <= YES_WORDS | FILLER_WORDS else None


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
                 win.clipboard_write, win.list_windows, win.focus_window, win.set_volume,
                 win.open_path, win.close_window, win.get_active_window, win.minimize_window,
                 win.maximize_window, launcher.launch_app, search.web_search)
        fields = ("path content", "path old_text new_text", "folder pattern text_query", "",
                  "text", "", "title_substring", "action level", "path", "title_substring", "",
                  "title_substring", "title_substring", "query", "query")
        descriptions = ("Write UTF-8 text atomically.", "Replace one exact unique match.",
                        "Search up to 40 files with an optional text query.", "Read clipboard text.",
                        "Copy text to the clipboard.", "List the titles of open windows, including minimized ones.",
                        "Restore one window by its title and bring it to the front.", "Mute, unmute, up, down, or set 0–100.",
                        "Open an existing file or folder in its default app. Use this instead of PowerShell.",
                        "Ask one window, found by its title, to close with all its tabs. Use this instead of PowerShell.",
                        "Tier 1. Title of the window in front of the user right now.",
                        "Minimize one window by its title.", "Maximize one window by its title.",
                        "Launch an installed app by name, for example OBS, Brave, Settings, or This PC.",
                        "Tier 1. Search the live web. Returns a short answer and its sources. Opens no browser.")
        auto = {"search_files", "clipboard_read", "list_windows", "get_active_window", "web_search"}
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
            if name == "open_app":
                continue  # It says "Launched" without checking. launch_app replaces it.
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
        if name == "open_path" and win.runs_code(args["path"]):
            group = "confirm"  # Opening a program or script runs it, so FLOW asks first, as for PowerShell.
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
                    subject = next((args[key] for key in ("path", "mode", "title_substring", "query") if key in args), "")
                    summary = b5._summary(name, args) if name in PAUSE else f"{name} {subject}".strip()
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


class Brain(b5.Brain):
    """Claude tool loop for Brick 9. It replaces the 400-token, 4-round loop in Brick 5A."""

    MAX_TOKENS, MAX_STEPS, HISTORY = 4096, 10, 20

    def __init__(self, config, registry):
        self.model = config["CLAUDE_BRAIN_MODEL"]
        self.client = b5.Anthropic(api_key=config["ANTHROPIC_API_KEY"])
        self.registry, self.logger = registry, registry.logger
        self.history, self.usage, self._lock = [], None, threading.Lock()

    def ask(self, request):
        request = win.redact(request)
        self.logger.write("BRAIN CALL", request=request)
        with self._lock:
            print(f"[BRAIN CALL] {request}")
            # History changes only on success, so a failed call leaves it as it was.
            older = legacy._strip_thinking(list(self.history))
            turn = [{"role": "user", "content": request}]
            reply = self._loop(older, turn)
            self.history[:] = self._trim(legacy._strip_thinking(older + turn))
        print(f"[BRAIN REPLY] {win.redact(reply)}")
        return reply

    def _loop(self, older, turn):
        """Run tools until Claude answers. Adds every message of this request to turn."""
        system, tools = legacy._blocks(), [entry["schema"] for entry in self.registry.values()]
        generation = b5.HOST.generation
        for _ in range(self.MAX_STEPS):
            if b5.HOST.generation != generation:
                return self._end(turn, "Kill switch stopped this request.")
            response = self._create(older, turn, system, tools)
            self.usage = response.usage
            uses = [block for block in response.content if block.type == "tool_use"]
            text = "".join(block.text for block in response.content if block.type == "text").strip()
            if response.stop_reason == "max_tokens":
                return self._end(turn, self._cut_off(uses, text))
            turn.append({"role": "assistant", "content": b5._as_dicts(response.content)})
            if not uses:
                return text or "Brain returned no text."
            turn.append({"role": "user", "content": [self._run_tool(block, generation) for block in uses]})
        return self._end(turn, f"Tool loop stopped after {self.MAX_STEPS} rounds. The task may be unfinished.")

    def _create(self, older, turn, system, tools):
        def send():
            return self.client.messages.create(model=self.model, max_tokens=self.MAX_TOKENS,
                                               system=system, tools=tools, messages=older + turn)

        try:
            return send()
        except Exception as exc:
            if not legacy._signature_error(exc):
                raise
        # Resend only this call. Restarting the request would repeat tools that already ran.
        if legacy._thinking_left(older + turn):
            legacy._strip_thinking(older + turn)
        else:
            older.clear()
        print("[BRAIN RECOVERY] Cleared stale thinking history")
        return send()

    def _run_tool(self, block, generation):
        if b5.HOST.generation != generation:
            output = "Kill switch stopped this request."
        else:
            output = self.registry.dispatch(block.name, block.input)
        shown = f"{len(output)} chars" if block.name == "read_text_file" else win.redact(output)
        print(f"[TOOL {win.redact(block.name)}] {shown[:180]}")
        return {"type": "tool_result", "tool_use_id": block.id, "content": output}

    def _cut_off(self, uses, text):
        """Explain a reply that hit the token limit. Its tool calls may be incomplete, so none run."""
        self.logger.write("BRAIN CUT OFF", max_tokens=self.MAX_TOKENS, tools=[block.name for block in uses])
        if text and not uses:
            return f"{text} (This reply was cut off at the {self.MAX_TOKENS}-token limit.)"
        step = f" while preparing {', '.join(block.name for block in uses)}" if uses else ""
        return (f"BRAIN_OUTPUT_LIMIT: Claude hit the {self.MAX_TOKENS}-token limit{step}. That step did NOT run. "
                "Earlier steps in this request may have run. Ask for a smaller piece, or use a coding worker for a large file.")

    @staticmethod
    def _end(turn, reply):
        turn.append({"role": "assistant", "content": reply})
        return reply

    @classmethod
    def _trim(cls, history):
        """Keep recent whole requests. The newest stays even when its tool rounds exceed the limit."""
        starts = [i for i, message in enumerate(history) if message["role"] == "user" and isinstance(message["content"], str)]
        return history[next((i for i in starts if len(history) - i <= cls.HISTORY), starts[-1]):]


def voice_tool(registry):
    """What Gemini Live may call: consult_brain, plus the direct tools with the registry's own schemas."""
    declare = b5.types.FunctionDeclaration
    brain = declare(
        name="consult_brain", description="Ask Claude for multi-step work, files, PowerShell, coding workers, PC stats, "
                                          "memory, and complex reasoning. Also pass on Confirm or Cancel when Claude asked for it.",
        parameters_json_schema={"type": "object", "properties": {"request": {"type": "string"}}, "required": ["request"]},
    )
    schemas = [registry[name]["schema"] for name in DIRECT_TOOLS]
    return b5.types.Tool(function_declarations=[brain, *(
        declare(name=schema["name"], description=schema["description"], parameters_json_schema=schema["input_schema"])
        for schema in schemas)])


class RepeatGuard:
    """Runs direct tools. Gemini sometimes fires the same call again, so a repeat gets the first result.

    An action repeats if it comes in the same speech turn or within ACTION_REPEAT_S of the first one ending.
    The turn alone is not enough: Gemini can end the turn right after its first call, and then TURN holds None.
    Only a repeat of the latest call counts: minimize, focus, minimize is three real actions.
    """

    def __init__(self):
        self.lock, self.last = threading.Lock(), None

    async def run(self, registry, name, args):
        key, turn = (b5.HOST.generation, name, json.dumps(args, sort_keys=True, default=str)), TURN.get()[0]
        # The call is recorded before it runs, so an overlapping repeat finds it and waits for its result.
        with self.lock:
            entry = self.last
            repeat = entry is not None and entry.key == key and self._is_repeat(registry, name, turn, entry)
            if not repeat:
                entry = self.last = SimpleNamespace(key=key, turn=turn, ended=0.0)
                entry.job = asyncio.create_task(self._timed(registry, name, args, entry))
        if repeat:
            registry.logger.write(f"REPEAT SKIPPED {name}", arguments=args)
        # Shielded, so the result is still kept if the first caller is cancelled.
        return await asyncio.shield(entry.job)

    @staticmethod
    def _is_repeat(registry, name, turn, entry):
        if not entry.job.done():
            return True
        if entry.job.cancelled():
            return False
        # An old "please confirm" is wrong once nothing is waiting any more.
        if entry.job.result().startswith("PENDING_APPROVAL") and not registry.pending:
            return False
        # The user spoke again while something is waiting, so this Confirm or Cancel is a real answer.
        if name == "confirm_pending_action" and registry.pending and turn not in (None, entry.turn):
            return False
        age = time.monotonic() - entry.ended
        if name in ACTION_TOOLS:
            return age < ACTION_REPEAT_S or (turn is not None and turn is entry.turn)
        return age < LOOKUP_REPEAT_S

    @staticmethod
    async def _timed(registry, name, args, entry):
        try:
            return await asyncio.to_thread(registry.dispatch, name, args)
        finally:
            entry.ended = time.monotonic()


GUARD = RepeatGuard()


async def handle_tools(session, calls, brain, cancelled):
    """Brick 5A's handler plus the direct tools. Each call runs in a thread, so audio keeps flowing."""
    task, generation, responses = asyncio.current_task(), b5.HOST.generation, []
    with b5.HOST.lock:
        b5.HOST.tasks.add(task)
    try:
        for call in calls:
            name, args = call.name or "", call.args or {}
            if call.will_continue or (call.id and call.id in cancelled):
                continue
            if b5.HOST.generation != generation:
                responses.append(b5._killed_response(call))
                continue
            try:
                if name == "consult_brain":
                    result = await asyncio.to_thread(brain.ask, str(args.get("request", "")))
                elif name in DIRECT_TOOLS:
                    result = await GUARD.run(brain.registry, name, args)
                    print(f"[DIRECT {name}] {win.redact(result)[:180]}")
                else:
                    result = f"Unknown tool: {win.redact(name)}. Use consult_brain."
            except asyncio.CancelledError:
                responses.append(b5._killed_response(call))
                while task.cancelling():
                    task.uncancel()
                await b5._send_tools(session, responses)
                return
            except Exception:
                traceback.print_exc()
                result = f"{name} failed. The raw traceback is printed above."
            if b5.HOST.generation != generation or (call.id and call.id in cancelled):
                responses.append(b5._killed_response(call))
                continue
            responses.append(b5.types.FunctionResponse(id=call.id, name=name, response={"result": result}))
        await b5._send_tools(session, responses)
    finally:
        with b5.HOST.lock:
            b5.HOST.tasks.discard(task)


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

    # Single integration point for the globals consumed by the legacy runtime.
    b5.dispatch = registry.dispatch
    b5.TOOLS = [entry["schema"] for entry in registry.values()]
    legacy.STATIC_BLOCK = {**legacy.STATIC_BLOCK, "text": BRAIN_RULES + " These execution rules override earlier tier descriptions. " + legacy.STATIC_BLOCK["text"]}
    search.configure(config)
    b4.PERSONA, b4.VOICE_TOOL, b5.recv = legacy.PERSONA + RULES, voice_tool(registry), win.receiver(TURN)
    b5.handle_tools = handle_tools

    def mark(live_status, name):
        b5.HOST.status = live_status
        b5.mark(live_status, name)

    b4.mark = mark
    legacy._pump = win.worker_output
    legacy._alert = win.worker_popup
    win.apply_worker_defaults()
    legacy.MGR.state = state
    legacy.MGR.hooks.append(win.worker_notice)
    legacy.MGR.hooks.append(lambda job: registry.logger.write(
        "WORKER DONE", job=job.job_id, engine=job.engine, status=job.status, exit_code=job.exit_code))

    escape = win.escape_listener(registry)
    state.icon = b5b.pystray.Icon("jarvis", b5b.draw_icon(b6._color(state)), status(state, registry), menu(state, registry))
    state.voice = threading.Thread(target=legacy._voice, args=(state, key, model, Brain(config, registry)), daemon=True)
    state.hotkeys = b5b.keyboard.GlobalHotKeys({b5b.HOTKEY: lambda: b6.toggle_voice(state, True)})
    try:
        registry.set_mode("SAFE", source="startup")
        win.SPEAKER.start()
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
        win.SPEAKER.close()
        if registry.timer:
            registry.timer.cancel()


def _check_brain(registry, folder):
    """Drive the real loop with a scripted client. No network call is made."""
    def block(kind, **data):
        return SimpleNamespace(type=kind, model_dump=lambda exclude_none=True: {"type": kind, **data}, **data)

    def reply(stop, *content):
        return SimpleNamespace(stop_reason=stop, content=list(content), usage="usage")

    def listing(number):
        return reply("tool_use", block("thinking", thinking="t", signature="s"),
                     block("tool_use", id=f"t{number}", name="list_directory", input={"path": str(folder)}))

    calls, script = [], []

    def create(**kwargs):
        calls.append({**kwargs, "messages": json.loads(json.dumps(kwargs["messages"]))})
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    brain = Brain({"CLAUDE_BRAIN_MODEL": "check", "ANTHROPIC_API_KEY": "check"}, registry)
    brain.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    assert type(brain).ask is not b5.Brain.ask and (Brain.MAX_TOKENS, Brain.MAX_STEPS) == (4096, 10)

    # Ten rounds at most. A long request must not wipe itself out of the history.
    script[:] = [listing(number) for number in range(12)]
    assert brain.ask("loop sk-ant-secret123").startswith("Tool loop stopped after 10 rounds")
    assert len(calls) == 10 and all(call["max_tokens"] == 4096 for call in calls)
    assert calls[0]["system"][0] is legacy.STATIC_BLOCK and "cache_control" in calls[0]["system"][0]
    assert [tool["name"] for tool in calls[0]["tools"]] == list(registry)
    assert calls[1]["messages"][1]["content"][0]["type"] == "thinking" and brain.usage == "usage"
    assert brain.history[0]["content"] == "loop [REDACTED]" and not legacy._thinking_left(brain.history)

    # A cut-off tool call never reaches the registry, even if its arguments look complete.
    victim = folder / "cut.txt"
    cut = block("tool_use", id="cut", name="write_text_file", input={"path": str(victim), "content": "half"})
    script[:] = [reply("max_tokens", cut)]
    registry.set_mode("FLOW", source="check")
    answer = brain.ask("write a big file")
    assert answer.startswith("BRAIN_OUTPUT_LIMIT") and "write_text_file" in answer and not victim.exists()
    script[:] = [reply("max_tokens", block("text", text="Half an answer"))]
    assert brain.ask("talk").startswith("Half an answer (This reply was cut off")

    # A stale signature resends one call. The tool that already ran is not repeated.
    del calls[:]
    script[:] = [listing(1), RuntimeError("Invalid signature in thinking block"), reply("end_turn", block("text", text="ok"))]
    assert brain.ask("recover") == "ok" and len(calls) == 3
    assert legacy._thinking_left(calls[1]["messages"]) and not legacy._thinking_left(calls[2]["messages"])
    script[:] = [RuntimeError("Invalid signature in thinking block"), reply("end_turn", block("text", text="ok"))]
    assert brain.ask("fresh") == "ok" and [message["content"] for message in calls[-1]["messages"]] == ["fresh"]

    # Failures and the kill switch leave a usable history.
    before = json.dumps(brain.history)
    script[:] = [listing(1), RuntimeError("boom")]
    try:
        brain.ask("fail")
    except RuntimeError as exc:
        assert str(exc) == "boom"
    else:
        raise AssertionError("ask should raise")
    assert json.dumps(brain.history) == before

    def killed(**kwargs):
        b5.HOST.generation += 1
        return reply("tool_use", cut)

    brain.client.messages.create = killed
    assert brain.ask("kill") == "Kill switch stopped this request." and not victim.exists()
    registry.set_mode("SAFE", source="check")


def _check_worker_defaults():
    assert {"apply_worker_defaults", "worker_notice", "worker_popup", "Brain"} <= set(boot.__code__.co_names)
    source = Path(legacy.__file__).read_bytes()
    saved = legacy._BUILTIN["claude"], legacy.WORKER_TIMEOUT_S
    try:
        win.apply_worker_defaults()
        command = legacy._command(legacy._adapters()["claude"], "claude", "say hi")
        assert legacy.WORKER_TIMEOUT_S == 900
        if "claude" not in legacy._custom():
            assert command == ["claude", "--permission-mode", "acceptEdits", "-p", "say hi"]
        for bad in ({"workdir": r"C:\Windows", "task": "x"}, {"workdir": str(ROOT), "task": "read .env"}):
            assert win.protected("start_coding_worker", {"engine": "claude", **bad})
    finally:
        legacy._BUILTIN["claude"], legacy.WORKER_TIMEOUT_S = saved
    assert Path(legacy.__file__).read_bytes() == source


def _check_speech():
    """Use a silent voice that stays busy until released, and forbid any new process."""
    release, spoken, stopped, warmups = threading.Event(), [], [], []

    class SilentVoice:
        def speak(self, text):
            spoken.append(text)

        def wait(self, milliseconds):
            return release.wait(milliseconds / 1000)

        def stop(self):
            stopped.append(spoken[-1])

        def close(self):
            pass

    def no_process(*_args, **_kwargs):
        raise AssertionError("speech must not start a process")

    def until(ready):
        limit = time.monotonic() + 3
        while not ready() and time.monotonic() < limit:
            time.sleep(0.01)
        assert ready()

    def job(status):
        return SimpleNamespace(engine="claude", status=status)

    speaker = win.Speaker(SilentVoice)
    saved_popen, saved_gate = subprocess.Popen, b5.HOST.gate
    subprocess.Popen = no_process
    b5.HOST.gate = SimpleNamespace(trigger_warmup=warmups.append)
    try:
        started = time.monotonic()
        win.worker_notice(job("done"), speaker)
        until(lambda: spoken)
        for _ in range(3):
            win.spoken_notice(speaker)
        for status in ("failed", "timeout", "stopped"):
            win.worker_notice(job(status), speaker)
        assert time.monotonic() - started < 1 and spoken == ["Claude worker finished."] and warmups[0] == 0.6
        release.set()
        until(lambda: len(spoken) == 4)
        assert spoken[1:] == ["Turbo mode. Running action.", "Claude worker failed.", "Claude worker timed out."]
        until(lambda: warmups[-1] == 0.35)
        release.clear()
        win.spoken_notice(speaker)
        until(lambda: len(spoken) == 5)
        b5.HOST.generation += 1
        until(lambda: stopped)
        # The real Windows voice must open and close here too. It says nothing.
        win.SapiVoice().close()
    finally:
        release.set()
        speaker.close()
        subprocess.Popen, b5.HOST.gate = saved_popen, saved_gate
    assert not speaker.thread.is_alive()


def _check_open_and_close(registry, folder):
    """Record what would be opened or closed. No real window is touched."""
    opened, posted = [], []
    note, script, secret = folder / "note.txt", folder / "run.BAT", folder / "credentials.json"
    for path in (note, script, secret):
        path.write_text("x", encoding="utf-8")
    dispatch = registry.dispatch
    saved = win.os.startfile, win._windows, win._api
    shell = saved[2](win._user, "GetShellWindow", win.w.HWND)()

    def api(dll, name, result, *args):
        return (lambda *call: posted.append(call) or 1) if name == "PostMessageW" else saved[2](dll, name, result, *args)

    win.os.startfile = lambda target: opened.append(Path(target))
    win._windows = lambda: [(7, "note.txt - Notepad"), (8, "a - Chrome"), (9, "b - Chrome"), (shell, "Desktop shell")]
    win._api = api
    try:
        registry.set_mode("SAFE", source="check")
        assert dispatch("open_path", {"path": str(note)}).startswith("PENDING_APPROVAL")
        assert "close_window note.txt" in dispatch("close_window", {"title_substring": "note.txt"})
        assert not opened and not posted
        registry.set_mode("FLOW", source="check")
        for target in (note, folder):
            assert dispatch("open_path", {"path": str(target)}).startswith("Opened")
            assert opened[-1].samefile(target)
        assert dispatch("open_path", {"path": str(script)}).startswith("PENDING_APPROVAL")
        assert dispatch("open_path", {"path": str(folder / "gone.txt")}).startswith("Path not found")
        for bad in (folder / ".env", secret, r"C:\Windows\notepad.exe", r"C:\Program Files"):
            assert dispatch("open_path", {"path": str(bad)}).startswith("BLOCKED_TIER_3"), bad
        assert len(opened) == 2
        assert dispatch("close_window", {"title_substring": "NOTE.txt"}).startswith("Asked note.txt - Notepad to close")
        for title, answer in (("chrome", "Found 2"), ("missing", "Found 0"), ("", "Found 0"), ("Desktop shell", "That is the Windows desktop")):
            assert dispatch("close_window", {"title_substring": title}).startswith(answer), title
        assert posted == [(7, 0x0010, 0, 0)]
    finally:
        win.os.startfile, win._windows, win._api = saved
        registry.set_mode("SAFE", source="check")


def _check_window_control(registry):
    """Drive one small throwaway window through the real tools. No other window is changed."""
    c, w, user = win.c, win.w, win._user
    title = f"JARVIS self-check {time.monotonic_ns()}"
    ready, stop, handles = threading.Event(), threading.Event(), []
    saved_show = win._show_window

    def pump():
        create = win._api(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int,
                          c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        peek = win._api(user, "PeekMessageW", w.BOOL, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
        send = win._api(user, "DispatchMessageW", c.c_ssize_t, c.POINTER(w.MSG))
        # 0x10CF0000 is a normal visible window with minimize and maximize buttons.
        hwnd = create(0, "STATIC", title, 0x10CF0000, 80, 80, 320, 160, None, None, None, None)
        handles.append(hwnd)
        ready.set()
        message = w.MSG()
        while hwnd and not stop.is_set():
            while peek(c.byref(message), None, 0, 0, 1):
                send(c.byref(message))
            time.sleep(0.005)
        if hwnd:
            win._api(user, "DestroyWindow", w.BOOL, w.HWND)(hwnd)

    thread = threading.Thread(target=pump, daemon=True)
    thread.start()
    dispatch, target = registry.dispatch, {"title_substring": title}
    saved = win._windows
    try:
        assert ready.wait(5) and handles[0]
        minimized = win._api(user, "IsIconic", w.BOOL, w.HWND)
        assert dispatch("get_active_window", {}).startswith(("Active window: ", "No window is in front"))
        registry.set_mode("SAFE", source="check")
        for name in ("focus_window", "minimize_window", "maximize_window"):
            assert dispatch(name, target).startswith(f"PENDING_APPROVAL: {name} {title}"), name
        assert not minimized(handles[0])
        registry.set_mode("FLOW", source="check")
        assert dispatch("minimize_window", target) == f"Minimized {title}." and minimized(handles[0])
        # Windows may still refuse, for example on a locked PC. The answer must match what really happened.
        focused = dispatch("focus_window", target)
        assert not minimized(handles[0]) and focused.startswith((f"Focused {title}", f"Windows refused to focus {title}")), focused
        if focused.startswith("Focused"):
            assert dispatch("get_active_window", {}) == f"Active window: {title}"
        assert dispatch("maximize_window", target) == f"Maximized {title}."
        assert title in dispatch("list_windows", {})
        # Hide the real window the way a tray app does. It is never iconic, but it did leave the screen.
        win._show_window = lambda hwnd, _command: saved_show(hwnd, 0)
        assert dispatch("minimize_window", target) == f"Minimized {title}." and not minimized(handles[0])
        saved_show(handles[0], 5)
        # A window that ignores the request must still be reported as refused.
        win._show_window = lambda _hwnd, _command: None
        assert dispatch("minimize_window", target) == f"Windows refused to minimize {title}."
        win._show_window = saved_show
        print(f"[CHECK] Real window test: {focused.split(title)[0].strip()} the test window after minimizing it.")

        win._windows = lambda: [(8, "a - Chrome"), (9, "b - Chrome"), (10, "Chrome")]
        for name in ("focus_window", "minimize_window", "maximize_window"):
            answer = dispatch(name, {"title_substring": "- chrome"})
            assert answer.startswith("Found 2") and answer.endswith("a - Chrome\nb - Chrome"), answer
            assert dispatch(name, {"title_substring": "missing"}).startswith("Found 0")
        assert win._one_window("chrome") == (10, "Chrome")
    finally:
        win._windows, win._show_window = saved, saved_show
        stop.set()
        thread.join(timeout=3)
        registry.set_mode("SAFE", source="check")


def _check_launcher(registry, folder):
    """Use real .lnk files in a temporary Start Menu, and record launches instead of starting apps."""
    c, w = win.c, win.w
    start_menu, app = folder / "Start Menu", folder / "app.exe"
    (start_menu / "Sub").mkdir(parents=True)
    app.write_bytes(b"")

    def link(name, target):
        with launcher.shell_link() as (shell, file):
            win._hr(win._com(shell, 20, c.c_long, w.LPCWSTR)(shell, str(target)))
            win._hr(win._com(file, 6, c.c_long, w.LPCWSTR, w.BOOL)(file, str(start_menu / f"{name}.lnk"), True))

    for name in ("Obsidian", "OBS Studio", "Sub/Uninstall OBS", "Google Chrome", "Chrome Remote Desktop", "Everything",
                 "Notepad++", "Git CMD"):
        link(name, app)
    link("Old App", folder / "gone.exe")
    (start_menu / "Docs.url").write_text("[InternetShortcut]\nURL=https://example.com\n", encoding="utf-8")
    opened, dispatch = [], registry.dispatch
    saved = win.os.startfile, launcher.start_menus, launcher.store_apps
    win.os.startfile = lambda *call: opened.append(tuple(str(part) for part in call))
    launcher.start_menus = lambda: [start_menu, folder / "no such menu"]
    launcher.store_apps = lambda: {"WhatsApp": "Test.WhatsApp_1!App", "Everything Store": "Test.Everything_1!App"}
    try:
        registry.set_mode("SAFE", source="check")
        assert dispatch("launch_app", {"query": "OBS"}).startswith("PENDING_APPROVAL: launch_app OBS") and not opened
        registry.set_mode("FLOW", source="check")
        for spoken, name in (("OBS", "OBS Studio"), ("chrome", "Google Chrome"), ("everything.", "Everything"),
                             ("obsid", "Obsidian"), ("docs", "Docs"), ("Notepad++", "Notepad++"), ("git cmd", "Git CMD")):
            assert dispatch("launch_app", {"query": spoken}) == f"Launched {name}.", spoken
            assert Path(opened[-1][0]).stem == name
        for spoken, part in (("This PC", "shell:MyComputerFolder"), ("my computer", "shell:MyComputerFolder"),
                             ("Recycle Bin", "shell:RecycleBinFolder"), ("settings", "ms-settings:"),
                             ("task manager", "taskmgr.exe"), ("notepad", "notepad.exe"), ("cmd", "cmd.exe"),
                             ("calculator", "calc.exe"), ("explorer", "explorer.exe"),
                             ("WhatsApp", r"explorer.exe open shell:AppsFolder\Test.WhatsApp_1!App")):
            assert dispatch("launch_app", {"query": spoken}).startswith("Launched"), spoken
            assert part in " ".join(opened[-1]), spoken
        count = len(opened)
        answer = dispatch("launch_app", {"query": "chrome browser"})
        assert answer.startswith("App not found") and "Google Chrome" in answer
        for spoken, answer in (("zzqq", "App not found"), ("uninstall obs", "App not found"), ("  ", "Say which app"),
                               ("old app", "Not launched")):
            assert dispatch("launch_app", {"query": spoken}).startswith(answer), spoken
        assert len(opened) == count
        # Ask Windows once for the real Store list. Every entry needs an ID that AppsFolder can open.
        real = saved[2]()
        assert real and all("!" in app_id for app_id in real.values()) and saved[2]() is real
    finally:
        win.os.startfile, launcher.start_menus, launcher.store_apps = saved
        registry.set_mode("SAFE", source="check")


def _check_direct_tools(registry, folder):
    """Send Gemini-style calls through the real handler with a stand-in session. No network call is made."""
    declared = {item.name: item for item in voice_tool(registry).function_declarations}
    assert set(declared) == {"consult_brain", *DIRECT_TOOLS}
    for name in DIRECT_TOOLS:
        assert declared[name].parameters_json_schema is registry[name]["schema"]["input_schema"]
        assert name in RULES
    assert "list_windows" in DIRECT_TOOLS and "same verb the tool returned" in RULES
    assert {"handle_tools", "voice_tool", "configure"} <= set(boot.__code__.co_names)

    sent, threads = [], []

    async def send_tool_response(function_responses):
        sent.extend(function_responses)

    session = SimpleNamespace(send_tool_response=send_tool_response)
    brain = SimpleNamespace(registry=registry, ask=lambda request: f"brain heard {request}")

    def call(name, turn=None, **args):
        """One Gemini tool call. turn is the (speech turn, words) pair that the receiver would set."""
        del sent[:]
        token = TURN.set(turn or (None, ""))
        try:
            with redirect_stdout(io.StringIO()):
                asyncio.run(handle_tools(session, [b5.types.FunctionCall(id="1", name=name, args=args)], brain, set()))
        finally:
            TURN.reset(token)
        assert [(item.id, item.name) for item in sent] == [("1", name)]
        return sent[0].response["result"]

    entry, saved_search = registry["set_volume"], registry["web_search"]["handler"]
    saved_volume, volumes = entry["handler"], []

    def set_volume(**args):
        threads.append(threading.current_thread())
        volumes.append(args)
        return "Volume changed."

    entry["handler"] = set_volume
    registry["web_search"]["handler"] = lambda query: f"searched {query}"
    note = folder / "direct.bat"
    note.write_text("x", encoding="utf-8")
    try:
        assert call("consult_brain", request="hi") == "brain heard hi"
        for name in ("run_powershell", "trash_file", "write_text_file", "nonsense"):
            assert call(name, command="Get-Date").startswith("Unknown tool")
        for mode in MODES:
            registry.set_mode(mode, source="check")
            for path in (folder / ".env", r"C:\Windows\notepad.exe", r"C:\Program Files"):
                assert call("open_path", path=str(path)).startswith("BLOCKED_TIER_3"), (mode, path)
            assert call("web_search", query="news") == "searched news"
        registry.set_mode("SAFE", source="check")
        first, second = object(), object()
        assert call("set_volume", (first, "volume 30"), action="set", level=30).startswith("PENDING_APPROVAL") and not volumes
        assert call("confirm_pending_action", (first, "volume 30"), decision="confirm").startswith("PENDING_APPROVAL")
        assert call("confirm_pending_action", (second, "ਕਨਫਰਮ"), decision="ਕਨਫਰਮ") == "Volume changed."
        assert volumes == [{"action": "set", "level": 30}] and threads[0] is not threading.main_thread()
        assert call("set_volume", (first, "mute"), action="mute").startswith("PENDING_APPROVAL")
        assert call("confirm_pending_action", (second, "nahi"), decision="cancel").startswith("Cancelled")
        assert call("set_execution_mode", (first, "turbo"), mode="TURBO").startswith("PENDING_APPROVAL") and registry.mode == "SAFE"
        assert call("set_execution_mode", (first, "flow"), mode="flow") == "Mode is FLOW."
        assert call("set_volume", action="mute") == "Volume changed." and len(volumes) == 2
        assert call("open_path", path=str(note)).startswith("PENDING_APPROVAL")
        registry.set_mode("TURBO", source="check")
        assert call("set_volume", action="unmute") == "Volume changed." and registry.pending is None
        assert '"event": "TOOL set_volume"' in registry.logger.path("jsonl").read_text(encoding="utf-8")

        # The event loop must keep ticking while a slow tool runs, because it also carries the audio.
        entry["handler"] = lambda **args: time.sleep(0.4) or "slow"

        async def ticks():
            job = asyncio.create_task(handle_tools(
                session, [b5.types.FunctionCall(id="1", name="set_volume", args={"action": "up"})], brain, set()))
            count = 0
            while not job.done():
                await asyncio.sleep(0.01)
                count += 1
            return count

        with redirect_stdout(io.StringIO()):
            assert asyncio.run(ticks()) > 5

        # A repeat runs once and gets the same result, inside one message or as overlapping messages.
        def slow_volume(**args):
            volumes.append(args)
            time.sleep(0.1)
            return f"Volume changed, run {len(volumes)}."

        def burst(*messages, turn=None, name="set_volume", age=0.0, fresh=False):
            """Send messages at the same time, as if age seconds had passed. Returns every result."""
            async def send():
                await asyncio.gather(*(handle_tools(session, [
                    b5.types.FunctionCall(id=str(i), name=name, args=args) for i, args in enumerate(message)
                ], brain, set()) for message in messages))

            if fresh:
                GUARD.last = None
                del volumes[:]
            elif GUARD.last:
                GUARD.last.ended -= age
            del sent[:]
            token = TURN.set((turn, "confirm"))
            try:
                with redirect_stdout(io.StringIO()):
                    asyncio.run(send())
            finally:
                TURN.reset(token)
            assert len(sent) == sum(map(len, messages))
            return [item.response["result"] for item in sent]

        entry["handler"] = slow_volume
        assert ACTION_TOOLS < set(DIRECT_TOOLS)
        registry.set_mode("FLOW", source="check")
        up, down, turn, later = {"action": "up"}, {"action": "down"}, object(), object()
        ran_once = ["Volume changed, run 1."]
        assert burst([up], [up], turn=turn, fresh=True) == ran_once * 2 and len(volumes) == 1, "overlapping messages"
        assert burst([up, up], turn=turn, fresh=True) == ran_once * 2 and len(volumes) == 1, "one message"
        # The live leak: Gemini ended the turn after its first call, so the repeats arrived with no turn.
        assert burst([up], turn=turn, fresh=True) == burst([up]) == burst([up], age=2) == ran_once and len(volumes) == 1
        assert burst([up], age=1.1) == ["Volume changed, run 2."], "after 3 seconds it is a new request"
        assert burst([up], turn=turn, fresh=True) == burst([up], turn=turn, age=60) == ran_once, "same turn, any age"
        assert burst([up], turn=later) == ["Volume changed, run 2."], "a new turn after 3 seconds"
        burst([up, down, up], turn=turn, fresh=True)
        assert volumes == [up, down, up]
        # Lookups keep the short window, even in the same turn.
        looked, saved_list = [], registry["list_windows"]["handler"]
        registry["list_windows"]["handler"] = lambda: looked.append(1) or "windows"
        try:
            burst([{}], [{}], turn=turn, name="list_windows", fresh=True)
            assert len(looked) == 1
            burst([{}], turn=turn, name="list_windows", age=1.1)
            assert len(looked) == 2
        finally:
            registry["list_windows"]["handler"] = saved_list

        # A second Confirm gets the first result, not "No pending action."
        registry.set_mode("SAFE", source="check")
        yes, confirm = {"decision": "Confirm"}, "confirm_pending_action"
        assert burst([up], turn=turn, fresh=True)[0].startswith("PENDING_APPROVAL")
        # Gemini confirms too early by itself. That must not swallow the user's own Confirm a moment later.
        assert burst([yes], turn=turn, name=confirm)[0].startswith("PENDING_APPROVAL") and not volumes
        assert burst([yes], turn=later, name=confirm) == ran_once
        assert burst([yes], name=confirm, age=0.3) == ran_once and len(volumes) == 1
        # Changing the mode drops the waiting request, so the old "please confirm" must not be repeated.
        assert burst([down], turn=turn, fresh=True)[0].startswith("PENDING_APPROVAL")
        registry.set_mode("FLOW", source="check")
        assert burst([down]) == ran_once
    finally:
        entry["handler"], registry["web_search"]["handler"] = saved_volume, saved_search
        GUARD.last = None
        registry.set_mode("SAFE", source="check")


def _check_web_search(registry):
    """Check the schema and the answer format from scripted responses. No network call is made."""
    entry = registry["web_search"]
    assert entry["handler"] is search.web_search and entry["policy_group"] == "tier1"
    assert entry["schema"]["input_schema"]["required"] == ["query"] and "open_app" not in registry

    def text(words, *sites):
        cites = [SimpleNamespace(type="web_search_result_location", title=site, url=f"https://{site}/x") for site in sites]
        return SimpleNamespace(type="text", text=words, citations=cites or None)

    def found(content):
        return SimpleNamespace(type="web_search_tool_result", content=content)

    def response(*content, stop="end_turn"):
        return SimpleNamespace(stop_reason=stop, content=list(content))

    broken = found(SimpleNamespace(error_code="too_many_requests"))
    reply = response(text("Let me look."), found([]), text("A fact. " * 100, "a.com", "a.com"), text("A fact. " * 100, "b.com", "c.com", "d.com"))
    summary, _, sources = search.summarize(reply).partition("\nSources:\n")
    assert len(summary) <= search.SUMMARY_LIMIT and summary.startswith("A fact.") and summary.endswith("fact.")
    assert sources.splitlines() == [f"{site}: https://{site}/x" for site in ("a.com", "b.com", "c.com")]
    assert "did not search the web" in search.summarize(response(text("Old news.")))
    assert "none cited" in search.summarize(response(found([]), text("Maybe.")))
    assert search.summarize(response(found([]))) == "The web search returned no answer."
    # A failed search must not pass on what Claude says from memory.
    answer = search.summarize(response(broken, text("I think it is 5.")))
    assert answer.startswith("web_search failed: the search tool returned too_many_requests") and "5" not in answer
    assert search.summarize(response(broken, found([]), text("Yes.", "a.com"))).startswith("Yes.")
    assert "stopped early (max_tokens)" in search.summarize(response(found([]), text("Half"), stop="max_tokens"))

    sent, outcome = [], []

    class Client:
        def __init__(self, **options):
            self.messages = SimpleNamespace(create=self.create)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def create(self, **request):
            sent.append(request)
            if isinstance(outcome[0], Exception):
                raise outcome[0]
            return outcome[0]

    sdk = search.anthropic
    call = SimpleNamespace(method="POST", url="https://check.invalid", headers={})
    refused = sdk.RateLimitError("slow down", response=SimpleNamespace(request=call, status_code=429, headers={}),
                                 body={"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}})
    saved = sdk.Anthropic, dict(search._settings)
    sdk.Anthropic = Client
    try:
        search.configure({})
        assert "ANTHROPIC_API_KEY is missing" in registry.dispatch("web_search", {"query": "x"}) and not sent
        search.configure({"ANTHROPIC_API_KEY": "check", "CLAUDE_SEARCH_MODEL": "other"})
        assert search._settings["model"] == "other"
        search.configure({"ANTHROPIC_API_KEY": "check"})
        outcome[:] = [reply]
        assert registry.dispatch("web_search", {"query": "x sk-ant-secret123"}).startswith("A fact.")
        assert sent[0]["model"] == search.DEFAULT_MODEL and sent[0]["messages"][0]["content"] == "x [REDACTED]"
        assert sent[0]["tools"] == [{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}]
        for error, words in ((refused, "Claude returned 429 rate_limit_error"), (sdk.APITimeoutError(request=call), "no answer within"),
                             (sdk.APIConnectionError(request=call), "could not reach Claude")):
            outcome[:] = [error]
            with redirect_stderr(io.StringIO()) as raw:
                answer = registry.dispatch("web_search", {"query": "x"})
            assert answer.startswith("web_search failed: ") and words in answer and "Traceback" in raw.getvalue(), answer
    finally:
        sdk.Anthropic = saved[0]
        search._settings.update(saved[1])


def _check_tray_refresh(registry):
    """Run the real watcher with a stand-in icon and change the mode as voice does."""
    refreshed, state = [], b6._state(True)
    state.icon = SimpleNamespace(title="", icon=None, update_menu=lambda: refreshed.append(registry.mode))
    watcher = threading.Thread(target=win.watch_tray, args=(state, registry, status), daemon=True)
    watcher.start()
    try:
        for mode in ("FLOW", "TURBO", "SAFE"):
            registry.set_mode(mode, source="voice")
            limit = time.monotonic() + 3
            while mode not in refreshed[-1:] and time.monotonic() < limit:
                time.sleep(0.01)
            assert refreshed[-1:] == [mode], mode
        count = len(refreshed)
        time.sleep(0.5)
        assert len(refreshed) == count, "an unchanged mode must not rebuild the menu"
    finally:
        state.quitting = True
        watcher.join(timeout=2)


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
                     "ਹਾਂ", "ਹਾਂਜੀ।", "कन्फर्म", "कन्फ़र्म", "हाँ", "Confirm. Anything you like.",
                     "ok confirm, write anything", "ਕਨਫਰਮ, ਕੁਝ ਵੀ ਲਿਖ ਦਿਓ"):
            assert spoken_choice(text) == "confirm", text
        for text in ("cancel", "no", "stop", "nahi", "ਕੈਂਸਲ", "ਨਹੀਂ", "ਰੱਦ", "कैंसल", "नहीं",
                     "don't confirm", "ਕਨਫਰਮ ਨਾ ਕਰੋ", "Confirm. No, stop."):
            assert spoken_choice(text) == "cancel", text
        for text in ("", "turbo", "yes but wait", "what time is it", "confirm par ruko", "haan lekin",
                     "हाँ लेकिन रुको", "confirm kyun pooch rahe ho", "who approved this file", "I will confirm later"):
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

        with redirect_stdout(io.StringIO()):
            _check_brain(registry, workspace)
        _check_worker_defaults()
        _check_speech()
        _check_open_and_close(registry, workspace)
        _check_tray_refresh(registry)
        _check_window_control(registry)
        _check_launcher(registry, workspace)
        _check_direct_tools(registry, workspace)
        _check_web_search(registry)
        assert "MUST call a tool" in RULES and "NEVER say that a mode changed" in RULES
        print("[CHECK] Repeat guard: overlapping and back-to-back calls ran once and shared one result.")
        print("[CHECK] Brick 11 window control, app launcher, direct voice tools, and web search passed.")
        print("[CHECK] Tray refresh, open_path, close_window, and leading Confirm passed.")
        print("[CHECK] Brick 10 brain loop, worker defaults, and speech queue passed.")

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
