"""Moderately shorten target lines that overflow their slot.

Only segments whose synthesized duration exceeds the slot by `--min-ratio` are
touched; each is rewritten to fit `slot * target_cps` characters, capped at
`--max-cut` of the original length so the meaning survives.

Usage:
    python scripts/shorten_overlong.py <project_id> [--apply]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.schemas import ProjectScript  # noqa: E402
from backend.services.translation import complete_json_object, create_openai_client  # noqa: E402

def speech_chars(text: str) -> int:
    """Count spoken characters (CJK letters/digits), ignoring punctuation."""
    return sum(1 for ch in (text or "") if ch.isalnum())


SYSTEM = (
    "你是中文配音台本编辑。任务：在不丢失关键信息、不改变人物语气的前提下，"
    "把每句台词压缩到给定的字数上限。保留专有名词、称呼、数字与情绪词；"
    "不要新增内容，不要解释。只输出 JSON："
    '{"items":[{"id":整数,"text":"压缩后的台词"}]}'
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--min-ratio", type=float, default=1.15)
    parser.add_argument("--max-cut", type=float, default=0.25)
    args = parser.parse_args()

    path = config.WORKSPACE_DIR / args.project_id / "script.json"
    script = ProjectScript.model_validate(json.loads(path.read_text(encoding="utf-8")))

    plan = []
    for seg in script.segments:
        if seg.keep_original or not seg.target_text.strip():
            continue
        duration = seg.actual_duration or 0.0
        slot = max(0.05, seg.end - seg.start)
        if duration <= slot * args.min_ratio:
            continue
        chars = speech_chars(seg.target_text)
        if chars < 5:
            continue
        # 只做“适量”压缩：需要的缩减幅度超过 max-cut 就放弃（那种段应走原声）
        needed_ratio = slot / max(duration, 0.05)
        goal = math.ceil(chars * needed_ratio * 1.02)
        if goal >= chars * (1.0 - args.max_cut):
            continue
        goal = max(3, goal)
        plan.append({"id": seg.id, "text": seg.target_text, "limit": goal,
                     "ratio": round(duration / slot, 2), "chars": chars})

    if not plan:
        print("没有需要减字的片段")
        return
    print(f"待压缩 {len(plan)} 段:")
    for item in plan:
        print(f"  #{item['id']:>2} 比={item['ratio']:<5} {item['chars']} 字 -> ≤{item['limit']} 字")

    client = create_openai_client()
    payload = {"items": [{"id": i["id"], "text": i["text"], "limit": i["limit"]} for i in plan]}
    result = complete_json_object(client, SYSTEM, payload, temperature=0.2)
    items = result.get("items") or []

    applied = 0
    by_id = {seg.id: seg for seg in script.segments}
    for item in items:
        try:
            seg_id = int(item.get("id"))
            text = str(item.get("text") or "").strip()
        except (TypeError, ValueError):
            continue
        seg = by_id.get(seg_id)
        limit = next((p["limit"] for p in plan if p["id"] == seg_id), None)
        if seg is None or limit is None or not text:
            continue
        if speech_chars(text) > limit * 1.15:
            print(f"  #{seg_id} 压缩结果仍超字数，跳过")
            continue
        seg.target_text = text
        seg.status = "pending"
        seg.invalidate_audio()
        applied += 1
        print(f"  #{seg_id}: {limit} 字以内 -> {text}")

    print(f"应用 {applied} 段")
    if args.apply and applied:
        path.write_text(json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        print("script.json 已更新")
    elif applied:
        print("dry run — 加 --apply 写回")


if __name__ == "__main__":
    main()
