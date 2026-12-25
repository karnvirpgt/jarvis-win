"""Brick 6: daily tray start, Gemini auto-reconnect, muted standby. Phase 1 files stay untouched."""
import asyncio, io, sys, threading, time, traceback
from contextlib import redirect_stderr, redirect_stdout
import brick5a_power as b5
import brick5b_tray as b5b
from brick3_voice import load_settings, require_mme

def _state(guard):
    state = b5b.TrayState(guard)
    state.phase, state.force, state.wake = "STARTING", False, threading.Event()
    state.seen_gate = state.seen_color = state.seen_title = None
    state.seen_gen = b5.HOST.generation
    return state

def _bump(delay):
    return 15.0 if delay >= 8 else delay * 2

def _pause(state, delay):
    # Quit and Reconnect Voice Now must win even if the Event was already consumed.
    end = time.monotonic() + delay
    while not state.quitting and not state.force and (left := end - time.monotonic()) > 0:
        state.wake.clear()
        if state.quitting or state.force: break
        state.wake.wait(min(0.25, left))
    return state.quitting or state.force

def _loop(state, run, brain, now=time.monotonic, pause=_pause):
    delay = 2.0
    while not state.quitting:
        t0 = now()
        try:
            with state.lock:
                state.phase, state.force, guard = "LISTENING", False, state.guard
            run(guard, brain)
        except asyncio.CancelledError:
            print("[SESSION END] CancelledError")
        except Exception:
            traceback.print_exc()
        b5.HOST.in_model_turn = b5.HOST.drop_turn = False; b5.HOST.gate = None
        if state.quitting: break
        if now() - t0 >= 30: delay = 2.0
        with state.lock:
            muted, forced = state.muted, state.force
            state.phase = "RECONNECTING" if forced or not muted else "STANDBY"
        if forced: continue
        if muted:
            print("[STANDBY]")
            while not state.quitting and state.muted and not state.force:
                state.wake.clear()
                if state.quitting or not state.muted or state.force: break
                state.wake.wait(0.25)
            if state.quitting: break
            with state.lock: state.force, state.phase = False, "RECONNECTING"
            print("[RECONNECTING]"); delay = 2.0
            continue
        print(f"[RECONNECTING] {delay:.0f}s")
        if pause(state, delay):
            if state.quitting: break
            continue
        delay = _bump(delay)

def _color(state):
    base = b5b._color(state)
    with state.lock: phase = state.phase
    if base == b5b.RED or phase == "STANDBY": return b5b.RED
    return b5b.AMBER if phase == "RECONNECTING" else base

def _status_text(state):
    with state.lock:
        muted, guard, quitting, phase = state.muted, state.guard, state.quitting, state.phase
    if quitting: name = "EXITING"
    elif phase == "STANDBY": name = "STANDBY"
    elif phase == "RECONNECTING": name = "RECONNECTING"
    elif muted: name = "MUTED"
    else: name = (b5.HOST.status or {}).get("now") or phase or "STARTING"
    return f"Status: {name} / {'Speakers' if guard else 'Headphones'}"

def toggle_voice(state, from_hotkey=False):
    b5b.toggle_voice(state, from_hotkey)
    if not state.muted: state.wake.set()

def reconnect_now(state):
    with state.lock:
        if state.quitting: return
        state.force, state.phase = True, "RECONNECTING"
    print("[RECONNECTING]"); state.wake.set()
    loop = b5.HOST.loop
    if loop is not None and loop.is_running(): loop.call_soon_threadsafe(b5b._cancel_loop, loop)

def stop_session(state):
    with state.lock:
        first, state.quitting, state.muted, state.phase, gate = (not state.quitting), True, True, "EXITING", b5.HOST.gate
        if gate is not None: gate.closed, _ = True, gate.clear()
    state.wake.set()
    if not first: return
    if state.hotkeys is not None: state.hotkeys.stop(); state.hotkeys = None
    with b5.HOST.lock: proc = b5.HOST.proc
    if proc is not None and proc.poll() is None: proc.kill()
    loop = b5.HOST.loop
    if loop is not None and loop.is_running(): loop.call_soon_threadsafe(b5b._cancel_loop, loop)
    voice = state.voice
    if voice is not None and voice.is_alive() and threading.current_thread() is not voice: voice.join(timeout=8)

