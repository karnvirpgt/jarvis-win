"""Brick 5B: tray icon, live audio-mode toggle, Ctrl+Shift+Space pause. Wraps brick5a."""
import asyncio, io, os, sys, threading, time, traceback
from contextlib import redirect_stdout
import pystray
from PIL import Image, ImageDraw
from pynput import keyboard
import brick5a_power as b5
from brick3_voice import Gate, load_settings, require_mme

ROOT, DEBOUNCE_S, HOTKEY = r"C:\jarvis-win", 0.4, "<ctrl>+<shift>+<space>"
TEAL, AMBER, RED = (0, 168, 148, 255), (224, 152, 16, 255), (196, 40, 40, 255)

class TrayState:
    def __init__(self, guard):
        self.lock, self.guard, self.muted, self.quitting = threading.Lock(), bool(guard), False, False
        self.last_hotkey = self.red_until = 0.0
        self.seen_gen, self.icon, self.voice, self.hotkeys = 0, None, None, None

def draw_icon(color):
    pen = ImageDraw.Draw(img := Image.new("RGBA", (64, 64), (0, 0, 0, 0)))
    pen.ellipse((4, 4, 59, 59), fill=color)
    pen.ellipse((18, 18, 45, 45), outline=(255, 255, 255, 255), width=4)
    pen.ellipse((28, 28, 35, 35), fill=(255, 255, 255, 255))
    return img

def _allow_hotkey(state):
    now = time.monotonic()
    with state.lock:
        if now - state.last_hotkey < DEBOUNCE_S:
            return False
        state.last_hotkey = now
    return True

def _write_gate(state):
    # shortcut: pause reuses Gate.closed, Brick 3's mic shutoff; split the flag if pause and shutdown must differ.
    with state.lock:
        if state.quitting or b5.HOST.gate is None:
            return
        gate = b5.HOST.gate
        gate.enabled = state.guard
        if bool(gate.closed) != state.muted:
            gate.closed = state.muted
            if state.muted:
                gate.clear()

def _color(state):
    now, gen = time.monotonic(), b5.HOST.generation
    with state.lock:
        if gen != state.seen_gen:
            state.seen_gen, state.red_until = gen, now + 1.0
        if state.muted or state.quitting or now < state.red_until:
            return RED
    with b5.HOST.lock:
        busy = bool(b5.HOST.tasks) or b5.HOST.in_model_turn
    return AMBER if busy or (b5.HOST.status or {}).get("now") == "SPEAKING" else TEAL

def _status_text(state):
    with state.lock:
        muted, guard, quitting = state.muted, state.guard, state.quitting
    name = "EXITING" if quitting else "MUTED" if muted else (b5.HOST.status or {}).get("now") or "STARTING"
    return f"Status: {name} / {'Speakers' if guard else 'Headphones'}"

def set_guard(state, enabled):
    with state.lock:
        if state.quitting or state.guard == bool(enabled):
            return
        state.guard = bool(enabled)
        chosen = state.guard
    _write_gate(state)
    print(f"[MODE] {'Half-Duplex, echo guard ON' if chosen else 'Full-Duplex, barge-in ON'}")

def toggle_voice(state, from_hotkey=False):
    if from_hotkey and not _allow_hotkey(state):
        return
    with state.lock:
        if state.quitting:
            return
        state.muted = not state.muted
        muted = state.muted
    _write_gate(state)
    print("[VOICE] mic muted" if muted else "[VOICE] mic live")

def _cancel_loop(loop):
    for task in asyncio.all_tasks(loop):
        task.cancel()

def stop_session(state):
    with state.lock:
        first, state.quitting, state.muted, gate = (not state.quitting), True, True, b5.HOST.gate
        if gate is not None:
            gate.closed = True
            gate.clear()
    if not first:
        return
    if state.hotkeys is not None:
        state.hotkeys.stop()
        state.hotkeys = None
    with b5.HOST.lock:
        proc = b5.HOST.proc
    if proc is not None and proc.poll() is None:
        proc.kill()
    loop = b5.HOST.loop
    if loop is not None and loop.is_running():
        loop.call_soon_threadsafe(_cancel_loop, loop)
    voice = state.voice
    if voice is not None and voice.is_alive() and threading.current_thread() is not voice: voice.join(timeout=8)

def _open_folder():
    try: os.startfile(ROOT)
    except Exception: traceback.print_exc()

def _exit(state):
    stop_session(state)
    if state.icon is not None: state.icon.stop()

