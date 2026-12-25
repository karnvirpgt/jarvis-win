"""Brick 1: terminal chat with Claude and one live, read-only PC stats tool."""

import os
import subprocess
import sys
import traceback

import psutil
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

SYSTEM = (
    "You are J.A.R.V.I.S., a sharp technical partner on this Windows PC. "
    "Speak concise Roman Punjabi or Hinglish mixed with English technical terms. "
    "Every reply is 1 to 3 sentences, short enough to say aloud. "
    "You are not a yes-man. Inspect the request. If it is risky, destructive, "
    "or inefficient, push back firmly and give one safer alternative. "
    "When the user asks about this PC's CPU, RAM, GPU temperature, or VRAM, "
    "call get_pc_stats. Never invent hardware numbers."
)

TOOLS = [
    {
        "name": "get_pc_stats",
        "description": (
            "Read-only. Live CPU percent, RAM used/total GB, NVIDIA GPU "
            "temperature in C, and VRAM used/total GB from this PC."
        ),
        "input_schema": {"type": "object", "properties": {}},
    }
]


def get_pc_stats() -> str:
    """Query live CPU, RAM, and NVIDIA GPU stats. Prints the raw traceback on failure."""
    try:
        cpu = psutil.cpu_percent(interval=0.4)
        memory = psutil.virtual_memory()
        used_gb = memory.used / (1024**3)
        total_gb = memory.total / (1024**3)
        completed = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        gpu_bits = []
        for line in completed.stdout.splitlines():
            if not line.strip():
                continue
            name, temp, used_mib, total_mib = [part.strip() for part in line.split(",")]
            gpu_bits.append(
                f"{name} {temp} C, VRAM {float(used_mib) / 1024:.1f}/{float(total_mib) / 1024:.1f} GB"
            )
        if not gpu_bits:
            raise RuntimeError(f"nvidia-smi returned no rows: {completed.stdout!r}")
        return (
            f"CPU {cpu:.0f}%. RAM {used_gb:.1f}/{total_gb:.1f} GB. "
            + "; ".join(gpu_bits)
            + "."
        )
    except Exception:
        traceback.print_exc()
        return "get_pc_stats failed. The raw traceback is printed above."


def _as_dicts(content) -> list[dict]:
    blocks = []
    for block in content:
        if block.type == "text":
            blocks.append({"type": "text", "text": block.text})
        elif block.type == "tool_use":
            blocks.append(
                {
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                }
            )
        else:
            blocks.append(block.model_dump(exclude_none=True))
    return blocks


def main() -> None:
    model = os.environ.get("CLAUDE_BRAIN_MODEL", "").strip()
    if not os.environ.get("ANTHROPIC_API_KEY") or not model:
        print("Missing ANTHROPIC_API_KEY or CLAUDE_BRAIN_MODEL in .env")
        sys.exit(1)
    client = Anthropic()
    messages: list[dict] = []
    print(f"J.A.R.V.I.S. Brick 1 ({model}). Type exit to quit.")
    while True:
        try:
            user_text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if user_text.lower() in {"exit", "quit"}:
            break
        if not user_text:
            continue
        messages.append({"role": "user", "content": user_text})
        for _ in range(4):
            response = client.messages.create(
                model=model,
                max_tokens=400,
                system=SYSTEM,
                tools=TOOLS,
                messages=messages,
            )
            messages.append({"role": "assistant", "content": _as_dicts(response.content)})
            tool_uses = [block for block in response.content if block.type == "tool_use"]
            if not tool_uses:
                spoken = "".join(block.text for block in response.content if block.type == "text")
                print(f"J.A.R.V.I.S.: {spoken}")
                break
            results = []
            for block in tool_uses:
                if block.name == "get_pc_stats":
                    output = get_pc_stats()
                else:
                    output = f"Unknown tool: {block.name}"
                print(output)
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": output}
                )
            messages.append({"role": "user", "content": results})
        else:
            print("J.A.R.V.I.S.: Tool loop stopped after 4 rounds.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
