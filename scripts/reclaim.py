"""Kill duplicate backends and orphaned TTS workers before restarting services.

Usage:
    python scripts/reclaim.py            # 只报告
    python scripts/reclaim.py --apply    # 执行清理
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.task_runner import (  # noqa: E402
    _port_in_use,
    _reclaim_duplicate_backends,
    _reclaim_orphan_tts_on_port,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="真正结束进程")
    args = parser.parse_args()

    tts_ports = (9880, 9881)
    print("TTS 端口占用情况:")
    for port in tts_ports:
        print(f"  {port}: {'占用' if _port_in_use(port) else '空闲'}")

    if not args.apply:
        print("\n报告模式。加 --apply 才会清理：重复后端 + 占用 TTS 端口的残留 worker。")
        return

    killed = _reclaim_duplicate_backends(8000)
    print(f"\n重复后端: {killed or '无'}")

    reclaimed = []
    for port in tts_ports:
        if _reclaim_orphan_tts_on_port("127.0.0.1", port):
            reclaimed.append(port)
    print(f"回收 TTS 端口: {reclaimed or '无'}")


if __name__ == "__main__":
    main()
