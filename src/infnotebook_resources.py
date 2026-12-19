"""アプリ起動時と手動更新で共通のリソース更新処理。"""

import gzip
import json
import logging
import os
from pathlib import Path
import pickletools
from tempfile import NamedTemporaryFile
from contextlib import contextmanager

from src.infnotebook_path import prefer_infnotebook

prefer_infnotebook()
from define import define
import resources
from resources import resource
from record import musicnamechanges_filename


RESOURCE_FILES = [
    (f"{define.screenrecognition_resourcename}.res", resource.load_resource_screenrecognition),
    (f"{define.informations_resourcename}.res", resource.load_resource_informations),
    (f"{define.details_resourcename}.res", resource.load_resource_details),
    (f"{define.resultothers_resourcename}.res", resource.load_resource_resultothers),
    (f"{define.musictable_resourcename}.res", resource.load_resource_musictable),
    (f"{define.musicselect_resourcename}.res", resource.load_resource_musicselect),
    (f"{define.notesradar_resourcename}.res", resource.load_resource_notesradar),
    (f"{define.unofficialdifficulty_resourcename}.res", resource.load_resource_unofficialdifficulty),
    (f"{define.deeper_resourcename}.res", resource.load_resource_deeper),
    (musicnamechanges_filename, None),
]


@contextmanager
def _staging_path(target):
    with NamedTemporaryFile(dir=target.parent, prefix=target.name + ".", suffix=".part",
                            delete=False) as temp:
        path = Path(temp.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _validate(path, filename):
    if filename == musicnamechanges_filename:
        changes = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(changes, list) or not all(
            isinstance(pair, list) and len(pair) == 2 and all(isinstance(s, str) for s in pair)
            for pair in changes
        ):
            raise ValueError("Invalid music name changes")
        return

    # Check gzip integrity and the pickle stream through STOP without executing it.
    data = gzip.decompress(path.read_bytes())
    for _ in pickletools.genops(data):
        pass


def download_latestresource(storage, filename, stop=None):
    """本体を先に公開し、中断時には古い時刻を残して再取得できるようにする。"""
    def cancelled():
        return stop is not None and stop.is_set()

    if cancelled():
        return False
    latest = storage.get_resource_timestamp(filename)
    if cancelled():
        return False
    if latest is None:
        raise OSError("Resource timestamp unavailable")

    target = Path(resources.resources_dirname) / filename
    timestamp = Path(str(target) + ".timestamp")
    if target.is_file() and timestamp.is_file() and timestamp.read_text() == latest:
        return False

    with _staging_path(target) as staged:
        if cancelled():
            return False
        if not storage.download_resource(filename, str(staged)):
            raise OSError("Resource download failed")
        if cancelled():
            return False
        _validate(staged, filename)
        if cancelled():
            return False
        os.replace(staged, target)

    with _staging_path(timestamp) as staged:
        staged.write_text(latest)
        os.replace(staged, timestamp)
    return True


def update_and_reload(storage, stop):
    for filename, load_func in RESOURCE_FILES:
        if stop.is_set():
            break
        try:
            changed = download_latestresource(storage, filename, stop)
            if changed and load_func and not stop.is_set():
                load_func()
        except Exception:
            logging.getLogger(__name__).exception("Resource update failed: %s", filename)
