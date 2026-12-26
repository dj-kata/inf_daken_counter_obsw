"""Prepare only reviewed, public distribution inputs in a clean CI checkout."""
from pathlib import Path
import subprocess
import sys

UPSTREAM = "f43158edfb65006c976ed7785cfa7b066c3ffcf4"
MODULES = (
    "appdata.py", "bpim2.py", "capture.py", "define.py", "infnotebook.py",
    "recog.py", "record.py", "resources.py", "result.py", "version.py",
    "versioncheck.py", "windows.py",
)
RESOURCE_NAMES = (
    "deeper0.3.res", "details3.2.res", "informations4.1.res",
    "musicnamechanges.res", "musicselect2.3.res", "musictable1.2.res",
    "notesradar1.2.res", "resultothers1.0.res", "resultrecognition1.0.res",
    "screenrecognition1.0.res", "unofficialdifficulty1.0.res",
)
TIMESTAMPS = tuple(n + ".timestamp" for n in RESOURCE_NAMES
                   if n not in {"deeper0.3.res", "resultrecognition1.0.res"})
UPSTREAM_FILES = MODULES + tuple("resources/" + n for n in
    RESOURCE_NAMES + TIMESTAMPS + ("images/stamp.png", "sounds/result.wav"))


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare_upstream(repo, dest):
    if git(repo, "rev-parse", "HEAD").decode().strip() != UPSTREAM:
        raise ValueError("inf-notebook checkout does not match pinned commit")
    dest.mkdir()  # fail rather than copy into a developer's existing checkout
    for name in UPSTREAM_FILES:
        data = git(repo, "show", f"{UPSTREAM}:{name}")
        if name == "resources.py":
            # Same one-line adaptation as kata.patch, not its old binary data.
            old = b"resources_dirname = 'resources'"
            if data.count(old) != 1:
                raise ValueError("inf-notebook resource path changed")
            data = data.replace(old, b"resources_dirname = 'infnotebook/resources'")
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def tracked_assets(repo, commit):
    names = git(repo, "ls-tree", "-r", "--name-only", "-z", commit, "--",
                "template", "docs/images/wiki", "songinfo.infdc").decode().split("\0")
    assets = {}
    previews = {}
    for name in filter(None, names):
        if name.startswith("template/") or name == "songinfo.infdc":
            assets[name] = name
        elif name.startswith("docs/images/wiki/view-") and name.endswith(".png") and not name.endswith("/view-stats-receipt.png"):
            previews["template/thumbnails/" + Path(name).name] = name
    return assets | previews


def stage_assets(repo, commit, app, version):
    if not app.is_dir() or not (app / "notes_counter.exe").is_file():
        raise ValueError("missing frozen app")
    for dest, source in tracked_assets(repo, commit).items():
        path = app / dest
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git(repo, "show", f"{commit}:{source}"))
    # Set the package version only, never the repository version.txt.
    (app / "version.txt").write_bytes((version + "\n").encode("ascii"))


if __name__ == "__main__":
    prepare_upstream(Path(sys.argv[1]), Path("infnotebook"))
