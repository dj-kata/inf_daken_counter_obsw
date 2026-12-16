"""GUIを起動せずに infnotebook/resources を更新する。"""

import os
from pathlib import Path
import sys


class ResourceCheck:
    """上流の更新関数が同じFalseを返す「最新」と「取得失敗」を区別する。"""

    def __init__(self, storage):
        self.storage = storage
        self.failed = False

    def get_resource_timestamp(self, filename):
        timestamp = self.storage.get_resource_timestamp(filename)
        self.failed = timestamp is None
        return timestamp

    def download_resource(self, filename, path):
        try:
            success = self.storage.download_resource(filename, path)
        except Exception:
            # Falseを返して上流の更新関数に元ファイルを復元させる。
            success = False
        self.failed = not success
        return success


def update_resources(storage, files, download):
    updated = failed = 0
    for filename, _ in files:
        check = ResourceCheck(storage)
        try:
            changed = download(check, filename)
        except Exception as exc:
            print(f"[失敗] {filename} ({type(exc).__name__})", flush=True)
            failed += 1
            continue
        if check.failed:
            print(f"[失敗] {filename}", flush=True)
            failed += 1
        elif changed:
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
