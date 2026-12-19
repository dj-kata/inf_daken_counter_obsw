"""アプリ起動時と手動更新で共通のリソース更新処理。"""

import gzip
import json
import logging
import os
from pathlib import Path
import pickle
import pickletools
from tempfile import NamedTemporaryFile
from contextlib import contextmanager

from src.infnotebook_path import prefer_infnotebook

prefer_infnotebook()
from define import define
import resources
from resources import resource
from record import musicnamechanges_filename


def _loader(attribute):
    def load(staged):
        # Use the GUI's upstream reader on the unique .res before publishing it.
        value = resources.load_resource_serialized(staged.stem, True)
        if not isinstance(value, dict):
            raise ValueError("Expected a resource dictionary")
        return lambda: setattr(resource, attribute, value)
    return load


RESOURCE_FILES = [
    (f"{define.screenrecognition_resourcename}.res", _loader("screenrecognition")),
    (f"{define.informations_resourcename}.res", _loader("informations")),
    (f"{define.details_resourcename}.res", _loader("details")),
    (f"{define.resultothers_resourcename}.res", _loader("resultothers")),
    (f"{define.musictable_resourcename}.res", _loader("musictable")),
    (f"{define.musicselect_resourcename}.res", _loader("musicselect")),
    (f"{define.notesradar_resourcename}.res", _loader("notesradar")),
    (f"{define.unofficialdifficulty_resourcename}.res", _loader("unofficialdifficulty")),
    (f"{define.deeper_resourcename}.res", _loader("deeper")),
    (musicnamechanges_filename, None),
]


@contextmanager
def _staging_path(target, suffix=".part"):
    with NamedTemporaryFile(dir=target.parent, prefix=target.name + ".", suffix=suffix,
                            delete=False) as temp:
        path = Path(temp.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _check_references(ops, size):
    """Check memo references and frame sizes without unpickling manual downloads."""
    memo = set()
    for op, arg, pos in ops:
        if op.name == "FRAME":
            # The frame payload follows a one-byte opcode and an eight-byte length.
            if pos + 9 + arg > size:
                raise ValueError("Truncated pickle frame")
        elif op.name == "MEMOIZE":
            memo.add(len(memo))
        elif op.name in ("PUT", "BINPUT", "LONG_BINPUT"):
            memo.add(arg)
        elif op.name in ("GET", "BINGET", "LONG_BINGET") and arg not in memo:
            raise ValueError("Missing pickle memo entry")
        yield op, arg, pos


def _validate(path, filename, *, will_load=False):
    if filename == musicnamechanges_filename:
        changes = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(changes, list) or not all(
            isinstance(pair, list) and len(pair) == 2 and all(isinstance(s, str) for s in pair)
            for pair in changes
        ):
            raise ValueError("Invalid music name changes")
        return

    # Track stack depth across MARKs without executing or formatting opcodes.
    data = gzip.decompress(path.read_bytes())
    marks = []
    depth = 0
    ops = pickletools.genops(data)
    # The GUI already checks these in the real reader before replacing the file.
    if not will_load:
        ops = _check_references(ops, len(data))
    for op, arg, pos in ops:
        if op.name == "PROTO" and arg > pickle.HIGHEST_PROTOCOL:
            raise ValueError("Unsupported pickle protocol")
        before = op.stack_before
        if op.name == "MARK":
            marks.append(depth)
            depth = 0
            continue
        if pickletools.markobject in before or (op.name == "POP" and not depth and marks):
            if not marks:
                raise ValueError("Missing pickle MARK")
            depth = marks.pop()
            required = 0 if op.name == "POP" else before.index(pickletools.markobject)
        else:
            required = len(before)
        if depth < required:
            raise ValueError("Pickle stack underflow")
        depth += len(op.stack_after) - required
    if marks or depth or pos + 1 != len(data):
        raise ValueError("Invalid pickle ending")


def download_latestresource(storage, filename, stop=None, load_func=None):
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

    suffix = ".part.res" if load_func is not None else ".part"
    with _staging_path(target, suffix) as staged:
        if cancelled():
            return False
        if not storage.download_resource(filename, str(staged)):
            raise OSError("Resource download failed")
        if cancelled():
            return False
        _validate(staged, filename, will_load=load_func is not None)
        if cancelled():
            return False
        publish = load_func(staged) if load_func is not None else None
        if cancelled():
            return False
        os.replace(staged, target)
        if publish is not None:
            publish()

    with _staging_path(timestamp) as staged:
        staged.write_text(latest)
        os.replace(staged, timestamp)
    return True


def update_and_reload(storage, stop):
    for filename, load_func in RESOURCE_FILES:
        if stop.is_set():
            break
        try:
            download_latestresource(storage, filename, stop, load_func)
        except Exception:
            logging.getLogger(__name__).exception("Resource update failed: %s", filename)
