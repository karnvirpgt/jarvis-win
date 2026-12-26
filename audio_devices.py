"""MME microphone and speaker choice for the Brick 8 tray.

PortAudio lists the same Windows endpoint once per host API. WASAPI on this
PC rejects 16 kHz capture and 24 kHz playback, so only host APIs whose names
contain "MME" are usable. Device numbers also move when Windows reorders
endpoints, so the saved choice is the device name.

Do not call sounddevice._terminate() from here. A voice stream may be open.
"""
import json
import os
import threading
import traceback
from pathlib import Path

import sounddevice as sd


def _clean(name):
    return " ".join(str(name).split())


def _mme_hostapi_indexes():
    indexes = []
    for index, api in enumerate(sd.query_hostapis()):
        if "MME" in str(api.get("name", "")).upper():
            indexes.append(index)
    return indexes


def list_mme_devices(kind):
    """Return MME devices that can capture or play.

    kind is "input" or "output". Each item is {"id": int, "name": str}.
    Microsoft Sound Mapper is left out when any other MME device of that
    kind exists. It is returned only when it is the only MME device.
    """
    if kind not in ("input", "output"):
        raise ValueError(f"kind must be 'input' or 'output', not {kind!r}")
    channel_key = "max_input_channels" if kind == "input" else "max_output_channels"
    mme = set(_mme_hostapi_indexes())
    found = []
    for info in sd.query_devices():
        if int(info["hostapi"]) not in mme:
            continue
        if int(info[channel_key]) < 1:
            continue
        found.append({
            "id": int(info["index"]),
            "name": _clean(info["name"]),
        })
    real = [
        device for device in found
        if not device["name"].lower().startswith("microsoft sound mapper")
    ]
    if real:
        return real
    return found


def load_audio_config(path):
    """Read mic_name and speaker_name. A missing file yields empty names."""
    path = Path(path)
    empty = {"mic_name": "", "speaker_name": ""}
    if not path.is_file():
        return dict(empty)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        traceback.print_exc()
        print(f"[AUDIO] Ignoring malformed {path}")
        return dict(empty)
    if not isinstance(data, dict):
        print(f"[AUDIO] Ignoring malformed {path}")
        return dict(empty)
    loaded = dict(empty)
    for key in empty:
        value = data.get(key, "")
        if isinstance(value, str):
            loaded[key] = _clean(value)
    return loaded


