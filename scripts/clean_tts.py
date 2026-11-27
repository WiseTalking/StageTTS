"""Batch-clean existing TTS clips (inter-word hiss) after the fact."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.services.tts_client import apply_voice_cleanup  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    tts_dir = config.WORKSPACE_DIR / args.project_id / "tts"
    clips = sorted(tts_dir.glob("seg_*.wav"))
    if not clips:
        raise SystemExit(f"没有找到配音文件：{tts_dir}")
    cleaned = 0
    for clip in clips:
        if args.dry_run:
            print("would clean", clip.name)
            continue
        if apply_voice_cleanup(clip):
            cleaned += 1
    print(f"已清理 {cleaned}/{len(clips)} 个片段")


if __name__ == "__main__":
    main()
