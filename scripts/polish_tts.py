"""Batch-polish existing TTS clips (de-ess + limiter)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config  # noqa: E402
from backend.services.tts_client import apply_vocal_polish  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id")
    args = parser.parse_args()
    tts_dir = config.WORKSPACE_DIR / args.project_id / "tts"
    clips = sorted(tts_dir.glob("seg_*.wav"))
    if not clips:
        raise SystemExit(f"没有配音文件：{tts_dir}")
    done = sum(1 for clip in clips if apply_vocal_polish(clip))
    print(f"已处理 {done}/{len(clips)} 个片段")


if __name__ == "__main__":
    main()
