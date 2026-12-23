"""Lab 6: copy the measured benchmark tables into COST.md, so no number is typed by hand.

    python scripts/fill_cost.py

Reads  reports/bench_laptop.md   python -m llm.benchmark | tee reports/bench_laptop.md
       reports/bench_cloud.md    written by scripts/cloud-size.sh
       reports/coldstart.txt     written by scripts/cloud-size.sh
A file that does not exist yet stays "not measured yet" in the table.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START, END = "<!-- LAB6-BENCH:START -->", "<!-- LAB6-BENCH:END -->"
HOSTED = 0.20  # USD per 1M tokens, Qwen3 4B Instruct on Fireworks, December 2026
PER_HOUR = 0.216  # USD, Azure Container Apps, 2 vCPU + 4 GiB while active


def rows(root: Path, name: str) -> list[list[str]]:
    path = root / "reports" / name
    if not path.exists():
        return []
    return [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in path.read_text().splitlines()
            if re.match(r"\|\s*\d+\s*\|", ln)]


def laptop_label(root: Path) -> str:
    env = root / "llm" / ".env"
    values = dict(ln.split("=", 1) for ln in env.read_text().splitlines() if "=" in ln) if env.exists() else {}
    hardware = {"gpu": "NVIDIA GPU", "cpu": "CPU"}.get(values.get("LLM_MODE", ""), "?")
    return f"Laptop, `{values.get('LLM_MODEL', '?')}` on {hardware}"


def block(root: Path = ROOT) -> str:
    out = [
        "| Where | Concurrency | TTFT median (s) | TTFT worst (s) | Tokens/s | $ per 1M tokens |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    laptop, cloud = rows(root, "bench_laptop.md"), rows(root, "bench_cloud.md")
    for label, data, cost in (
        (laptop_label(root) if laptop else "Laptop", laptop, "electricity only"),
        ("Cloud size, `qwen2.5:3b`, 2 vCPU / 4 GiB", cloud, None),
    ):
        for r in data or [["1 and 4", "not measured yet", "", "", ""]]:
            out.append(f"| {label} | {r[0]} | {r[1]} | {r[2]} | {r[3]} | {cost or r[4]} |" if data
                       else f"| {label} | {r[0]} | {r[1]} | | | |")
    cold = root / "reports" / "coldstart.txt"
    out += ["", f"**Cold start at the cloud size:** {cold.read_text().strip() if cold.exists() else 'not measured yet'}."]
    if cloud:
        speed = float(cloud[-1][3])
        price = PER_HOUR / (speed * 3600) * 1_000_000
        out += ["", f"**Against a hosted API:** at concurrency {cloud[-1][0]} the server makes {speed:g} tokens/s, "
                    f"so a million tokens cost ${price:.2f}. A hosted API charges ${HOSTED:.2f}, "
                    f"so my server costs {price / HOSTED:.1f} times as much."]
    return "\n".join(out)


def main() -> int:
    path = ROOT / "COST.md"
    text = path.read_text(encoding="utf-8")
    if START not in text or END not in text:
        print("COST.md has no LAB6-BENCH markers")
        return 1
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    path.write_text(f"{head}{START}\n{block()}\n{END}{tail}", encoding="utf-8")
    print(block())
    return 0


if __name__ == "__main__":
    sys.exit(main())
