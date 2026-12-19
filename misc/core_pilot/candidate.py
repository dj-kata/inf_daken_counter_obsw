"""Explicit candidate entry point. Never falls back to the installed package."""
import argparse
import asyncio
import inspect
import os
from pathlib import Path
import subprocess
import sys


def git(root, *args):
    return subprocess.check_output(["git", "-C", root, *args])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["spout", "ws", "switch"])
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--app", required=True, help="application source revision before HTTP patch")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions required, remove -O")
    src = args.core.resolve() / "src"
    if (git(args.core, "rev-parse", "HEAD").decode().strip() != args.sha
            or git(args.core, "status", "--porcelain", "--ignored", "--", "src")
            or Path(os.environ.get("PYTHONPATH", "").split(os.pathsep)[0]).resolve() != src):
        parser.error("expected clean candidate src first on PYTHONPATH and exact HEAD")
    if git(args.repo, "rev-parse", args.app).decode().strip() != args.app:
        parser.error("provide full application revision")
    for name in ("src/websocket_server.py", "src/spout_capture.py", "notes_counter.pyw",
                 "src/result_database.py"):
        if git(args.repo, "show", f"{args.app}:{name}") != Path(name).read_bytes().replace(b"\r\n", b"\n"):
            parser.error(f"application revision mismatch: {name}")

    import stream_helper_core
    from src import websocket_server
    print("application", args.app, websocket_server.__file__)
    print("candidate", args.sha, stream_helper_core.__file__)
    if Path(stream_helper_core.__file__).resolve().parent != src / "stream_helper_core":
        parser.error("unexpected core import path")
    if Path(websocket_server.__file__).resolve() != Path("src/websocket_server.py").resolve():
        parser.error("unexpected application import path")
    if args.mode == "spout":
        from stream_helper_core.spout import SpoutReceiver
        if "rgb_converter" not in inspect.signature(SpoutReceiver).parameters:
            parser.error("candidate lacks SpoutReceiver(rgb_converter=...)")
        from .candidate_rgb import run
        run()
    else:
        try:
            from stream_helper_core.state_publisher import StatePublisher
        except ImportError as exc:
            parser.error(f"candidate lacks StatePublisher: {exc}")
        if not all(hasattr(StatePublisher, name) for name in ("attach", "detach", "replay", "aclose", "publish")):
            parser.error("incomplete StatePublisher API")
        from .candidate_ws import run
        asyncio.run(run(args.mode))


if __name__ == "__main__":
    main()
