"""Download free Live2D models from a GitHub collection with proxy fallback."""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "hacxy/l2d-models"
PROXIES = (
    "https://gh-proxy.com/{url}",
    "https://ghproxy.net/{url}",
    "{url}",
)


def get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "stagetts"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch(url: str, target: Path) -> bool:
    for template in PROXIES:
        raw = template.format(url=url)
        try:
            request = urllib.request.Request(raw, headers={"User-Agent": "stagetts"})
            with urllib.request.urlopen(request, timeout=180) as response:
                data = response.read()
            if not data:
                continue
            target.write_bytes(data)
            return True
        except Exception:
            continue
    return False


def main() -> None:
    names = sys.argv[1:]
    if not names:
        raise SystemExit("usage: download_models.py <ModelDirName> [...]")

    info = get_json(f"https://api.github.com/repos/{REPO}")
    branch = info["default_branch"]
    tree = get_json(f"https://api.github.com/repos/{REPO}/git/trees/{branch}?recursive=1")
    paths = [t["path"] for t in tree["tree"] if t["type"] == "blob"]

    root = Path(__file__).resolve().parent.parent / "assets" / "models"
    for name in names:
        prefix = f"models/{name}/"
        files = [p for p in paths if p.startswith(prefix)]
        if not files:
            print(f"{name}: 仓库里没有这个模型")
            continue
        dest = root / name.lower()
        dest.mkdir(parents=True, exist_ok=True)
        ok = 0
        failed: list[str] = []
        for path in files:
            rel = path[len(prefix):]
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://raw.githubusercontent.com/{REPO}/{branch}/" + urllib.parse.quote(path)
            if fetch(url, target):
                ok += 1
            else:
                failed.append(rel)
        total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file()) / 1024 / 1024
        entry = next(dest.glob("*.model3.json"), None)
        print(f"{name}: {ok}/{len(files)} 文件, {total:.1f} MB, 入口 {'有' if entry else '缺'}")
        if failed:
            print("  失败:", failed[:5])


if __name__ == "__main__":
    main()
