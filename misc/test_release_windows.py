"""Independent release-gate tests with fake events/API and synthetic packages."""
from hashlib import sha256
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from misc import release_windows as r
from misc import release_inputs as src

COMMIT = "a" * 40
VERSION = "3.11.0"


def dispatch(mode="ビルドのみ", version=VERSION, **extra):
    return {"inputs": {"mode": mode, "version": version, **extra}}


class PlanTests(unittest.TestCase):
    def plan(self, event, ref, data):
        return r.plan_for(event, ref, data, COMMIT, "3.10.0")

    def test_manual_build_accepts_next_version_without_changing_default(self):
        self.assertEqual(self.plan("workflow_dispatch", "refs/heads/test", dispatch()),
                         r.Plan("verify", COMMIT, VERSION))

    def test_normal_events_never_publish(self):
        for event, ref in [("push", "refs/heads/main"), ("pull_request", "refs/pull/1/merge")]:
            self.assertEqual(self.plan(event, ref, {}), r.Plan("verify", COMMIT, "3.10.0"))

    def test_release_main_only(self):
        self.assertTrue(self.plan("workflow_dispatch", "refs/heads/main", dispatch("正式リリース")).publishing)
        for ref in ("refs/heads/other", "refs/tags/3.11.0"):
            with self.assertRaises(r.ReleaseError):
                self.plan("workflow_dispatch", ref, dispatch("正式リリース"))

    def test_tested_commit_mismatch(self):
        for commit in ("b" * 40, "not-a-sha"):
            with self.assertRaises(r.ReleaseError):
                self.plan("workflow_dispatch", "refs/heads/main", dispatch(tested_commit=commit))
        self.assertEqual(self.plan("workflow_dispatch", "refs/heads/main", dispatch(tested_commit=COMMIT)).commit, COMMIT)

    def test_invalid_version_or_mode_rejected(self):
        for version in ("", "01.0.0", "v.3.11.0", "3.11.0pre", "3.11.0\nfoo=bar", "3.11.0 "):
            with self.subTest(version=version), self.assertRaises(r.ReleaseError):
                self.plan("workflow_dispatch", "refs/heads/main", dispatch(version=version))
        for data in (dispatch("publish"), dispatch(publish=True), {}):
            with self.assertRaises(r.ReleaseError):
                self.plan("workflow_dispatch", "refs/heads/main", data)

    def test_tag_is_version_not_committed_default(self):
        ref = f"refs/tags/{VERSION}"
        event = {"ref": ref, "created": True, "deleted": False, "forced": False, "after": COMMIT}
        self.assertEqual(self.plan("push", ref, event), r.Plan("tag", COMMIT, VERSION, COMMIT))
        for field, value in (("created", False), ("deleted", True), ("forced", True), ("after", "0" * 40)):
            with self.assertRaises(r.ReleaseError):
                self.plan("push", ref, dict(event, **{field: value}))

    def test_notes_reject_control_bom_blank_and_non_utf8(self):
        plan = r.Plan("manual", COMMIT, VERSION)
        self.assertEqual(r.validate_notes(plan, "更新\n".encode()).body, "更新\n")
        for data in (b"", b"\xef\xbb\xbfbody", b"body\r\n", b"\xff", b" "):
            with self.assertRaises(r.ReleaseError):
                r.validate_notes(plan, data)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / r.ARCHIVE
        self.files = {name: b"test" for name in (
            "songinfo.infdc", "template/mobile_score_viewer.html", "src/icon.ico",
            "lib/PySide6/QtWebEngineProcess.exe", "qt.conf",
            *("infnotebook/" + name for name in src.UPSTREAM_FILES))}
        self.files.update({"notes_counter.exe": b"MZtest", "version.txt": (VERSION+"\n").encode()})

    def archive(self, extras=(), omit=()):
        with ZipFile(self.path, "w") as z:
            for name, data in self.files.items():
                if name not in omit:
                    z.writestr(f"{r.ROOT}/{name}", data)
            for name, data in extras:
                z.writestr(name, data)
        return self.path

    def test_valid_archive_and_override_version(self):
        path = self.archive()
        self.assertEqual(r.package_digest(path, VERSION), sha256(path.read_bytes()).hexdigest())
        with self.assertRaisesRegex(r.ReleaseError, "version mismatch"):
            r.package_digest(path, "3.10.0")

    def test_existing_updater_accepts_archive_without_network(self):
        path = self.archive()
        r.check_updater(path, VERSION, r.package_digest(path, VERSION))

    def test_missing_required_payload(self):
        for name in ("notes_counter.exe", "songinfo.infdc", "infnotebook/resources/details3.2.res",
                     "lib/PySide6/QtWebEngineProcess.exe"):
            with self.subTest(name=name), self.assertRaises(r.ReleaseError):
                r.package_digest(self.archive(omit=[name]), VERSION)

    def test_reject_privacy_path_and_double_zip(self):
        for name in ("config.json", "accounts/a.db", "log/run.log", "lib/src/credentials_encrypted.pyc",
                     "infnotebook/service_account_info.py", "inf_daken_counter.zip",
                     "../escape.txt", "VERSION.TXT", "tmp/data", "certs.pem", ".env"):
            with self.subTest(name=name), self.assertRaises(r.ReleaseError):
                r.package_digest(self.archive([(f"{r.ROOT}/{name}", b"PRIVATE KEY")]), VERSION)
        with self.assertRaises(r.ReleaseError):
            r.package_digest(self.archive([("other/file", b"x")]), VERSION)

    def test_nested_library_contains_no_private_module(self):
        data = io.BytesIO()
        with ZipFile(data, "w") as library:
            library.writestr("src/credentials_encrypted.pyc", b"synthetic")
        with self.assertRaises(r.ReleaseError):
            r.package_digest(self.archive([(f"{r.ROOT}/lib/library.zip", data.getvalue())]), VERSION)

    def test_stage_version_and_template_without_changing_source_version(self):
        root = Path(self.tmp.name)
        app = root / r.ROOT
        app.mkdir()
        (app / "notes_counter.exe").write_bytes(b"MZ")
        version = root / "version.txt"
        version.write_text("3.10.0\n")
        with patch.object(src, "tracked_assets", return_value={"songinfo.infdc": "songinfo.infdc"}), \
             patch.object(src, "git", return_value=b"songinfo"):
            src.stage_assets(root, COMMIT, app, VERSION)
        self.assertEqual(version.read_text(), "3.10.0\n")
        self.assertEqual((app / "version.txt").read_text(), VERSION+"\n")

    def test_upstream_allowlist_and_pin(self):
        dest = Path(self.tmp.name) / "infnotebook"
        def fake_git(repo, op, arg):
            if op == "rev-parse":
                return (src.UPSTREAM+"\n").encode()
            return b"resources_dirname = 'resources'" if arg.endswith(":resources.py") else b"public"
        with patch.object(src, "git", side_effect=fake_git):
            src.prepare_upstream(Path("."), dest)
        self.assertEqual({p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()},
                         set(src.UPSTREAM_FILES))
        self.assertIn("infnotebook/resources", (dest/"resources.py").read_text())
        for name, data in src.snapshot_bytes().items():
            self.assertEqual((dest / "resources" / name).read_bytes(), data)
        with patch.object(src, "git", return_value=b"bad"):
            with self.assertRaises(ValueError):
                src.prepare_upstream(Path("."), dest)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.plan = r.Plan("manual", COMMIT, VERSION)
        self.api = Mock(repo="dj-kata/inf_daken_counter_obsw")
        self.api.get.side_effect = lambda path: (
            {"object": {"sha": COMMIT}} if path.startswith("/git/ref/heads/") else {"status": "identical"})
        self.api.tag.return_value = None
        self.api.releases.return_value = [{"draft": False, "prerelease": False, "tag_name": "3.10.0"}]
        self.notes = r.validate_notes(self.plan, b"Release notes\n")
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/r.ARCHIVE
        self.path.write_bytes(b"zip")
        self.digest = sha256(b"zip").hexdigest()
        self.asset = {"id": 2, "name": r.ARCHIVE, "state": "uploaded", "size": 3,
                      "digest": "sha256:"+self.digest,
                      "browser_download_url": f"https://github.com/{self.api.repo}/releases/download/untagged-123/{r.ARCHIVE}"}
        self.release = {"id": 1, "draft": True, "prerelease": False, "tag_name": VERSION,
                        "name": VERSION, "body": self.notes.body, "assets": [self.asset]}

    def test_no_release_for_verify_or_older_or_duplicate(self):
        self.assertEqual(r.check_remote(self.plan, self.api), "")
        with self.assertRaises(r.ReleaseError):
            r.check_remote(r.Plan("verify", COMMIT, VERSION), self.api)
        for release in ({"draft": True, "tag_name": VERSION},
                        {"draft": False, "prerelease": False, "tag_name": "3.12.0"}):
            self.api.releases.return_value = [release]
            with self.assertRaises(r.ReleaseError):
                r.check_remote(self.plan, self.api)
        self.api.request.assert_not_called()

    def test_untagged_url_only_allowed_before_publication(self):
        with patch.object(r, "package_digest", return_value=self.digest):
            r.checked_asset(self.api, self.release, 1, 2, self.plan, self.path, self.digest, self.notes, draft=True)
            public = dict(self.release, draft=False)
            with self.assertRaisesRegex(r.ReleaseError, "URL|url"):
                r.checked_asset(self.api, public, 1, 2, self.plan, self.path, self.digest, self.notes, draft=False)
            self.asset["browser_download_url"] = f"https://github.com/{self.api.repo}/releases/download/{VERSION}/{r.ARCHIVE}"
            r.checked_asset(self.api, public, 1, 2, self.plan, self.path, self.digest, self.notes, draft=False)

    def test_bad_asset_size_digest_identity_and_count_rejected_even_in_draft(self):
        with patch.object(r, "package_digest", return_value=self.digest):
            for key, bad in (("id", 3), ("size", 4), ("digest", "sha256:"+"b"*64),
                             ("state", "new"), ("name", "other.zip")):
                with self.subTest(key=key), self.assertRaises(r.ReleaseError):
                    r.checked_asset(self.api, dict(self.release, assets=[dict(self.asset, **{key: bad})]),
                                    1, 2, self.plan, self.path, self.digest, self.notes, draft=True)
            with self.assertRaises(r.ReleaseError):
                r.checked_asset(self.api, dict(self.release, assets=[self.asset]*2),
                                1, 2, self.plan, self.path, self.digest, self.notes, draft=True)

    def test_manual_and_tag_publication_only_after_asset_validation(self):
        for mode in ("manual", "tag"):
            with self.subTest(mode=mode):
                plan = r.Plan(mode, COMMIT, VERSION, COMMIT if mode=="tag" else "")
                initial = dict(self.release, assets=[])
                draft = dict(self.release)
                public_asset = dict(self.asset, browser_download_url=f"https://github.com/{self.api.repo}/releases/download/{VERSION}/{r.ARCHIVE}")
                public = dict(draft, draft=False, assets=[public_asset])
                api = Mock(repo=self.api.repo)
                api.get.side_effect = [initial, draft, public, public]
                api.request.side_effect = ([{}] if mode=="manual" else []) + [initial, {"id": 2}, public]
                with patch.object(r, "check_remote", return_value="" if mode=="manual" else COMMIT), \
                     patch.object(r, "package_digest", return_value=self.digest):
                    r.publish(plan, api, self.path, self.digest, "" if mode=="manual" else COMMIT,
                              self.notes, self.notes.digest)
                paths = [call.args[:2] for call in api.request.call_args_list]
                self.assertEqual(paths[-1], ("PATCH", "/releases/1"))
                self.assertEqual(paths[-2], ("POST", f"/releases/1/assets?name={r.ARCHIVE}"))
                self.assertEqual(paths.count(("POST", "/git/refs")), int(mode=="manual"))

    def test_bad_uploaded_hash_never_patches_public(self):
        api = Mock(repo=self.api.repo)
        initial = dict(self.release, assets=[])
        bad = dict(self.release, assets=[dict(self.asset, digest="sha256:"+ "b"*64)])
        api.get.side_effect = [initial, bad]
        api.request.side_effect = [{}, initial, {"id": 2}]
        with patch.object(r, "check_remote", return_value=""), patch.object(r, "package_digest", return_value=self.digest):
            with self.assertRaisesRegex(r.ReleaseError, "SHA-256"):
                r.publish(self.plan, api, self.path, self.digest, "", self.notes, self.notes.digest)
        self.assertNotIn("PATCH", [call.args[0] for call in api.request.call_args_list])

