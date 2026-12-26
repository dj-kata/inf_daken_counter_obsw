"""Prepare only reviewed, public distribution inputs in a clean CI checkout."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile
import subprocess
import sys

UPSTREAM = "f43158edfb65006c976ed7785cfa7b066c3ffcf4"
MODULES = (
    "appdata.py", "bpim2.py", "capture.py", "define.py", "infnotebook.py",
    "recog.py", "record.py", "resources.py", "result.py", "version.py",
    "versioncheck.py", "windows.py",
)
RESOURCE_NAMES = (
    "details3.2.res", "informations4.1.res",
    "musicnamechanges.res", "musicselect2.3.res", "musictable1.2.res",
    "notesradar1.2.res", "resultothers1.0.res", "resultrecognition1.0.res",
    "screenrecognition1.0.res", "unofficialdifficulty1.0.res",
)
TIMESTAMPS = tuple(n + ".timestamp" for n in RESOURCE_NAMES
                   if n not in {"resultrecognition1.0.res"})
UPSTREAM_FILES = MODULES + tuple("resources/" + n for n in
    RESOURCE_NAMES + TIMESTAMPS + ("images/stamp.png", "sounds/result.wav"))

# Keep the three coupled song dictionaries together, including their timestamps.
# These are reviewed distribution data, never an entire previous installation.
SNAPSHOT = Path(__file__).resolve().parent / "release_resources"
SONG_RESOURCES = ("informations4.1.res", "musicselect2.3.res", "musictable1.2.res")
SNAPSHOT_FILES = tuple(n + suffix for n in SONG_RESOURCES for suffix in ("", ".timestamp"))


def snapshot_bytes(snapshot=SNAPSHOT):
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    expected = manifest["sha256"]
    if set(expected) != set(SNAPSHOT_FILES):
        raise ValueError("recognition snapshot manifest must contain exactly the reviewed files")
    result = {}
    for name in SNAPSHOT_FILES:
        path = snapshot / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"missing or linked recognition snapshot: {name}")
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected[name]:
            raise ValueError(f"recognition snapshot SHA-256 mismatch: {name}")
        result[name] = data
    return result


def song_titles(tree):
    """Trie leaves, not template keys, threshold metadata or unrelated fields."""
    if isinstance(tree, str) and tree:
        return {tree}
    if not isinstance(tree, dict):
        raise ValueError("malformed recognition trie")
    titles = set()
    for child in tree.values():
        titles.update(song_titles(child))
    return titles


def verify_coverage(resources, database, *, check_snapshot=True):
    # Only called with trusted pinned/committed recognition data, never arbitrary uploads.
    import bz2
    import gzip
    import pickle

    if check_snapshot:
        for name, data in snapshot_bytes().items():
            if (resources / name).read_bytes() != data:
                raise ValueError(f"packaged recognition snapshot differs: {name}")
    with bz2.open(database, "rb") as f:
        songs = pickle.load(f)
    titles = {song.title for song in songs.values()}
    if not titles or any(not isinstance(title, str) or not title for title in titles):
        raise ValueError("invalid or empty songinfo database")

    def load(name):
        with gzip.open(resources / name, "rb") as f:
            return pickle.load(f)

    select = load("musicselect2.3.res")["musicname"]
    result = load("informations4.1.res")["music"]["tables"]
    table = load("musictable1.2.res")["musics"]
    dictionaries = {
        "musicselect2.3.res": set().union(*(song_titles(select[key]["table"])
                                            for key in ("infinitas", "leggendaria", "arcade"))),
        "informations4.1.res": set().union(*(song_titles(result[key])
                                               for key in ("gray", "blue", "red"))),
        "musictable1.2.res": set(table),
    }
    failures = []
    for name, recognized in dictionaries.items():
        missing = titles - recognized
        print(f"{name}: {len(titles) - len(missing)}/{len(titles)} database titles")
        if missing:
            failures.append(f"{name}: {len(missing)} missing: {', '.join(sorted(missing))}")
    if failures:
        raise ValueError("Recognition dictionary coverage failed; release blocked.\n" + "\n".join(failures))


def verify_archive_inputs(archive_path, root, database):
    """Ensure the already verified inputs are exactly what got compressed."""
    with ZipFile(archive_path) as archive:
        for name, data in snapshot_bytes().items():
            if archive.read(f"{root}/infnotebook/resources/{name}") != data:
                raise ValueError(f"ZIP recognition snapshot differs: {name}")
        if archive.read(f"{root}/songinfo.infdc") != database.read_bytes():
            raise ValueError("ZIP songinfo database differs from verified input")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def prepare_upstream(repo, dest):
    if git(repo, "rev-parse", "HEAD").decode().strip() != UPSTREAM:
        raise ValueError("inf-notebook checkout does not match pinned commit")
    snapshot = snapshot_bytes()
    dest.mkdir()  # fail rather than copy into a developer's existing checkout
    for name in UPSTREAM_FILES:
        resource_name = name.removeprefix("resources/")
        if name.startswith("resources/") and resource_name in snapshot:
            data = snapshot[resource_name]
        else:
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
    if sys.argv[1:] == ["verify"]:
        verify_coverage(Path("infnotebook/resources"), Path("songinfo.infdc"))
    else:
        prepare_upstream(Path(sys.argv[1]), Path("infnotebook"))
