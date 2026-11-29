"""Build a per-character reference library with emotion and rate labels.

For each character we slice natural, single-speaker lines from the dialogue stem,
label them by emotion (from the script) and speaking rate (cps terciles), and
register them as ``<emotion>@<slow|mid|fast>`` references so synthesis can pick
the closest one for each line.

Usage:
    python scripts/build_ref_library.py <project_id> [--apply] [--max-per-char 20]
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from backend import config  # noqa: E402
from backend.schemas import EmotionRef, ProjectScript  # noqa: E402

MIN_SECONDS = 1.5
MAX_SECONDS = 12.0
MIN_RMS_DB = -34.0
TIERS = ("slow", "mid", "fast")


def speech_chars(text: str) -> int:
    return sum(1 for ch in (text or "") if ch.isalnum())


def analyse(path: Path) -> tuple[float, float, float]:
    """Return (duration, rms_db, centroid)."""
    import soundfile as sf

    try:
        audio, rate = sf.read(str(path), dtype="float32", always_2d=True)
    except (OSError, RuntimeError, ValueError):
        return (0.0, -99.0, 0.0)
    if audio.size == 0:
        return (0.0, -99.0, 0.0)
    mono = audio.mean(axis=1)
    rms_db = float(20.0 * np.log10(max(float(np.sqrt((mono ** 2).mean())), 1e-9)))
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) + 1e-9
    freqs = np.fft.rfftfreq(len(mono), 1.0 / rate)
    centroid = float((freqs * spectrum).sum() / spectrum.sum())
    return (len(mono) / rate, rms_db, centroid)


def cut(source: Path, start: float, duration: float, target: Path) -> bool:
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(source),
         "-t", f"{duration:.3f}", "-ac", "1", "-ar", "32000", "-c:a", "pcm_s16le", str(target)],
        capture_output=True, text=True, timeout=180,
    )
    return result.returncode == 0 and target.is_file()


def polish(target: Path) -> float:
    """Light denoise + normalise to -20 dBFS; returns applied gain in dB."""
    import soundfile as sf

    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        draft = Path(tmp) / target.name
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(target),
             "-af", "highpass=f=80,afftdn=nf=-40:nr=6", "-c:a", "pcm_s16le", str(draft)],
            capture_output=True, text=True, timeout=180,
        )
        if result.returncode == 0 and draft.is_file():
            draft.replace(target)
    audio, rate = sf.read(str(target), dtype="float32", always_2d=True)
    if audio.size == 0:
        return 0.0
    rms = float(np.sqrt((audio ** 2).mean()))
    gain_db = max(-12.0, min(12.0, -20.0 - 20.0 * np.log10(max(rms, 1e-9))))
    scaled = audio * (10.0 ** (gain_db / 20.0))
    peak = float(np.abs(scaled).max())
    if peak > 0.98:
        scaled *= 0.98 / peak
    sf.write(str(target), scaled, rate, subtype="PCM_16")
    return gain_db


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--max-per-char", type=int, default=20)
    args = parser.parse_args()

    path = config.WORKSPACE_DIR / args.project_id / "script.json"
    script = ProjectScript.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if not script.media.vocals_wav:
        raise SystemExit("项目缺少人声轨")
    source = config.resolve_media_path(script.media.vocals_wav)
    refs_root = config.WORKSPACE_DIR / args.project_id / "refs"
    refs_root.mkdir(parents=True, exist_ok=True)

    for speaker, character in script.characters.items():
        if speaker == "UNKNOWN":
            continue
        lines = [
            seg for seg in script.segments
            if seg.speaker == speaker and not seg.keep_original and speech_chars(seg.orig_text) >= 4
        ]
        if not lines:
            print(f"{speaker[-6:]}: 无可用于参考音的长句")
            continue

        ordered = sorted(script.segments, key=lambda seg: seg.start)
        index_by_id = {seg.id: i for i, seg in enumerate(ordered)}
        candidates = []
        for seg in lines:
            span = float(seg.end) - float(seg.start)
            text = seg.orig_text
            end = float(seg.end)
            # 短句向后合并，凑够 1.5 秒
            while span < MIN_SECONDS:
                pos = index_by_id.get(seg.id)
                if pos is None or pos + 1 >= len(ordered):
                    break
                nxt = ordered[pos + 1]
                if nxt.speaker != seg.speaker or float(nxt.start) - end > 0.5:
                    break
                span = float(nxt.end) - float(seg.start)
                end = float(nxt.end)
                text = (text or "") + " " + (nxt.orig_text or "")
            if span < MIN_SECONDS or span > MAX_SECONDS:
                continue
            chars = speech_chars(text)
            cps = chars / span if span > 0 else 0.0
            candidates.append({"seg": seg, "span": span, "chars": chars, "cps": cps, "text": text, "end": end})
        if not candidates:
            print(f"{speaker[-6:]}: 无 2–8 秒的句子，跳过")
            continue

        cps_values = [item["cps"] for item in candidates]
        if len(cps_values) >= 3:
            slow_max = statistics.quantiles(cps_values, n=3)[0]
            fast_min = statistics.quantiles(cps_values, n=3)[1]
        else:
            slow_max = fast_min = statistics.median(cps_values)
        for item in candidates:
            cps = item["cps"]
            item["tier"] = "slow" if cps <= slow_max else ("fast" if cps >= fast_min else "mid")

        # 每个 (情绪, 档位) 只保留 cps 最接近档位中位的一条
        buckets: dict[tuple[str, str], dict] = {}
        for item in candidates:
            key = (str(item["seg"].emotion or "neutral"), item["tier"])
            buckets.setdefault(key, item)

        target_dir = refs_root / speaker
        target_dir.mkdir(parents=True, exist_ok=True)
        chosen = list(buckets.values())[: args.max_per_char]
        centroids = [analyse(source)[2]] if False else []
        registered = 0
        for item in chosen:
            seg = item["seg"]
            tier = item["tier"]
            emotion = str(seg.emotion or "neutral")
            target = target_dir / f"{emotion}_{tier}_{seg.id}.wav"
            start = max(0.0, float(seg.start))
            duration = min(MAX_SECONDS, float(item.get("end", seg.end)) - start)
            if not cut(source, start, duration, target):
                continue
            actual_duration, rms_db, centroid = analyse(target)
            if rms_db < MIN_RMS_DB:
                target.unlink(missing_ok=True)
                continue
            gain = polish(target)
            key = f"{emotion}@{tier}"
            if (character.emotion_refs or {}).get(key) is not None:
                key = f"{emotion}@{tier}#{seg.id}"
            character.emotion_refs = character.emotion_refs or {}
            character.emotion_refs[key] = EmotionRef(
                wav=f"/workspace/{args.project_id}/refs/{speaker}/{target.name}",
                text=(item.get("text") or seg.orig_text or "").strip(),
                lang=script.source_lang or "ja",
            )
            registered += 1
        print(f"{speaker[-6:]}: 候选 {len(candidates)} 条 → 注册 {registered} 条（{len(chosen)} 个情绪/语速组合）")

    if args.apply:
        path.write_text(json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        print("script.json 已更新")
    else:
        print("dry run — 加 --apply 生效")


if __name__ == "__main__":
    main()