class CredentialFreeStartupTests(unittest.TestCase):
    def test_cloud_client_legacy_explicit_and_offline(self):
        import ast
        from types import SimpleNamespace
        tree = ast.parse(Path("src/storage.py").read_text(encoding="utf-8"))
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "connect_client")
        for legacy, env, method in ((None, {}, None), ({"synthetic": True}, {}, "from_service_account_info"),
                                    (None, {"GOOGLE_APPLICATION_CREDENTIALS": "local.json"}, "from_service_account_json")):
            with self.subTest(legacy=bool(legacy), method=method), patch.dict(os.environ, env, clear=True):
                client = Mock()
                scope = dict(service_account_info=legacy, storage=SimpleNamespace(Client=client), os=os, logger=Mock())
                exec(compile(ast.Module([node], type_ignores=[]), "storage", "exec"), scope)
                instance = SimpleNamespace(client=None)
                scope["connect_client"](instance)
                if method is None:
                    self.assertIsNone(instance.client)
                    self.assertFalse(client.mock_calls)
                else:
                    getattr(client, method).assert_called_once_with(legacy if legacy else "local.json")
                    self.assertIs(instance.client, getattr(client, method).return_value)

    def test_no_cloud_update_when_credentials_missing(self):
        import ast
        from types import SimpleNamespace
        tree = ast.parse(Path("notes_counter.pyw").read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "check_resource")
        for connected in (False, True):
            storage = Mock(client=object() if connected else None)
            updater = Mock()
            scope = dict(StorageAccessor=Mock(return_value=storage), update_and_reload=updater, logger=Mock())
            exec(compile(ast.Module([node], type_ignores=[]), "notes_counter", "exec"), scope)
            stop = object()
            scope["check_resource"](stop)
            storage.connect_client.assert_called_once()
            if connected:
                updater.assert_called_once_with(storage, stop)
            else:
                updater.assert_not_called()


if __name__ == "__main__":
    unittest.main()