def _menu(state):
    item = pystray.MenuItem
    return pystray.Menu(
        item(lambda _i: _status_text(state), None, enabled=False),
        item("Toggle Voice (Ctrl+Shift+Space)", lambda: toggle_voice(state)),
        item("Audio Mode: Speakers (Half-Duplex)", lambda: set_guard(state, True), checked=lambda _i: state.guard, radio=True),
        item("Audio Mode: Headphones (Full-Duplex)", lambda: set_guard(state, False), checked=lambda _i: not state.guard, radio=True),
        item("Kill / Stop Speech (Double-Esc)", lambda: b5.trip()),
        item(r"Open C:\jarvis-win Folder", lambda: _open_folder()),
        item("Exit J.A.R.V.I.S.", lambda: _exit(state)),
    )

def _watch(state):
    seen, color = object(), None  # painter thread; Icon.run() keeps the Windows pump on main
    while not state.quitting:
        try:
            gate = b5.HOST.gate
            if gate is not seen:
                seen = gate; _write_gate(state)
            nxt = _color(state)
            if state.icon is not None and nxt != color:
                state.icon.icon, state.icon.title, color = draw_icon(nxt), _status_text(state), nxt
        except Exception:
            traceback.print_exc()
        time.sleep(0.2)

def _voice(state, key, model, mic_id, speaker_id, brain):
    try:
        with state.lock: guard = state.guard
        asyncio.run(b5.run(key, model, mic_id, speaker_id, guard, brain))
    except asyncio.CancelledError:
        pass
    except Exception:
        traceback.print_exc()
    finally:
        print("[VOICE STOPPED]")

def _self_check():
    assert os.path.isdir(ROOT)
    blobs = set()
    for color in (TEAL, AMBER, RED):
        img = draw_icon(color)
        assert img.size == (64, 64) and img.getpixel((0, 0))[3] == 0
        assert img.getpixel((8, 32)) == color and img.getpixel((32, 32))[:3] == (255, 255, 255)
        blobs.add(img.tobytes())
    assert len(blobs) == 3 and len(keyboard.HotKey.parse(HOTKEY)) == 3
    state = TrayState(True)
    state.seen_gen = b5.HOST.generation
    menu = _menu(state)
    assert len(menu.items) == 7 and menu.items[0].text == "Status: STARTING / Speakers" and not menu.items[0].enabled
    assert menu.items[2].checked and not menu.items[3].checked
    gate = Gate(True)
    b5.HOST.gate = gate
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            set_guard(state, False); set_guard(state, True); set_guard(state, False)
            assert not gate.enabled and not state.guard and b5.HOST.gate is gate and b5.HOST.loop is None
            assert not menu.items[2].checked and menu.items[3].checked
            gate.push(b"\x02\x00" * 8); toggle_voice(state)
            assert state.muted and gate.closed and gate.take(2) == b"\x00\x00"
            toggle_voice(state); assert not state.muted and not gate.closed
            gate.push(b"\x02\x00" * 4); assert gate.take(2) == b"\x02\x00"
            assert _allow_hotkey(state) and not _allow_hotkey(state)
            state.last_hotkey = time.monotonic() - DEBOUNCE_S; assert _allow_hotkey(state)
            b5.HOST.generation += 1; assert _color(state) == RED
            stop_session(state)
            assert state.quitting and gate.closed and gate.take(2) == b"\x00\x00" and b5.HOST.proc is None
            stop_session(state)
        text = buf.getvalue()
        assert "Full-Duplex, barge-in ON" in text and "Half-Duplex, echo guard ON" in text
        assert "mic muted" in text and "mic live" in text
    finally:
        b5._reset_host()

def main():
    state = None
    try:
        _self_check(); b5._self_check()
        key, model, mic_id, speaker_id, env_guard = load_settings()
        require_mme(mic_id, "Mic", True); require_mme(speaker_id, "Speaker", False)
        brain = b5.Brain(); b5._arm_voice(); b5._start_kill_switch()
        state = TrayState(env_guard); state.seen_gen = b5.HOST.generation
        print(f"[MODE] {'Half-Duplex, echo guard ON' if env_guard else 'Full-Duplex, barge-in ON'}")
        print(f"[MODEL] {model}\n[BRAIN] {brain.model}")
        print("[KILL] Esc twice within 450 ms stops speech and PowerShell.\n[HOTKEY] Ctrl+Shift+Space pauses or resumes the mic.\n[TRAY] Switch Speakers / Headphones live. Exit is on the tray icon.")
        state.voice = threading.Thread(target=_voice, name="jarvis-voice", daemon=True, args=(state, key, model, mic_id, speaker_id, brain))
        state.voice.start()
        state.hotkeys = keyboard.GlobalHotKeys({HOTKEY: lambda: toggle_voice(state, True)}); state.hotkeys.start()
        threading.Thread(target=_watch, args=(state,), name="jarvis-icon", daemon=True).start()
        state.icon = pystray.Icon("jarvis", draw_icon(_color(state)), "J.A.R.V.I.S.", _menu(state))
        state.icon.run()
    except KeyboardInterrupt:
        print("\n[STOPPED]")
    finally:
        if state is not None: stop_session(state)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(); sys.exit(1)
