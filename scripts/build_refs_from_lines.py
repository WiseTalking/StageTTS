"""Build one reference per character by concatenating that character's lines.

For material cut into very short turns (sub-second anime lines) no single line can
serve as a 3-10s reference. This script slices the character's longest lines from
the dialogue stem, joins them with small gaps, normalises loudness, and registers
the result as `neutral@mid` (used when no slow/fast tier exists).

Usage:
    python scripts/build_refs_from_lines.py <project_id> [--apply]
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

MIN_SECONDS = 3.0
TARGET_SECONDS = 4.5
MAX_SECONDS = 6.0
MAX_LINE_SECONDS = 6.5
GAP_SECONDS = 0.12


def speech_chars(text: str) -> int:
    return sum(1 for ch in (text or "") if ch.isalnum())


def extract(source: Path, start: float, duration: float, target: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}",
         "-i", str(source), "-t", f"{duration:.3f}", "-ac", "1", "-ar", "32000",
         "-c:a", "pcm_s16le", str(target)],
        check=True, capture_output=True, timeout=120,
    )


def concat(parts: list[Path], target: Path) -> float:
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        draft = Path(tmp) / target.name
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-ac", "1", "-ar", "32000", "-c:a", "pcm_s16le", str(draft)],
            check=True, capture_output=True, timeout=180,
        )
        with wave.open(str(draft), "rb") as stream:
            duration = stream.getnframes() / stream.getframerate()
        draft.replace(target)
        return duration


def denoise(target: Path, strength: float = 12.0) -> None:
    """Reduce stationary noise before lifting a quiet reference."""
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
    import numpy as np
    import soundfile as sf

    audio, rate = sf.read(str(target), dtype="float32", always_2d=True)
    if audio.size == 0:
        return 0.0
    rms = float(np.sqrt((audio ** 2).mean()))
    if rms <= 1e-6:
        return 0.0
    gain_db = max(-12.0, min(12.0, target_rms - 20.0 * np.log10(rms)))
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
    args = parser.parse_args()

    path = config.WORKSPACE_DIR / args.project_id / "script.json"
    script = ProjectScript.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if not script.media.vocals_wav:
        raise SystemExit("缺少人声轨")
    source = config.resolve_media_path(script.media.vocals_wav)
    refs_dir = config.WORKSPACE_DIR / script.project_id / "references"
    refs_dir.mkdir(parents=True, exist_ok=True)
    lang = (script.source_lang or "zh").strip() or "zh"
    total = float(script.media.duration or 0.0)

    for speaker, character in script.characters.items():
        if speaker == "UNKNOWN":
            continue
        lines = [
            seg for seg in script.segments
            if seg.speaker == speaker and speech_chars(seg.orig_text) >= 2
        ]
        if not lines:
            print(f"{speaker[-6:]}: 没有台词，跳过")
            continue
        lines.sort(key=lambda seg: (seg.end - seg.start), reverse=True)
        chosen, total_span = [], 0.0
        with tempfile.TemporaryDirectory(dir=refs_dir) as tmp:
            tmp_dir = Path(tmp)
            parts: list[Path] = []
            for seg in lines:
                span = float(seg.end) - float(seg.start)
                if span < 0.15 or span > MAX_LINE_SECONDS:
                    continue
                piece = tmp_dir / f"p{seg.id}.wav"
                try:
                    extract(source, float(seg.start), span, piece)
                except (subprocess.SubprocessError, OSError):
                    continue
                parts.append(piece)
                chosen.append(seg)
                total_span += span + GAP_SECONDS
                if total_span >= TARGET_SECONDS:
                    break
            quiet = False
            if parts:
                import soundfile as _sf
                probe, _sr = _sf.read(str(parts[0]), dtype="float32", always_2d=True)
                pre_rms = 20.0 * float(__import__("numpy").log10(max(float((probe ** 2).mean()) ** 0.5, 1e-9)))
                if pre_rms < -30.0:
                    quiet = True
            if not parts or total_span < MIN_SECONDS:
                print(f"{speaker[-6:]}: 台词总时长不足 {total_span:.1f}s，跳过")
                continue
            target = refs_dir / f"lines_ref_{speaker}.wav"
            duration = concat(parts, target)
            try:
                denoise(target, 12.0 if quiet else 8.0)
                print(f"{speaker[-6:]}: 参考音已降噪{'（过轻，强度 12）' if quiet else '（强度 8）'}")
            except (subprocess.SubprocessError, OSError):
                pass
            gain = normalise(target)
            if duration > MAX_SECONDS:
                trimmed = refs_dir / f"lines_ref_{speaker}_tmp.wav"
                extract(target, 0.0, MAX_SECONDS, trimmed)
                trimmed.replace(target)
                duration = MAX_SECONDS
        if gain > 14.0:
            print(f"{speaker[-6:]}: 需要 {gain:+.1f}dB 增益才能达标，判定过轻，跳过")
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        text = " ".join((seg.orig_text or "").strip() for seg in chosen)
        character.emotion_refs = character.emotion_refs or {}
        character.emotion_refs["neutral@mid"] = EmotionRef(
            wav=f"/workspace/{script.project_id}/references/{target.name}",
            text=text,
            lang=lang,
        )
        print(f"{speaker[-6:]}: {len(chosen)} 句拼接 -> {duration:.1f}s 参考音，增益 {gain:+.1f}dB")

    if args.apply:
        # 建好参考音后，把此前因缺参考音而回退原声的段恢复为待配音
        restored = 0
        for seg in script.segments:
            if seg.keep_original and (script.characters.get(seg.speaker, {}).emotion_refs if hasattr(script.characters.get(seg.speaker), 'emotion_refs') else None):
                seg.keep_original = False
                seg.status = "pending"
                restored += 1
        path.write_text(json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"恢复配音的段: {restored}")
        print("script.json 已更新")
    else:
        print("dry run — 加 --apply 生效")


if __name__ == "__main__":
    main()
