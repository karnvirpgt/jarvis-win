"""Brick 2: list Windows audio devices, record 4s, play it back, check 24 kHz."""

import traceback

import numpy as np
import sounddevice as sd
import soundfile as sf

RECORD_RATE = 16000
RECORD_SECONDS = 4
TONE_RATE = 24000
TONE_SECONDS = 0.5
TONE_HZ = 440


def flat_name(name: str) -> str:
    return " ".join(str(name).split())


def list_devices() -> tuple[int, int]:
    default_in, default_out = (int(item) for item in sd.default.device)
    print(f"sounddevice {sd.__version__} | soundfile {sf.__version__}")
    version = sd.get_portaudio_version()[1]
    print(f"PortAudio {version}")
    print(f"Windows default input ID: {default_in}")
    print(f"Windows default output ID: {default_out}")
    print()
    for dev in sd.query_devices():
        ins = int(dev["max_input_channels"])
        outs = int(dev["max_output_channels"])
        if ins < 1 and outs < 1:
            continue
        if ins and outs:
            kind = "input+output"
        elif ins:
            kind = "input"
        else:
            kind = "output"
        marks = []
        if dev["index"] == default_in and ins:
            marks.append("DEFAULT INPUT")
        if dev["index"] == default_out and outs:
            marks.append("DEFAULT OUTPUT")
        mark = f"  <<< {', '.join(marks)}" if marks else ""
        host = sd.query_hostapis(int(dev["hostapi"]))["name"]
        print(
            f"ID {int(dev['index']):>2}  {kind:<13}  {flat_name(dev['name'])}"
            f"  [{host}]{mark}"
        )
    print()
    return default_in, default_out


def ask_id(label: str, default_id: int, need_input: bool) -> int:
    raw = input(f"{label} Device ID [Enter = {default_id}]: ").strip()
    if raw == "":
        if default_id < 0:
            raise RuntimeError(f"No Windows default {label} device. Type a Device ID.")
        chosen = default_id
    else:
        chosen = int(raw)
    info = sd.query_devices(chosen)
    key = "max_input_channels" if need_input else "max_output_channels"
    if int(info[key]) < 1:
        side = "input" if need_input else "output"
        raise RuntimeError(
            f"Device {chosen} ({flat_name(info['name'])}) has no {side} channels."
        )
    print(f"Using {label} ID {chosen}: {flat_name(info['name'])}")
    return chosen


def record(device_id: int) -> np.ndarray:
    frames = RECORD_RATE * RECORD_SECONDS
    print(f"Recording {RECORD_SECONDS}s at {RECORD_RATE} Hz, mono, int16. Speak now.")
    audio = sd.rec(
        frames,
        samplerate=RECORD_RATE,
        channels=1,
        dtype="int16",
        device=device_id,
        blocking=True,
    )
    peak = int(np.max(np.abs(audio)))
    print(f"Peak volume: {peak} / 32767")
    if peak == 0:
        print("Peak is 0. Mic is muted, dead, or the wrong input device.")
    return audio


def play(audio: np.ndarray, rate: int, device_id: int) -> None:
    sd.play(audio, samplerate=rate, device=device_id, blocking=True)


def tone_check(device_id: int) -> None:
    count = int(TONE_RATE * TONE_SECONDS)
    timeline = np.arange(count, dtype=np.float64) / TONE_RATE
    tone = (np.sin(2 * np.pi * TONE_HZ * timeline) * 8000).astype(np.int16)
    print(f"Playing {TONE_SECONDS}s {TONE_HZ} Hz tone at {TONE_RATE} Hz, mono, int16.")
    try:
        play(tone.reshape(-1, 1), TONE_RATE, device_id)
    except Exception:
        print("24 kHz playback failed. Raw traceback:")
        traceback.print_exc()
        return
    print("24 kHz playback finished with no error.")


def echo_guard(device_id: int) -> str:
    name = flat_name(sd.query_devices(device_id)["name"]).lower()
    words = ("headphone", "headset", "earbud", "airpod")
    guess_headphones = any(word in name for word in words)
    hint = "y" if guess_headphones else "n"
    raw = input(f"Is this output headphones? y/n [{hint}]: ").strip().lower()
    if raw == "":
        headphones = guess_headphones
    else:
        headphones = raw in {"y", "yes"}
    # Speakers feed the mic, so the later voice loop must mute the mic while talking.
    return "false" if headphones else "true"


def main() -> None:
    default_in, default_out = list_devices()
    mic_id = ask_id("Input", default_in, True)
    speaker_id = ask_id("Output", default_out, False)
    audio = record(mic_id)
    print("Playing the recording back.")
    play(audio, RECORD_RATE, speaker_id)
    tone_check(speaker_id)
    guard = echo_guard(speaker_id)
    print()
    print("Save these lines in C:\\jarvis-win\\.env")
    print(f"MIC_DEVICE_ID={mic_id}")
    print(f"SPEAKER_DEVICE_ID={speaker_id}")
    print(f"SPEAKER_ECHO_GUARD={guard}")


if __name__ == "__main__":
    main()