def _exit(state):
    stop_session(state)
    if state.icon is not None: state.icon.stop()

def _menu(state):
    item = b5b.pystray.MenuItem
    return b5b.pystray.Menu(
        item(lambda _i: _status_text(state), None, enabled=False),
        item("Toggle Voice (Ctrl+Shift+Space)", lambda: toggle_voice(state)),
        item("Audio Mode: Speakers (Half-Duplex)", lambda: b5b.set_guard(state, True), checked=lambda _i: state.guard, radio=True),
        item("Audio Mode: Headphones (Full-Duplex)", lambda: b5b.set_guard(state, False), checked=lambda _i: not state.guard, radio=True),
        item("Reconnect Voice Now", lambda: reconnect_now(state)),
        item("Kill / Stop Speech (Double-Esc)", lambda: b5.trip()),
        item(r"Open C:\jarvis-win Folder", lambda: b5b._open_folder()),
        item("Exit J.A.R.V.I.S.", lambda: _exit(state)),
    )

def _paint(state):
    # Brick 5B refreshes the tooltip only when the color changes. Headphones can switch while the icon stays teal.
    gate = b5.HOST.gate
    if gate is not state.seen_gate:
        state.seen_gate = gate; b5b._write_gate(state)
    nxt, text, icon = _color(state), _status_text(state), state.icon
    if icon is None or (nxt == state.seen_color and text == state.seen_title): return
    if nxt != state.seen_color: icon.icon, state.seen_color = b5b.draw_icon(nxt), nxt
    icon.title = state.seen_title = text

def _watch(state):
    while not state.quitting:
        try: _paint(state)
        except Exception: traceback.print_exc()
        time.sleep(0.2)

def _voice(state, key, model, mic_id, speaker_id, brain):
    try: _loop(state, lambda guard, same: asyncio.run(b5.run(key, model, mic_id, speaker_id, guard, same)), brain)
    finally: print("[VOICE STOPPED]")

