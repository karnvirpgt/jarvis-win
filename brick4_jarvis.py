"""Brick 4: Gemini Live voice calls Claude through one consult_brain tool."""
import asyncio, os, sys, threading, traceback
import numpy as np
import sounddevice as sd
from anthropic import Anthropic
from google import genai
from google.genai import types
from brick1_brain import SYSTEM, TOOLS, _as_dicts, get_pc_stats
from brick3_voice import (
    MIC_BLOCK, MIC_RATE, SPEAKER_BLOCK, SPEAKER_RATE, Gate,
    _self_check as _gate_check, ask_guard, load_settings, mark, require_mme, send_mic,
)

MIC_QUEUE_MAX = 25
PERSONA = (
    "You are the voice interface of J.A.R.V.I.S. on Karnvir's Windows PC. Speak natural, crisp "
    "Roman Punjabi / Hinglish with English technical terms (1-2 short sentences). Handle simple "
    "greetings directly. For ANY question about PC hardware stats, technical tasks, system changes, "
    "file deletion, or anything requiring real judgment/pushback, ALWAYS call consult_brain first — "
    "NEVER invent PC numbers and NEVER override or soften the brain's safety refusal. Speak the "
    "brain's answer back naturally."
)
BRAIN_SYSTEM = [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]
VOICE_TOOL = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="consult_brain",
    description="Ask the deep reasoning brain (Claude) for live PC hardware stats, technical analysis, planning, safety checks, or any request that needs real PC data or pushback judgment.",
    parameters_json_schema={"type": "object", "properties": {"request": {"type": "string", "description": "Full request for the brain."}}, "required": ["request"]},
)])

def enqueue(mic_q: asyncio.Queue, pcm: bytes) -> None:
    if mic_q.full():
        mic_q.get_nowait()
    mic_q.put_nowait(pcm)

def trim_history(history: list) -> None:
    # Last 20 messages, and the first kept message must be a plain user turn.
    del history[:-20]
    while history and not (history[0]["role"] == "user" and isinstance(history[0]["content"], str)):
        history.pop(0)

def _self_check() -> None:
    _gate_check()
    mic_q: asyncio.Queue = asyncio.Queue(maxsize=MIC_QUEUE_MAX)
    for i in range(30):
        enqueue(mic_q, bytes([i]))
    assert mic_q.qsize() == MIC_QUEUE_MAX and mic_q.get_nowait() == bytes([5])
    history = [{"role": "assistant", "content": "x"}] * 3 + [{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}] * 12
    trim_history(history)
    assert 0 < len(history) <= 20 and history[0]["role"] == "user"

class Brain:
    def __init__(self) -> None:
        self.model = os.environ.get("CLAUDE_BRAIN_MODEL", "").strip()
        if not os.environ.get("ANTHROPIC_API_KEY") or not self.model:
            raise RuntimeError("Set ANTHROPIC_API_KEY and CLAUDE_BRAIN_MODEL in .env.")
        self.client, self.history, self.usage = Anthropic(), [], None
        self._lock = threading.Lock()

    def ask(self, request: str) -> str:
        with self._lock:
            print(f"[BRAIN CALL] {request}")
            self.history.append({"role": "user", "content": request})
            reply = "Tool loop stopped after 4 rounds."
            for _ in range(4):
                response = self.client.messages.create(
                    model=self.model, max_tokens=400, system=BRAIN_SYSTEM,
                    tools=TOOLS, messages=self.history,
                )
                self.usage = response.usage
                self.history.append({"role": "assistant", "content": _as_dicts(response.content)})
                uses = [block for block in response.content if block.type == "tool_use"]
                if not uses:
                    reply = "".join(b.text for b in response.content if b.type == "text").strip()
                    break
                results = []
                for block in uses:
                    if block.name == "get_pc_stats":
                        output = get_pc_stats()
                        print(f"[PC STATS] {output}")
                    else:
                        output = f"Unknown tool: {block.name}"
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
                self.history.append({"role": "user", "content": results})
            else:
                self.history.append({"role": "assistant", "content": reply})
            trim_history(self.history)
            print(f"[BRAIN REPLY] {reply}")
            return reply or "Brain returned no text."

