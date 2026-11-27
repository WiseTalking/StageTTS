"""Ripple the timeline so every dub keeps its natural speed.

Instead of compressing or trimming a clip that is longer than its slot, shift the
following segments later by the overflow. Speech rate, pauses and timbre stay
untouched; only the time codes move.

Usage:
    python scripts/ripple_fit.py <project_id> [--apply] [--max-drift 8]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.schemas import ProjectScript  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--max-drift", type=float, default=8.0, help="全片允许累计后移的秒数")
    parser.add_argument("--min-gap", type=float, default=0.05)
    args = parser.parse_args()

    path = config.WORKSPACE_DIR / args.project_id / "script.json"
    script = ProjectScript.model_validate(json.loads(path.read_text(encoding="utf-8")))
    ordered = sorted(script.segments, key=lambda seg: (seg.start, seg.id))

    shift = 0.0
    changes = []
    for index, seg in enumerate(ordered):
        start = float(seg.start) + shift
        end = start + max(0.05, float(seg.end) - float(seg.start))
        duration = float(seg.actual_duration or 0.0)
        need = 0.0
        if not seg.keep_original and duration > 0:
            clip_end = start + duration
            next_start = (float(ordered[index + 1].start) + shift) if index + 1 < len(ordered) else clip_end
            # 先吃掉句间空隙，只有仍然越界才推动后续片段
            margin = 0.08
            if clip_end + margin > next_start:
                need = clip_end + margin - next_start
            if need <= args.min_gap:
                need = 0.0
        if shift + need > args.max_drift:
            print(f"累计后移将超过 {args.max_drift}s，停止在片段 #{seg.id}")
            break
        if abs(start - float(seg.start)) > 1e-6 or abs(end - float(seg.end)) > 1e-6:
            changes.append((seg.id, round(float(seg.start), 2), round(start, 2), round(need, 2)))
        seg.start = round(start, 3)
        seg.end = round(end, 3)
        shift += need

    print(f"后移片段 {len(changes)} 个，累计 {shift:.2f}s")
    for item in changes[:12]:
        print(f"  #{item[0]} 原起点 {item[1]} -> {item[2]}（为前段让出 {item[3]}s）")

    if args.apply and changes:
        path.write_text(json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        print("script.json 已更新")
    elif changes:
        print("dry run — 加 --apply 生效")


if __name__ == "__main__":
    main()