def _self_check():
    load_settings()
    brain, seen, waits, clock, n = b5.Brain(), [], [], {"t": 0.0}, {"i": 0}
    hist, state = brain.history, _state(True)
    b5.HOST.pending, b5.HOST.in_model_turn, b5.HOST.drop_turn, b5.HOST.gate = {"keep": 1}, True, True, object()
    def run(guard, same):
        seen.append(same); n["i"] += 1; clock["t"] += 31 if n["i"] == 5 else 1
        state.quitting = n["i"] >= 6
        if not state.quitting: raise ConnectionError("ws drop")
    err = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(err):
        _loop(state, run, brain, now=lambda: clock["t"], pause=lambda s, d: waits.append(d) or False)
    assert waits == [2.0, 4.0, 8.0, 15.0, 2.0] and seen == [brain] * 6 and brain.history is hist
    assert b5.HOST.pending == {"keep": 1} and b5.HOST.gate is None and not b5.HOST.in_model_turn and not b5.HOST.drop_turn
    assert "ConnectionError" in err.getvalue() and "ws drop" in err.getvalue()
    state, hopped = _state(True), []
    state.muted = True
    def run_muted(guard, same):
        hopped.append(same); state.quitting = len(hopped) > 1
        if not state.quitting: raise TimeoutError("idle close")
    def kick():
        end = time.monotonic() + 2
        while state.phase != "STANDBY" and time.monotonic() < end: time.sleep(0.01)
        state.muted = False; state.wake.set()
    threading.Thread(target=kick, daemon=True).start()
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        _loop(state, run_muted, brain, pause=lambda s, d: (_ for _ in ()).throw(AssertionError("backoff while muted")))
    assert hopped == [brain, brain] and "[STANDBY]" in out.getvalue() and "[RECONNECTING]" in out.getvalue()
    assert "TimeoutError" in err.getvalue()
    b5._reset_host()
    state = _state(True)
    state.phase, state.icon = "LISTENING", type("Icon", (), {})()
    b5.HOST.status, b5.HOST.in_model_turn, b5.HOST.tasks = {"now": "LISTENING"}, False, set()
    _paint(state); first = state.icon.icon
    assert state.icon.title == "Status: LISTENING / Speakers" and _color(state) == b5b.TEAL
    buf = io.StringIO()
    with redirect_stdout(buf): b5b.set_guard(state, False)
    _paint(state)
    assert state.icon.title == "Status: LISTENING / Headphones" and state.icon.icon is first and _color(state) == b5b.TEAL
    assert "Full-Duplex, barge-in ON" in buf.getvalue()
    state.phase = "RECONNECTING"
    assert _color(state) == b5b.AMBER and _status_text(state).startswith("Status: RECONNECTING")
    state.phase, state.muted = "STANDBY", True
    assert _color(state) == b5b.RED and _status_text(state).startswith("Status: STANDBY")
    menu = _menu(state)
    assert len(menu.items) == 8 and menu.items[4].text == "Reconnect Voice Now" and not menu.items[0].enabled
    state = _state(False)
    def drop(guard, same): raise ConnectionError("backoff drop")
    state.voice = threading.Thread(target=lambda: _loop(state, drop, brain))
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        state.voice.start(); end = time.monotonic() + 2
        while state.phase != "RECONNECTING" and time.monotonic() < end: time.sleep(0.02)
        t0 = time.monotonic(); assert state.phase == "RECONNECTING"; stop_session(state); stop_session(state)
        assert time.monotonic() - t0 < 2 and not state.voice.is_alive() and state.quitting
    assert "backoff drop" in buf.getvalue() and "ConnectionError" in buf.getvalue()
    nap = _state(False); nap.wake.set(); t0 = time.monotonic(); slept = _pause(nap, 0.15)
    assert slept is False and not nap.quitting and not nap.force and not nap.wake.is_set() and time.monotonic() - t0 >= 0.12
    b5._reset_host()

def main():
    argv, state = sys.argv[1:], None
    try:
        if "--check" in argv or "--check-only" in argv:
            _self_check(); b5b._self_check(); b5._self_check()
            print("[CHECK] Brick 6, Brick 5B, and Brick 5A passed.")
            if "--check-only" in argv: return
        else:
            print("[START] Daily launch. --check runs the full safety check.")
        key, model, mic_id, speaker_id, guard = load_settings()
        require_mme(mic_id, "Mic", True); require_mme(speaker_id, "Speaker", False)
        brain = b5.Brain(); b5._arm_voice(); b5._start_kill_switch(); state = _state(guard)
        mode = "Half-Duplex, echo guard ON" if guard else "Full-Duplex, barge-in ON"
        print(f"[MODE] {mode}\n[MODEL] {model}\n[BRAIN] {brain.model}")
        print("[KILL] Esc twice within 450 ms stops speech and PowerShell.\n[HOTKEY] Ctrl+Shift+Space pauses or resumes the mic.")
        print("[RECONNECT] Live drops wait 2, 4, 8, then 15s. A muted drop waits in STANDBY.")
        state.voice = threading.Thread(target=_voice, name="jarvis-voice", daemon=True, args=(state, key, model, mic_id, speaker_id, brain))
        state.voice.start()
        state.hotkeys = b5b.keyboard.GlobalHotKeys({b5b.HOTKEY: lambda: toggle_voice(state, True)}); state.hotkeys.start()
        threading.Thread(target=_watch, args=(state,), name="jarvis-icon", daemon=True).start()
        state.icon = b5b.pystray.Icon("jarvis", b5b.draw_icon(_color(state)), _status_text(state), _menu(state))
        state.icon.run()
    except KeyboardInterrupt:
        print("\n[STOPPED]")
    finally:
        if state is not None: stop_session(state)

if __name__ == "__main__":
    try: main()
    except Exception:
        traceback.print_exc(); sys.exit(1)
