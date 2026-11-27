"""Build slow/mid/fast reference tiers with quality filtering and loudness normalisation.

Quality rules (per character):
  * candidates whose spectral centroid deviates from the character's median by
    more than `--centroid-tolerance` are dropped (shouts, whispers, laughter);
  * candidates more than `--rms-floor-drop` dB quieter than the median are dropped;
  * the remaining candidates are ranked by source speaking rate and sliced into
    slow / mid / fast clips (preferring longer, cleaner lines);
  * every clip is normalised to `--target-rms` dBFS without compression.

Usage:
    python scripts/build_rate_refs.py <project_id> [--apply]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.schemas import EmotionRef, ProjectScript  # noqa: E402

TIERS = ("slow", "mid", "fast")
MIN_SECONDS = 4.0
MAX_SECONDS = 10.0
PREFERRED_SECONDS = 8.0


def speech_chars(text: str) -> int:
    return sum(1 for ch in (text or "") if ch.isalnum())


def slice_clip(source: Path, start: float, duration: float, target: Path) -> float:
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        draft = Path(tmp) / target.name
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}",
             "-i", str(source), "-t", f"{duration:.3f}", "-ac", "1", "-ar", "32000",
             "-c:a", "pcm_s16le", str(draft)],
            check=True, capture_output=True, timeout=120,
        )
        with wave.open(str(draft), "rb") as stream:
            actual = stream.getnframes() / stream.getframerate()
        draft.replace(target)
        return actual


def denoise(target: Path, strength: float = 8.0) -> None:
    """Light stationary-noise reduction before loudness normalisation."""
    import tempfile

    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        draft = Path(tmp) / target.name
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(target),
             "-af", f"afftdn=nf=-30:nr={strength:.0f}:nt=w", "-c:a", "pcm_s16le", str(draft)],
            check=True, capture_output=True, timeout=120,
        )
        draft.replace(target)


def normalise(target: Path, target_rms: float = -20.0) -> float:
    """Bring the clip to target RMS without compression; returns applied gain."""
    import numpy as np
    import soundfile as sf

    audio, rate = sf.read(str(target), dtype="float32", always_2d=True)
    if audio.size == 0:
        return 0.0
    rms = float(np.sqrt((audio ** 2).mean()))
    if rms <= 1e-6:
        return 0.0
    gain_db = target_rms - 20.0 * np.log10(rms)
    gain_db = max(-12.0, min(12.0, gain_db))
    scaled = audio * (10.0 ** (gain_db / 20.0))
    peak = float(np.abs(scaled).max())
    if peak > 0.98:
        scaled *= 0.98 / peak
    sf.write(str(target), scaled, rate, subtype="PCM_16")
    return gain_db


def clip_metrics(source: Path, start: float, duration: float) -> dict:
    """Centroid / RMS of the candidate window, measured on the source stem."""
    import numpy as np
    import soundfile as sf

    try:
        with sf.SoundFile(str(source)) as handle:
            rate = handle.samplerate
            handle.seek(max(0, int(start * rate)))
            block = handle.read(int(duration * rate), dtype="float32", always_2d=True)
    except (OSError, ValueError, RuntimeError):
        return {}
    if block.size == 0:
        return {}
    mono = block.mean(axis=1)
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) + 1e-9
    freqs = np.fft.rfftfreq(len(mono), 1.0 / rate)
    centroid = float((freqs * spectrum).sum() / spectrum.sum())
    rms = 20.0 * float(np.log10(max(np.sqrt((mono ** 2).mean()), 1e-9)))
    return {"centroid": centroid, "rms": rms}


def clip_is_usable(path: Path, min_voiced: float = 2.0, min_rms: float = -32.0) -> bool:
    """Reject clips that are mostly silence/music bleed."""
    import numpy as np
    import soundfile as sf

    try:
        audio, rate = sf.read(str(path), dtype="float32", always_2d=True)
    except (OSError, ValueError, RuntimeError):
        return False
    if audio.size == 0:
        return False
    mono = audio.mean(axis=1)
    rms = 20.0 * float(np.log10(max(np.sqrt((mono ** 2).mean()), 1e-9)))
    frame = max(1, int(rate * 0.02))
    count = len(mono) // frame
    if count < 4:
        return False
    energies = np.sqrt(np.array([np.mean(mono[i * frame:(i + 1) * frame] ** 2) for i in range(count)]))
    threshold = max(0.002, float(energies.max()) * 0.06)
    voiced = float(np.sum(energies > threshold)) * 0.02
    return rms >= min_rms and voiced >= min_voiced


def grouped_clip(script, item, target_seconds: float = 6.0, max_seconds: float = 9.0):
    """Extend one line with following same-speaker lines so text covers the clip."""
    seg = item["seg"]
    ordered = sorted(script.segments, key=lambda x: x.start)
    index = next((i for i, x in enumerate(ordered) if x.id == seg.id), None)
    group = [seg]
    end = float(seg.end)
    if index is not None:
        for nxt in ordered[index + 1:]:
            if nxt.speaker != seg.speaker:
                break
            gap = float(nxt.start) - end
            if gap < -0.05 or gap > 0.8:
                break
            group.append(nxt)
            end = float(nxt.end)
            if end - float(seg.start) >= target_seconds:
                break
    duration = min(max_seconds, max(3.0, end - float(seg.start)))
    text = " ".join((g.orig_text or "").strip() for g in group if (g.orig_text or "").strip())
    return float(seg.start), duration, text, group


def measure_source(path, start, end):
    """Voiced/lead/tail metrics of a source window (local, dependency-free)."""
    import numpy as np
    import soundfile as sf

    with sf.SoundFile(str(path)) as handle:
        rate = handle.samplerate
        handle.seek(max(0, int(start * rate)))
        block = handle.read(int(max(0.05, end - start) * rate), dtype="float32", always_2d=True)
    if block.size == 0:
        return {}
    mono = block.mean(axis=1)
    frame = max(1, int(rate * 0.02))
    count = len(mono) // frame
    if count < 3:
        return {}
    rms = np.sqrt(np.array([np.mean(mono[i * frame:(i + 1) * frame] ** 2) for i in range(count)]))
    threshold = max(0.002, float(rms.max()) * 0.06)
    voiced = np.where(rms > threshold)[0]
    if voiced.size == 0:
        return {}
    return {
        "lead": round(float(voiced[0] * 0.02), 3),
        "tail": round(float((count - 1 - voiced[-1]) * 0.02), 3),
        "voiced": round(float(voiced.size * 0.02), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--target-rms", type=float, default=-20.0)
    parser.add_argument("--centroid-tolerance", type=float, default=0.25)
    parser.add_argument("--rms-floor-drop", type=float, default=6.0)
    args = parser.parse_args()

    path = config.WORKSPACE_DIR / args.project_id / "script.json"
    script = ProjectScript.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if not script.media.vocals_wav:
        raise SystemExit("缺少人声轨")
    source = config.resolve_media_path(script.media.vocals_wav)
    project_dir = config.WORKSPACE_DIR / script.project_id
    refs_dir = project_dir / "references"
    refs_dir.mkdir(parents=True, exist_ok=True)
    lang = (script.source_lang or "zh").strip() or "zh"
    total = float(script.media.duration or 0.0)

    for speaker, character in script.characters.items():
        if speaker == "UNKNOWN":
            continue
        scored = []
        for seg in script.segments:
            if seg.speaker != speaker or seg.keep_original:
                continue
            text = (seg.orig_text or "").strip()
            chars = speech_chars(text)
            span = float(seg.end) - float(seg.start)
            if chars < 5 or span < 0.6:
                continue
            metrics = measure_source(source, seg.start, seg.end)
            voiced = float(metrics.get("voiced") or 0.0)
            if voiced < 0.6:
                continue
            scored.append({"cps": chars / voiced, "seg": seg, "text": text, "span": span, "voiced": voiced})
        if not scored:
            print(f"{speaker[-6:]}: 没有可用样本，跳过")
            continue

        # 质量筛选：谱质心离群 & 音量过低
        for item in scored:
            item.update(clip_metrics(source, float(item["seg"].start), item["span"]))
        centroids = [i["centroid"] for i in scored if i.get("centroid")]
        rms_values = [i["rms"] for i in scored if i.get("rms")]
        keep = scored
        if len(scored) >= 3 and centroids:
            median_c = float(sorted(centroids)[len(centroids) // 2])
            median_r = float(sorted(rms_values)[len(rms_values) // 2]) if rms_values else -20.0
            keep = [
                i for i in scored
                if i.get("centroid") and abs(i["centroid"] - median_c) / median_c <= args.centroid_tolerance
                and i.get("rms") is not None and i["rms"] >= median_r - args.rms_floor_drop
            ] or scored
        dropped = len(scored) - len(keep)
        keep.sort(key=lambda i: i["cps"])
        mid = keep[len(keep) // 2]
        picks = {"slow": keep[0], "mid": mid, "fast": keep[-1]}

        for tier in TIERS:
            item = picks[tier]
            seg = item["seg"]
            start, duration, group_text, group = grouped_clip(script, item)
            start = max(0.0, start - 0.05)
            if total and start + duration > total:
                start = max(0.0, total - duration)
            target = refs_dir / f"rate_{speaker}_{tier}.wav"
            actual = slice_clip(source, start, duration, target)
            if not clip_is_usable(target):
                # 该档片段以静音/音乐为主，换同角色下一条候选
                alternatives = [i for i in keep if i is not item]
                replaced = False
                for alt in alternatives:
                    a_duration = min(MAX_SECONDS, max(MIN_SECONDS, PREFERRED_SECONDS, alt["span"]))
                    a_start = max(0.0, float(alt["seg"].start) - 0.05)
                    if total and a_start + a_duration > total:
                        a_start = max(0.0, total - a_duration)
                    slice_clip(source, a_start, a_duration, target)
                    if clip_is_usable(target):
                        item = alt
                        seg = alt["seg"]
                        start, duration, actual = a_start, a_duration, a_duration
                        replaced = True
                        break
                if not replaced:
                    print(f"{speaker[-6:]} {tier}: 无可用片段，跳过该档")
                    continue
            try:
                denoise(target, 8.0)
            except (subprocess.SubprocessError, OSError):
                pass
            gain = normalise(target, args.target_rms)
            character.emotion_refs = character.emotion_refs or {}
            character.emotion_refs[f"neutral@{tier}"] = EmotionRef(
                wav=f"/workspace/{script.project_id}/references/{target.name}",
                text=group_text or item["text"],
                lang=lang,
            )
            print(
                f"{speaker[-6:]} {tier:>4}: 段 #{seg.id} {item['cps']:.1f} 字/秒 "
                f"质心 {item.get('centroid', 0):.0f}Hz -> {actual:.1f}s 增益 {gain:+.1f}dB"
            )
        if dropped:
            print(f"{speaker[-6:]}: 筛除 {dropped} 条异常样本")

    if args.apply:
        path.write_text(json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        print("script.json 已更新")
    else:
        print("dry run — 加 --apply 生效")


if __name__ == "__main__":
    main()
