"""GUIを起動せずに infnotebook のリソース を更新する。"""

import os
from pathlib import Path
import sys


def update_resources(storage, files, download):
    updated = failed = 0
    for filename, _ in files:
        try:
            changed = download(storage, filename)
        except Exception as exc:
            print(f"[失敗] {filename} ({type(exc).__name__})", flush=True)
            failed += 1
            continue
        if changed:
            print(f"[更新] {filename}", flush=True)
            updated += 1
        else:
            print(f"[最新] {filename}", flush=True)
    print(f"更新 {updated} 件 / 最新 {len(files) - updated - failed} 件 / 失敗 {failed} 件")
    return int(failed > 0)


def main():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path.insert(0, str(root))
    from src.storage import StorageAccessor
    from src.infnotebook_resources import RESOURCE_FILES, download_latestresource

    return update_resources(StorageAccessor(), RESOURCE_FILES, download_latestresource)


if __name__ == "__main__":
    sys.exit(main())