async def handle_tools(session, calls, brain: Brain, cancelled: set[str]) -> None:
    responses = []
    for call in calls:
        if call.will_continue or (call.id and call.id in cancelled):
            continue
        name = call.name or ""
        try:
            if name == "consult_brain":
                result = await asyncio.to_thread(brain.ask, str((call.args or {}).get("request", "")))
            else:
                result = f"Unknown tool: {name}"
        except Exception:
            traceback.print_exc()
            result = "consult_brain failed. The raw traceback is printed above."
        if call.id and call.id in cancelled:
            print(f"[TOOL CANCELLED] {call.id}")
            continue
        responses.append(types.FunctionResponse(id=call.id, name=name, response={"result": result}))
    if not responses:
        return
    try:
        await session.send_tool_response(function_responses=responses)
    except Exception:
        traceback.print_exc()

def _finish(tasks: set, done: asyncio.Task) -> None:
    tasks.discard(done)
    err = None if done.cancelled() else done.exception()
    if err is not None:
        traceback.print_exception(err)

async def recv(session, gate: Gate, status: dict, brain: Brain, tasks: set) -> None:
    cancelled: set[str] = set()
    while True:
        async for msg in session.receive():
            cancel = msg.tool_call_cancellation
            if cancel and cancel.ids:
                cancelled.update(cancel.ids)
                print("[TOOL CANCELLED] " + ", ".join(cancel.ids))
            calls = msg.tool_call.function_calls if msg.tool_call else None
            if calls:
                task = asyncio.create_task(handle_tools(session, calls, brain, cancelled))
                tasks.add(task)
                task.add_done_callback(lambda done: _finish(tasks, done))
            content = msg.server_content
            if msg.data:
                gate.push(msg.data)
                mark(status, "SPEAKING")
            if not content:
                continue
            if content.interrupted:
                gate.clear()
                mark(status, "LISTENING")
            parts = (("YOU", content.input_transcription), ("JARVIS", content.output_transcription))
            for label, item in parts:
                if item and item.text:
                    print(f"[{label}] {item.text}")
            if content.turn_complete:
                mark(status, "LISTENING")

async def run(key: str, model: str, mic_id: int, speaker_id: int, guard: bool, brain: Brain) -> None:
    loop, tasks = asyncio.get_running_loop(), set()
    mic_q, gate, status = asyncio.Queue(maxsize=MIC_QUEUE_MAX), Gate(guard), {"now": ""}

    def on_mic(indata, frames, time_info, sd_status) -> None:
        if sd_status:
            print(f"[MIC] {sd_status}")
        if not gate.closed and not gate.drop_mic():
            loop.call_soon_threadsafe(enqueue, mic_q, indata.tobytes())

    def on_speaker(outdata, frames, time_info, sd_status) -> None:
        if sd_status:
            print(f"[SPEAKER] {sd_status}")
        outdata[:] = np.frombuffer(gate.take(frames * 2), dtype=np.int16).reshape(-1, 1)

    # v1beta is the verified socket. The default v1 route returns HTTP 404.
    client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=PERSONA,
        tools=[VOICE_TOOL],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    async with client.aio.live.connect(model=model, config=config) as session:
        print("[CONNECTED]")
        mic = speaker = None
        try:
            mic = sd.InputStream(
                device=mic_id, samplerate=MIC_RATE, channels=1, dtype="int16",
                blocksize=MIC_BLOCK, callback=on_mic,
            )
            speaker = sd.OutputStream(
                device=speaker_id, samplerate=SPEAKER_RATE, channels=1, dtype="int16",
                blocksize=SPEAKER_BLOCK, callback=on_speaker,
            )
            mic.start()
            speaker.start()
            mark(status, "LISTENING")
            await asyncio.gather(send_mic(session, mic_q), recv(session, gate, status, brain, tasks))
        finally:
            gate.closed = True
            for task in list(tasks):
                task.cancel()
            for stream in (mic, speaker):
                if stream is not None:
                    stream.stop()
                    stream.close()

def main() -> None:
    try:
        _self_check()
        key, model, mic_id, speaker_id, env_guard = load_settings()
        require_mme(mic_id, "Mic", True)
        require_mme(speaker_id, "Speaker", False)
        brain = Brain()
        guard = ask_guard(env_guard)
        mode = "Half-Duplex, echo guard ON" if guard else "Full-Duplex, barge-in ON"
        print(f"[MODE] {mode}")
        print(f"[MODEL] {model}")
        print(f"[BRAIN] {brain.model}")
        asyncio.run(run(key, model, mic_id, speaker_id, guard, brain))
    except KeyboardInterrupt:
        print("\n[STOPPED]")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
