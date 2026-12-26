"""Plan, verify and publish the exact Windows ZIP (no real credentials)."""
import argparse
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zipfile import ZipFile

ARCHIVE = "inf_daken_counter.zip"
ROOT = "inf_daken_counter"
FORMAL = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")


class ReleaseError(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise ReleaseError(reason)


def number(tag):
    return tuple(map(int, FORMAL.fullmatch(tag).groups()))


@dataclass(frozen=True)
class Plan:
    mode: str
    commit: str
    version: str
    event_after: str = ""

    @property
    def publishing(self):
        return self.mode in {"manual", "tag"}


# Conservative UTF-8 byte limit, below the Release body API limit.
MAX_NOTES_BYTES = 64 * 1024


@dataclass(frozen=True)
class ReleaseNotes:
    commit: str
    version: str
    body: str
    digest: str


def notes_path(plan):
    require(SHA.fullmatch(plan.commit) and FORMAL.fullmatch(plan.version),
            "invalid release note commit/version")
    return f"release-notes/{plan.version}.md"


def validate_notes(plan, data):
    path = notes_path(plan)
    error = f"{plan.version}: {path}"
    require(0 < len(data) <= MAX_NOTES_BYTES,
            f"{error}: empty or exceeds {MAX_NOTES_BYTES} UTF-8 bytes")
    try:
        body = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ReleaseError(f"{error}: invalid UTF-8") from None
    require(not body.startswith("\ufeff"), f"{error}: UTF-8 BOM not allowed")
    require(body.strip(), f"{error}: blank Markdown")
    require(all(c in "\n\t" or unicodedata.category(c) != "Cc" for c in body),
            f"{error}: LF required; unsupported control character")
    return ReleaseNotes(plan.commit, plan.version, body, sha256(data).hexdigest())


def committed_notes(plan, root=Path(".")):
    """Read the exact regular Git blob, rejecting dirty or linked checkouts."""
    path = notes_path(plan)
    error = f"{plan.version}: {path}"

    def git(*args):
        try:
            return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            raise ReleaseError(f"{error}: cannot read committed Git object") from None

    raw = git("ls-tree", "-z", plan.commit, "--", path)
    match = re.fullmatch(rb"100(?:644|755) blob ([0-9a-f]{40})\t" + re.escape(path.encode()) + rb"\x00", raw)
    require(match, f"{error}: missing or not a regular committed file")
    blob = match[1].decode("ascii")
    require(0 < int(git("cat-file", "-s", blob)) <= MAX_NOTES_BYTES,
            f"{error}: empty or exceeds {MAX_NOTES_BYTES} UTF-8 bytes")
    data = git("cat-file", "blob", blob)
    notes = validate_notes(plan, data)
    file = root / path
    try:
        for entry, expected_type in ((file.parent, stat.S_ISDIR), (file, stat.S_ISREG)):
            info = entry.lstat()
            require(expected_type(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0),
                    f"{error}: linked or non-regular checkout path")
        # Bound the read even if a local file has been replaced since lstat.
        with file.open("rb") as fp:
            same = fp.read(MAX_NOTES_BYTES + 1) == data
        require(same, f"{error}: checkout differs from committed Markdown")
    except OSError:
        raise ReleaseError(f"{error}: cannot read working Markdown") from None
    return notes


def check_notes(plan, notes, expected_digest):
    verified = validate_notes(plan, notes.body.encode("utf-8"))
    require(verified == notes and notes.digest == expected_digest,
            f"{plan.version}: {notes_path(plan)}: verified Markdown SHA-256 mismatch")


class GitHub:
    """Minimal REST client; never retries a write with an uncertain outcome."""
    def __init__(self, repo, token):
        require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "invalid repository")
        require(bool(token), "missing GitHub token")
        self.repo = repo
        self.token = token

    def request(self, method, path, *, payload=None, missing_ok=False, archive=None):
        base = "https://api.github.com/repos/" + self.repo
        headers = {"Authorization": "Bearer " + self.token,
                   "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "infdc-release"}
        data = None
        if archive is not None:
            base = "https://uploads.github.com/repos/" + self.repo
            headers.update({"Content-Type": "application/zip",
                            "Content-Length": str(archive.stat().st_size)})
        elif payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        try:
            if archive is not None:
                with archive.open("rb") as data:
                    with urlopen(Request(base + path, data=data, headers=headers,
                                         method=method), timeout=180) as reply:
                        return json.load(reply)
            with urlopen(Request(base + path, data=data, headers=headers,
                                 method=method), timeout=60) as reply:
                return json.load(reply)
        except HTTPError as exc:
            if missing_ok and exc.code == 404:
                return None
            raise ReleaseError(f"GitHub {method} {path}: HTTP {exc.code}") from None

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def tag(self, tag):
        ref = self.get("/git/ref/tags/" + quote(tag, safe=""), missing_ok=True)
        if ref is None:
            return None
        obj = ref["object"]
        original = obj["sha"]
        seen = set()
        while obj["type"] == "tag":
            require(obj["sha"] not in seen and len(seen) < 16, "invalid annotated tag chain")
            seen.add(obj["sha"])
            obj = self.get("/git/tags/" + obj["sha"])["object"]
        require(obj["type"] == "commit" and SHA.fullmatch(obj["sha"]),
                "tag does not resolve to a commit")
        return original, obj["sha"]

    def releases(self):
        # Includes drafts when authenticated with write access. Pagination
        # matters for this repository's long release history.
        page = 1
        while True:
            rows = self.get(f"/releases?per_page=100&page={page}")
            require(isinstance(rows, list), "unexpected release list")
            yield from rows
            if len(rows) < 100:
                break
            page += 1


def check_remote(plan, api, *, expected_tag=None, own_draft=None):
    """Read-only preflight and final gate, shared by build and publish."""
    require(plan.publishing, "verification cannot publish")
    main = api.get("/git/ref/heads/main")["object"]["sha"]
    require(SHA.fullmatch(main), "invalid main SHA")
    comparison = api.get(f"/compare/{plan.commit}...{main}")
    require(comparison["status"] in {"ahead", "identical"},
            "release commit is not an ancestor of main")
    ref = api.tag(plan.version)
    if plan.mode == "manual" and expected_tag is None:
        require(ref is None, "manual release requires a new tag")
    else:
        require(ref is not None and ref[1] == plan.commit, "remote tag/commit mismatch")
        if expected_tag is not None:
            require(ref[0] == expected_tag, "remote tag object changed")
        if plan.mode == "tag":
            require(plan.event_after in ref, "push SHA differs from remote tag")
    for release in api.releases():
        if release.get("id") == own_draft and own_draft is not None:
            require(release["draft"] and release["tag_name"] == plan.version,
                    "our release is no longer the expected draft")
            continue
        tag = release["tag_name"]
        require(tag != plan.version, "a release with this tag already exists (including drafts)")
        if release["draft"] or release["prerelease"]:
            continue
        # Accept historical numeric/v-prefixed tags for comparison.
        match = re.fullmatch(r"(?:v\.?)?([0-9]+)\.([0-9]+)\.([0-9]+)", tag)
        if not match:
            require(re.fullmatch(r"(?:v\.?)?[0-9]+\.[0-9]+\.[0-9]+(?:a|b|rc|pre)[0-9]*", tag, re.I),
                    "unrecognized historical stable release tag; review manually")
            continue
        require(number(plan.version) > tuple(map(int, match.groups())),
                "release version is not newer than every published formal version")
    return ref[0] if ref else ""


def checked_release(release, draft_id, plan, notes, *, draft):
    phase = "Draft Release" if draft else "Published Release"
    require(isinstance(release, dict), f"{phase}: invalid response")
    require(type(release.get("id")) is int and release["id"] == draft_id,
            f"{phase}: release ID mismatch")
    require(release.get("draft") is draft, f"{phase}: draft state mismatch")
    require(release.get("prerelease") is False, f"{phase}: prerelease state mismatch")
    require(release.get("tag_name") == plan.version, f"{phase}: tag name mismatch")
    require(release.get("name") == plan.version, f"{phase}: release name mismatch")
    require(release.get("body") == notes.body,
            f"{plan.version}: {notes_path(plan)}: Release body differs from committed Markdown")


def response_id(response, kind):
    require(isinstance(response, dict) and type(response.get("id")) is int
            and response["id"] > 0, f"{kind}: invalid or missing ID")
    return response["id"]


def checked_asset(api, release, draft_id, asset_id, plan, path, digest, notes, *, draft):
    checked_release(release, draft_id, plan, notes, draft=draft)
    phase = "Draft asset" if draft else "Published asset"
    assets = release.get("assets")
    require(isinstance(assets, list) and len(assets) == 1,
            f"{phase}: asset count mismatch (expected exactly one)")
    asset = assets[0]
    require(isinstance(asset, dict), f"{phase}: invalid asset response")
    require(type(asset.get("id")) is int and asset["id"] == asset_id,
            f"{phase}: asset ID mismatch")
    require(asset.get("name") == ARCHIVE, f"{phase}: asset filename mismatch")
    require(asset.get("state") == "uploaded", f"{phase}: asset upload state mismatch")
    require(type(asset.get("size")) is int and asset["size"] == path.stat().st_size,
            f"{phase}: asset size mismatch")
    require(asset.get("digest") == "sha256:" + digest, f"{phase}: asset SHA-256 mismatch")
    # Drafts may use a GitHub-generated untagged-* URL. It is not used for
    # downloading or identity; the release/asset IDs and digest bind the ZIP.
    # Only the published URL is stable and must match the updater's contract.
    if not draft:
        require(asset.get("browser_download_url") ==
                f"https://github.com/{api.repo}/releases/download/{plan.version}/{ARCHIVE}",
                f"{phase}: asset browser_download_url mismatch")
    require(package_digest(path, plan.version) == digest, "local ZIP SHA-256 changed")


def publish(plan, api, path, digest, tag_object, notes, expected_notes_digest):
    require(plan.publishing and DIGEST.fullmatch(digest), "invalid publication plan/digest")
    require((plan.mode == "manual" and not tag_object) or
            (plan.mode == "tag" and SHA.fullmatch(tag_object)), "invalid planned tag object")
    check_notes(plan, notes, expected_notes_digest)
    require(package_digest(path, plan.version) == digest, "verified artifact SHA-256 mismatch")
    require(check_remote(plan, api, expected_tag=tag_object or None) == tag_object,
            "tag changed since verification")
    if plan.mode == "manual":
        api.request("POST", "/git/refs",
                    payload={"ref": f"refs/tags/{plan.version}", "sha": plan.commit})
        tag_object = plan.commit
        print("Created new tag at", plan.commit, flush=True)
    check_remote(plan, api, expected_tag=tag_object)
    draft = api.request("POST", "/releases", payload={
        "tag_name": plan.version, "target_commitish": plan.commit,
        "name": plan.version, "draft": True, "prerelease": False,
        "body": notes.body, "generate_release_notes": False, "make_latest": "false",
    })
    draft_id = response_id(draft, "Draft Release")
    checked_release(draft, draft_id, plan, notes, draft=True)
    print("Created draft release ID", draft_id, flush=True)
    initial = api.get(f"/releases/{draft_id}")
    checked_release(initial, draft_id, plan, notes, draft=True)
    require(initial.get("assets") == [], "Draft Release: asset count mismatch (expected zero before upload)")
    uploaded = api.request("POST", f"/releases/{draft_id}/assets?name={ARCHIVE}", archive=path)
    asset_id = response_id(uploaded, "Uploaded asset")
    # Global workflow concurrency serializes both paths and all versions.
    # Re-read remote state and the actual uploaded asset immediately before
    # switching the draft to public. Never overwrite or delete on failure.
    check_remote(plan, api, expected_tag=tag_object, own_draft=draft_id)
    checked_asset(api, api.get(f"/releases/{draft_id}"), draft_id, asset_id,
                  plan, path, digest, notes, draft=True)
    published = api.request("PATCH", f"/releases/{draft_id}",
                            payload={"draft": False, "make_latest": "true"})
    checked_release(published, draft_id, plan, notes, draft=False)
    # Re-fetch the now-public release and Latest. Confirm the exact same asset,
    # digest and canonical URL in both; PATCH response alone is insufficient.
    checked_asset(api, api.get(f"/releases/{draft_id}"), draft_id, asset_id,
                  plan, path, digest, notes, draft=False)
    checked_asset(api, api.get("/releases/latest"), draft_id, asset_id,
                  plan, path, digest, notes, draft=False)
    print("Published", plan.version, "SHA-256", digest, flush=True)



def version_text(data):
    try:
        value = data.decode("ascii").removesuffix("\n").removesuffix("\r")
    except UnicodeError:
        raise ReleaseError("version must be X.Y.Z") from None
    require(FORMAL.fullmatch(value), "version must be X.Y.Z (numeric, no prefix)")
    return value


def plan_for(event_name, ref, event, commit, default_version):
    require(SHA.fullmatch(commit), "invalid checked-out commit")
    require(event_name in {"push", "pull_request", "workflow_dispatch"}
            and isinstance(event, dict), "unexpected workflow event")
    inputs = event.get("inputs", {})
    require(isinstance(inputs, dict), "invalid workflow inputs")
    if event_name == "workflow_dispatch":
        require(set(inputs) <= {"mode", "version", "tested_commit"}, "unexpected manual inputs")
        mode = inputs.get("mode", "ビルドのみ")
        require(mode in ("ビルドのみ", "正式リリース"), "invalid manual mode")
        version = inputs.get("version")
        require(isinstance(version, str) and FORMAL.fullmatch(version), "enter a numeric X.Y.Z version")
        tested = inputs.get("tested_commit", "")
        require(isinstance(tested, str) and (not tested or
                SHA.fullmatch(tested) and tested == commit), "tested commit differs from checkout")
        if mode == "正式リリース":
            require(ref == "refs/heads/main", "formal release requires main")
            return Plan("manual", commit, version)
        return Plan("verify", commit, version)
    require(not inputs, "manual inputs require workflow_dispatch")
    if event_name == "push" and ref.startswith("refs/tags/"):
        version = ref.removeprefix("refs/tags/")
        require(FORMAL.fullmatch(version), "tag must be numeric X.Y.Z")
        require(event.get("ref") == ref and event.get("created") is True
                and event.get("deleted") is False and event.get("forced") is False,
                "only a new tag push may publish")
        after = event.get("after", "")
        require(isinstance(after, str) and SHA.fullmatch(after) and after != "0" * 40,
                "invalid push SHA")
        return Plan("tag", commit, version, after)
    require(FORMAL.fullmatch(default_version), "invalid committed default version")
    return Plan("verify", commit, default_version)


def environment_plan():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    event_sha = os.environ["GITHUB_SHA"]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    require(SHA.fullmatch(event_sha) and isinstance(event, dict), "invalid workflow event")
    require(sha == event_sha or (os.environ["GITHUB_EVENT_NAME"] == "push"
            and os.environ["GITHUB_REF"].startswith("refs/tags/")
            and event_sha == event.get("after")), "checkout differs from triggering commit")
    default = version_text(subprocess.check_output(["git", "show", sha + ":version.txt"]))
    return plan_for(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"], event, sha, default)


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        for key, value in values.items():
            file.write(f"{key}={value}\n")


def safe_names(archive, *, nested=False):
    seen = set()
    for item in archive.infolist():
        name = item.filename.removesuffix("/")
        parts = name.split("/")
        require(all(p and p not in {".", ".."} and not p.endswith((" ", "."))
                    and not any(c in p for c in '\\:<>|?*"\x00') for p in parts),
                "unsafe ZIP path")
        key = name.casefold()
        require(key not in seen, "duplicate ZIP path (case-insensitive)")
        seen.add(key)
        require(not stat.S_ISLNK(item.external_attr >> 16), "ZIP symlink")
        # Google Auth's own credentials.py is legitimate; app/private keys are not.
        low = [p.casefold() for p in parts]
        basename = low[-1]
        forbidden = ("credentials_encrypted", "credentials_encryptor", "service_account_info",
                     "googleapi_clientconfig")
        require(not any(basename.split(".")[0] == word for word in forbidden)
                and not (basename.split(".")[0] == "credentials" and "src" in low)
                and basename not in {".env", "portal_secret.txt", "service-account.json"}
                and not basename.endswith((".key", ".pfx", ".p12"))
                and (not basename.endswith(".pem") or basename in {"cacert.pem", "certs.pem", "roots.pem"}),
                "credential-like file in ZIP")
        if basename.endswith(".pem") and not item.is_dir():
            require(b"PRIVATE KEY" not in archive.read(item), "private key in PEM")
        if not nested:
            require(parts[0] == ROOT, "unexpected ZIP root / double compression")
            if len(parts) > 1:
                require(low[1] not in {"log", "logs", "accounts", "backup", "tmp", "out", "pic",
                                      "results", "debug", ".git", ".venv", ".codex-venv",
                                      "settings.json", "config.json", "runtime_state.json",
                                      "playlog.infdc", "random_lane.sqlite3", "daken_counter.db",
                                      "daken_counter.db-wal", "daken_counter.db-shm", "inf_score.csv"}
                        and basename != ARCHIVE and basename not in {"random_lane_state.js", "random_lane_state.js.tmp"},
                        "user data or nested distribution ZIP")
    return seen


def package_digest(path, version):
    from misc.release_inputs import UPSTREAM_FILES
    require(path.name == ARCHIVE and path.is_file(), "expected inner inf_daken_counter.zip")
    with ZipFile(path) as archive:
        safe_names(archive)
        files = set(archive.namelist())
        for name in ("notes_counter.exe", "version.txt", "songinfo.infdc",
                     "template/mobile_score_viewer.html", "src/icon.ico",
                     "lib/PySide6/QtWebEngineProcess.exe", "qt.conf",
                     *("infnotebook/" + name for name in UPSTREAM_FILES)):
            require(f"{ROOT}/{name}" in files, f"missing {name}")
        require(version_text(archive.read(f"{ROOT}/version.txt")) == version, "ZIP version mismatch")
        with archive.open(f"{ROOT}/notes_counter.exe") as exe:
            require(exe.read(2) == b"MZ", "not a Windows executable")
        require(any(n.startswith(f"{ROOT}/lib/") and not n.endswith("/") for n in files),
                "missing lib contents")
        require({n for n in files if n.startswith(f"{ROOT}/infnotebook/") and not n.endswith("/")}
                == {f"{ROOT}/infnotebook/{name}" for name in UPSTREAM_FILES},
                "unexpected inf-notebook payload")
        # cx_Freeze library.zip may itself contain Python modules.
        import io
        for name in files:
            if name.casefold().endswith("/library.zip"):
                with ZipFile(io.BytesIO(archive.read(name))) as library:
                    safe_names(library, nested=True)
        require(archive.testzip() is None, "ZIP CRC mismatch")
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def check_updater(path, version, digest):
    from unittest.mock import patch
    from src.update import GitHubUpdater

    url = f"https://github.com/dj-kata/inf_daken_counter_obsw/releases/download/{version}/{ARCHIVE}"
    release = {"tag_name": version, "draft": False, "prerelease": False, "body": "Test",
               "assets": [{"name": ARCHIVE, "state": "uploaded", "digest": "sha256:" + digest,
                           "browser_download_url": url, "size": path.stat().st_size}]}
    with tempfile.TemporaryDirectory(prefix="infdc-updater-") as tmp:
        updater = GitHubUpdater("dj-kata", "inf_daken_counter_obsw", ROOT, "0.0.0",
                                main_exe_name="notes_counter.exe")
        updater.temp_dir = Path(tmp)
        with patch("src.update.requests.get") as request:
            request.return_value.json.return_value = release
            require(updater.check_for_updates() == (True, version, url), "updater rejected release")
            require(updater.last_download_digest == "sha256:" + digest, "updater digest mismatch")
        updater.extract_zip_file(path)
        updater.verify_release_version(version)
    print("Existing updater selected and extracted the verified ZIP.")


def smoke(path):
    # Unpack a disposable instance; never add generated settings or logs to the ZIP.
    import time
    with tempfile.TemporaryDirectory(prefix="infdc-smoke-") as directory:
        with ZipFile(path) as archive:
            archive.extractall(directory)
        app = Path(directory) / ROOT
        (app / "config.json").write_text(json.dumps({
            "enable_auto_update": False, "obs_websocket_enabled": False,
            "enable_game_overlay": False, "enable_developer_api": False,
        }), encoding="utf-8")
        env = dict(os.environ)
        env.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
        env.update(QT_QPA_PLATFORM="offscreen", HTTP_PROXY="http://127.0.0.1:1",
                   HTTPS_PROXY="http://127.0.0.1:1", NO_PROXY="localhost,127.0.0.1")
        process = subprocess.Popen([str(app / "notes_counter.exe")], cwd=app, env=env)
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                require(process.poll() is None, "frozen app exited before startup")
                log = app / "log/notes_counter.log"
                if log.is_file() and "アプリケーション起動完了" in log.read_text(encoding="utf-8", errors="replace"):
                    print("Frozen app startup verified.")
                    return
                time.sleep(0.5)
            raise ReleaseError("frozen app startup marker not observed")
        finally:
            process.terminate()
            process.wait(timeout=20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "package", "publish"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--app", type=Path)
    args = parser.parse_args()
    plan = environment_plan()
    if args.command == "plan":
        notes = committed_notes(plan) if plan.publishing else None
        ref = check_remote(plan, GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"])) if plan.publishing else ""
        output(mode=plan.mode, commit=plan.commit, version=plan.version, tag_object=ref,
               notes_digest=notes.digest if notes else "")
    elif args.command == "package":
        from misc.release_inputs import stage_assets, verify_coverage, verify_archive_inputs
        require(plan.version == os.environ["EXPECTED_VERSION"], "build version changed")
        stage_assets(Path("."), plan.commit, args.app, plan.version)
        verify_coverage(args.app / "infnotebook/resources", args.app / "songinfo.infdc")
        require(args.archive.name == ARCHIVE and not args.archive.exists(), "archive already exists or wrong name")
        require(args.app.name == ROOT, "incorrect app root")
        shutil.make_archive(str(args.archive.with_suffix("")), "zip", args.app.parent, args.app.name)
        verify_archive_inputs(args.archive, ROOT, args.app / "songinfo.infdc")
        digest = package_digest(args.archive, plan.version)
        check_updater(args.archive, plan.version, digest)
        smoke(args.archive)
        require(package_digest(args.archive, plan.version) == digest, "ZIP changed during verification")
        output(digest=digest)
        print("Verified ZIP SHA-256:", digest)
    else:
        require(plan.publishing and plan.commit == os.environ["EXPECTED_COMMIT"]
                and plan.version == os.environ["EXPECTED_VERSION"]
                and plan.mode == os.environ["EXPECTED_MODE"], "publication plan changed")
        publish(plan, GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]),
                args.archive, os.environ["EXPECTED_DIGEST"], os.environ["EXPECTED_TAG_OBJECT"],
                committed_notes(plan), os.environ["EXPECTED_NOTES_DIGEST"])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"Release gate failed: {exc}\n"
                         "No automatic rollback. Inspect remote tag/draft/assets before retrying.") from None