def save_audio_config(path, mic_name, speaker_name):
    """Atomically replace path with the two device names."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "mic_name": _clean(mic_name),
        "speaker_name": _clean(speaker_name),
    }
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _default_device_id(kind):
    try:
        default = sd.default.device
        return int(default[0 if kind == "input" else 1])
    except Exception:
        traceback.print_exc()
        return -1


def _find_name(devices, saved_name):
    cleaned = _clean(saved_name)
    if not cleaned:
        return None
    for device in devices:
        if device["name"] == cleaned:
            return device
    return None


def _find_id(devices, raw):
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        device_id = int(text)
    except ValueError:
        return None
    for device in devices:
        if device["id"] == device_id:
            return device
    return None


def _choose(devices, saved_name, env_key, kind):
    saved = _find_name(devices, saved_name)
    if saved is not None:
        return saved
    from_env = _find_id(devices, os.environ.get(env_key))
    if from_env is not None:
        return from_env
    default_id = _default_device_id(kind)
    for device in devices:
        if device["id"] == default_id:
            return device
    return devices[0]


def resolve_devices(config_path):
    """Pick (mic_id, mic_name, speaker_id, speaker_name).

    A saved MME name wins. Otherwise a valid MME id from MIC_DEVICE_ID or
    SPEAKER_DEVICE_ID wins. Otherwise the Windows default is used when that
    default is itself an MME device. If the default is not MME, the first
    MME device in PortAudio's list is used.
    """
    inputs = list_mme_devices("input")
    outputs = list_mme_devices("output")
    if not inputs:
        raise RuntimeError(
            "No MME microphone is available. "
            "J.A.R.V.I.S. uses MME only, because WASAPI rejects 16 kHz and 24 kHz."
        )
    if not outputs:
        raise RuntimeError(
            "No MME speaker is available. "
            "J.A.R.V.I.S. uses MME only, because WASAPI rejects 16 kHz and 24 kHz."
        )
    saved = load_audio_config(config_path)
    mic = _choose(inputs, saved.get("mic_name", ""), "MIC_DEVICE_ID", "input")
    speaker = _choose(outputs, saved.get("speaker_name", ""), "SPEAKER_DEVICE_ID", "output")
    return (mic["id"], mic["name"], speaker["id"], speaker["name"])


def _open_stream(kind, device_id, callback):
    """Open one MME stream. The caller starts it."""
    if kind == "input":
        return sd.InputStream(
            device=device_id,
            samplerate=16000,
            channels=1,
            dtype="int16",
            blocksize=1600,
            callback=callback,
        )
    if kind == "output":
        return sd.OutputStream(
            device=device_id,
            samplerate=24000,
            channels=1,
            dtype="int16",
            blocksize=2400,
            callback=callback,
        )
    raise ValueError(f"kind must be 'input' or 'output', not {kind!r}")


class AudioRouter:
    """One live mic stream and one live speaker stream.

    Switching a device stops only that stream. The Gemini WebSocket stays
    open, and the same speaker callback keeps reading the gate buffer.
    """

    def __init__(self, mic_id, speaker_id, on_mic, on_speaker, stream_factory=None):
        self.mic_id = mic_id
        self.speaker_id = speaker_id
        self._on_mic = on_mic
        self._on_speaker = on_speaker
        self._factory = stream_factory or _open_stream
        self._lock = threading.Lock()
        self._input = None
        self._output = None
        self._closed = False

    def start(self):
        with self._lock:
            if self._closed:
                return
            if self._input is None:
                self._input = self._factory("input", self.mic_id, self._on_mic)
                self._input.start()
            if self._output is None:
                self._output = self._factory("output", self.speaker_id, self._on_speaker)
                self._output.start()

    def switch_mic(self, new_mic_id):
        self._exchange("input", new_mic_id)

    def switch_speaker(self, new_speaker_id):
        self._exchange("output", new_speaker_id)

    def close(self):
        with self._lock:
            self._closed = True
            self._shutdown(self._input)
            self._shutdown(self._output)
            self._input = None
            self._output = None

    def _exchange(self, kind, new_id):
        with self._lock:
            if self._closed:
                return
            if kind == "input":
                old_id, old_stream, callback = self.mic_id, self._input, self._on_mic
            else:
                old_id, old_stream, callback = self.speaker_id, self._output, self._on_speaker
            self._shutdown(old_stream)
            self._set_stream(kind, None)
            stream = None
            try:
                stream = self._factory(kind, new_id, callback)
                stream.start()
            except Exception:
                traceback.print_exc()
                if stream is not None:
                    self._shutdown(stream)
                self._restore(kind, old_id, callback)
                return
            self._set_stream(kind, stream)
            if kind == "input":
                self.mic_id = new_id
            else:
                self.speaker_id = new_id

    def _restore(self, kind, old_id, callback):
        stream = None
        try:
            stream = self._factory(kind, old_id, callback)
            stream.start()
        except Exception:
            traceback.print_exc()
            if stream is not None:
                self._shutdown(stream)
            return
        self._set_stream(kind, stream)
        if kind == "input":
            self.mic_id = old_id
        else:
            self.speaker_id = old_id

    def _set_stream(self, kind, stream):
        if kind == "input":
            self._input = stream
        else:
            self._output = stream

    def _shutdown(self, stream):
        if stream is None:
            return
        try:
            stream.stop()
        except Exception:
            traceback.print_exc()
        try:
            stream.close()
        except Exception:
            traceback.print_exc()
