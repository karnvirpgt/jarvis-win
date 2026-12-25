"""Brick 3: Gemini Live voice. Mic 16 kHz, speaker 24 kHz, MME device IDs."""
import asyncio
import os
import sys
import threading
import time
import traceback
import numpy as np
import sounddevice as sd
from dotenv import load_dotenv
from google import genai
from google.genai import types
MIC_RATE, SPEAKER_RATE = 16000, 24000
MIC_BLOCK, SPEAKER_BLOCK = 1600, 2400
COOLDOWN_S = 0.35
PROMPT = (
    "Audio Mode: [Enter] Speakers / Half-Duplex (Echo Guard ON) | "
    "[H] Headphones / Full-Duplex (Barge-In ON): "
)
PERSONA = (
    "You are J.A.R.V.I.S., a sharp friendly technical partner on this Windows PC. "
    "Speak natural crisp Roman Punjabi and Hinglish mixed with English technical terms. "
    "One or two short sentences only. Be protective and direct."
)
class Gate:
    """Drop mic audio while speaker output is queued, then for 350 ms."""
    def __init__(self, enabled: bool) -> None:
        self.enabled, self.closed = enabled, False
        self._lock, self._buf = threading.Lock(), bytearray()
        self._playing, self._cool = False, 0.0
    def push(self, data: bytes) -> None:
        with self._lock:
            self._buf.extend(data)
            self._playing = True
    def _stop(self) -> None:
        if self._playing:
            self._playing, self._cool = False, time.monotonic() + COOLDOWN_S
    def clear(self) -> None:
        with self._lock:
            self._buf.clear()
            self._stop()
    def take(self, n_bytes: int) -> bytes:
        with self._lock:
            have = len(self._buf)
            if have >= n_bytes:
                out = bytes(self._buf[:n_bytes])
                del self._buf[:n_bytes]
            else:
                out = bytes(self._buf) + bytes(n_bytes - have)
                self._buf.clear()
            if self._buf:
                self._playing = True
            else:
                self._stop()
            return out
    def drop_mic(self) -> bool:
        if not self.enabled:
            return False
        with self._lock:
            return self._playing or time.monotonic() < self._cool
def _self_check() -> None:
    gate = Gate(True)
    gate.push(b"\x01\x00" * 4)
    assert gate.take(4) and gate.drop_mic() and gate._playing
    assert len(gate.take(8)) == 8 and gate.drop_mic() and not gate._playing
    assert not Gate(False).drop_mic()
def load_settings() -> tuple[str, str, int, int, bool]:
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
    key, model = os.environ["GEMINI_API_KEY"].strip(), os.environ["GEMINI_VOICE_MODEL"].strip()
    mic_id = int(os.environ["MIC_DEVICE_ID"])
    speaker_id = int(os.environ["SPEAKER_DEVICE_ID"])
    flag = os.environ.get("SPEAKER_ECHO_GUARD", "true").strip().lower()
    if not key or not model:
        raise RuntimeError("Set GEMINI_API_KEY and GEMINI_VOICE_MODEL in .env.")
    return key, model, mic_id, speaker_id, flag in {"1", "true", "yes", "on"}
def require_mme(device_id: int, role: str, need_input: bool) -> None:
    info = sd.query_devices(device_id)
    host = sd.query_hostapis(int(info["hostapi"]))["name"]
    channel_key = "max_input_channels" if need_input else "max_output_channels"
    if int(info[channel_key]) < 1:
        raise RuntimeError(f"{role} device {device_id} has no channels.")
    if "WASAPI" in host.upper():
        raise RuntimeError(f"{role} {device_id} is {host}. WASAPI rejects 16/24 kHz here.")
    print(f"{role} ID {device_id}: {' '.join(str(info['name']).split())} [{host}]")
def ask_guard(env_guard: bool) -> bool:
    raw = input(PROMPT).strip().lower()
    if raw == "h":
        return False
    if raw == "":
        return env_guard
    print(f"Unknown choice {raw!r}. Keeping .env echo guard {str(env_guard).lower()}.")
    return env_guard
def mark(status: dict, name: str) -> None:
    if status["now"] != name:
        status["now"] = name
        print(f"[{name}]")
async def send_mic(session, mic_q: asyncio.Queue) -> None:
    while True:
        pcm = await mic_q.get()
        await session.send_realtime_input(
            audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000")
        )
async def recv(session, gate: Gate, status: dict) -> None:
    while True:
        async for msg in session.receive():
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
async def run(key: str, model: str, mic_id: int, speaker_id: int, guard: bool) -> None:
    loop, mic_q, gate, status = asyncio.get_running_loop(), asyncio.Queue(), Gate(guard), {"now": ""}
    def on_mic(indata, frames, time_info, sd_status) -> None:
        if sd_status:
            print(f"[MIC] {sd_status}")
        if not gate.closed and not gate.drop_mic():
            loop.call_soon_threadsafe(mic_q.put_nowait, indata.tobytes())
    def on_speaker(outdata, frames, time_info, sd_status) -> None:
        if sd_status:
            print(f"[SPEAKER] {sd_status}")
        outdata[:] = np.frombuffer(gate.take(frames * 2), dtype=np.int16).reshape(-1, 1)
    # v1beta is the verified socket. The default v1 route returns HTTP 404.
    client = genai.Client(api_key=key, http_options=types.HttpOptions(api_version="v1beta"))
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=PERSONA,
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
            await asyncio.gather(send_mic(session, mic_q), recv(session, gate, status))
        finally:
            gate.closed = True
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
        guard = ask_guard(env_guard)
        label = "Half-Duplex, echo guard ON" if guard else "Full-Duplex, barge-in ON"
        print(f"[MODE] {label}")
        print(f"[MODEL] {model}")
        asyncio.run(run(key, model, mic_id, speaker_id, guard))
    except KeyboardInterrupt:
        print("\n[STOPPED]")
if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
