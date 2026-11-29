"""Compress over-long translated lines to fit their time slot."""

from __future__ import annotations

import json
import re
from typing import Callable

CONDENSE_PROMPT = (
    "你是日译中配音台本压缩器。把 source 译成简体中文口语，并压缩到 max_chars 个字以内。"
    "规则：保留人物、事实、语气；只删冗余修饰、语气词、重复；不得改变语义方向；"
    "不得出现任何日文假名。只输出 JSON：{\"text\":\"压缩后的中文\"}"
)


def enforce_length_budget(script, client, log: Callable[[str], None] | None = None, errors: list[str] | None = None) -> list[int]:
    """Condense lines whose unit count exceeds slot * 4.5 chars/s."""
    from backend.services.translation import (
        OpenAIError,
        complete_json_object,
        source_language_residue,
    )

    fixed: list[int] = []
    for segment in script.segments:
        if segment.keep_original:
            continue
        slot = max(0.2, float(segment.end) - float(segment.start))
        lang = (segment.target_lang or "zh").removeprefix("all_").split("-")[0]
        cjk = lang in {"zh", "ja", "yue", "ko"}
        budget = max(2, int(slot * (6.0 if cjk else 3.2)))
        text = (segment.target_text or "").strip()
        if not text:
            continue
        units = len(re.sub(r"\s+", "", text)) if cjk else len(text.split())
        if units <= budget * 1.05:
            continue
        payload = {
            "source": segment.orig_text,
            "current": text,
            "max_chars": budget,
            "source_lang": script.source_lang,
        }
        condensed = ""
        try:
            result = complete_json_object(client, CONDENSE_PROMPT, payload, temperature=0.2)
            condensed = str(result.get("text") or "").strip()
        except (OpenAIError, ValueError, IndexError, json.JSONDecodeError) as exc:
            if errors is not None:
                errors.append(f"片段 #{segment.id} 压缩失败：{exc}")
            continue
        if not condensed:
            continue
        if cjk and source_language_residue(condensed, script.source_lang) > 0.1:
            if errors is not None:
                errors.append(f"片段 #{segment.id} 压缩结果仍含源语言，跳过")
            continue
        new_units = len(re.sub(r"\s+", "", condensed)) if cjk else len(condensed.split())
        if new_units >= units or new_units > budget * 1.1:
            continue
        segment.target_text = condensed
        segment.status = "pending"
        segment.invalidate_audio()
        fixed.append(segment.id)
        if log:
            log(f"片段 #{segment.id} 译文压缩 {units}→{new_units} 字（预算 {budget}）")
    return fixed
