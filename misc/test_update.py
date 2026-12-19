"""Run: .codex-venv/bin/python -B -m unittest misc.test_update

Load the updater class without the unused HTTP/HTML/GUI dependencies so the
handoff can be tested on Linux. Windows batch execution needs a Windows test.
"""

import ast
from contextlib import nullcontext
import hashlib
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from stream_helper_core import github_update


SOURCE = Path(__file__).resolve().parents[1] / 'src/update.py'
tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
updater_class = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                     and node.name == 'GitHubUpdater')
namespace = dict(github_update=github_update, os=os, sys=sys, Path=Path, shutil=shutil, subprocess=subprocess,
                 logger=Mock(), traceback=SimpleNamespace(format_exc=Mock()),
                 messagebox=Mock(), threading=Mock(), requests=Mock(),
                 webbrowser=Mock())
exec(compile(ast.Module(body=[updater_class], type_ignores=[]), str(SOURCE), 'exec'), namespace)
GitHubUpdater = namespace['GitHubUpdater']
ASSET_URL = 'https://github.com/dj-kata/inf_daken_counter_obsw/releases/download/v3.2.0/inf_daken_counter.zip'
ASSET_DIGEST = 'sha256:' + 'a' * 64


def release_asset(**overrides):
    return {
        'name': 'inf_daken_counter.zip',
        'state': 'uploaded',
        'browser_download_url': ASSET_URL,
        'digest': ASSET_DIGEST,
        **overrides,
    }


class UpdateTests(unittest.TestCase):
    def setUp(self):
        for dependency in ('requests', 'messagebox', 'threading', 'webbrowser'):
            namespace[dependency].reset_mock(return_value=True, side_effect=True)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name) / '日本語 & space! (100%)'
        self.base.mkdir()
        self.updater = GitHubUpdater(
            github_author='dj-kata', github_repo='inf_daken_counter_obsw',
            zipfile_basename='inf_daken_counter', main_exe_name='notes_counter.exe',
        )
        self.updater.base_dir = self.base
        self.updater.temp_dir = self.base / 'tmp'
        self.source = self.updater.temp_dir / 'inf_daken_counter'
        (self.source / 'lib').mkdir(parents=True)
        for name in ('notes_counter.exe', 'version.txt', 'lib/Qt6Core.dll'):
            (self.source / name).write_bytes(b'new')
            target = self.base / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'old')
        (self.source / 'version.txt').write_text('3.1.3\n', encoding='utf-8')
        self.updater.root = Mock()

    def script(self):
        with patch.object(sys, 'platform', 'win32'):
            path = self.updater.create_restart_script()
        raw = path.read_bytes()
        self.assertIn(b'\r\n', raw)
        return raw.decode('utf-8').replace('\r\n', '\n')

    def test_preparation_leaves_installed_files_untouched(self):
        self.script()
        for name in ('notes_counter.exe', 'version.txt', 'lib/Qt6Core.dll'):
            self.assertEqual((self.base / name).read_bytes(), b'old')

    def test_batch_waits_for_only_the_updating_process_before_copying(self):
        script = self.script()
        self.assertIn(f'tasklist /FI "PID eq {os.getpid()}"', script)
        self.assertLess(script.index(':wait_exit'), script.index('robocopy '))
        self.assertIn('GEQ 60 goto wait_failed', script)
        self.assertNotIn('taskkill', script)

    def test_copy_errors_stop_before_version_update_and_restart(self):
        script = self.script()
        copy = script.index('robocopy ')
        failure = script.index('if errorlevel 8 goto failed')
        version = script.index('copy /Y ')
        restart = script.index('start "" ')
        self.assertLess(copy, failure)
        self.assertLess(failure, version)
        self.assertLess(version, restart)
        self.assertIn('/XF version.txt', script)
        self.assertIn('/IS /IT /R:5 /W:2', script)
        self.assertIn('if errorlevel 1 goto failed', script[version:restart])
        self.assertNotIn('start ', script[script.index(':failed'):])
        self.assertNotIn('rmdir', script)
        self.assertIn('update_install.log', script)

    def test_batch_preserves_unicode_spaces_and_shell_characters_in_paths(self):
        script = self.script()
        self.assertIn('setlocal DisableDelayedExpansion', script)
        self.assertIn('日本語 & space! (100%%)', script)
        self.assertIn(f'set "UPDATE_DEST={str(self.base).replace("%", "%%")}"', script)
        self.assertIn('"%UPDATE_SOURCE%" "%UPDATE_DEST%"', script)

    def test_missing_payload_is_rejected_before_handoff(self):
        for name in ('notes_counter.exe', 'version.txt', 'lib'):
            path = self.source / name
            moved = path.with_name(path.name + '.hidden')
            path.rename(moved)
            try:
                with patch.object(sys, 'platform', 'win32'), self.assertRaisesRegex(
                        RuntimeError, '必要なファイル'):
                    self.updater.create_restart_script()
                self.assertFalse((self.base / 'restart_update.bat').exists())
            finally:
                moved.rename(path)

    def test_non_windows_update_fails_without_changing_installation(self):
        with patch.object(sys, 'platform', 'linux'), self.assertRaisesRegex(
                RuntimeError, 'Windows'):
            self.updater.create_restart_script()
        self.assertEqual((self.base / 'notes_counter.exe').read_bytes(), b'old')

    def test_latest_release_uses_github_endpoint_that_excludes_prereleases(self):
        response = Mock()
        response.json.return_value = {
            'tag_name': 'v3.2.0',
            'body': 'Changes in this release',
            'prerelease': False,
            'draft': False,
        }
        namespace['requests'].get.return_value = response
        self.updater.github_author = 'dj-kata'
        self.updater.github_repo = 'inf_daken_counter_obsw'

        release = self.updater.get_latest_release()

        self.assertEqual(release['tag_name'], 'v3.2.0')
        namespace['requests'].get.assert_called_once_with(
            'https://api.github.com/repos/dj-kata/inf_daken_counter_obsw/releases/latest',
            headers={'Accept': 'application/vnd.github+json'},
            timeout=15,
        )
        response.raise_for_status.assert_called_once_with()

    def test_prerelease_response_is_rejected_defensively(self):
        response = Mock()
        response.json.return_value = {
            'tag_name': 'v3.3.0-beta.1',
            'body': 'Preview',
            'prerelease': True,
            'draft': False,
        }
        namespace['requests'].get.return_value = response

        with self.assertRaisesRegex(github_update.GitHubUpdateError, 'stable release'):
            self.updater.get_latest_release()

    def test_prerelease_version_tag_is_rejected_even_without_github_flag(self):
        response = Mock()
        response.json.return_value = {
            'tag_name': 'v3.3.0-rc.1',
            'body': 'Release candidate',
            'prerelease': False,
            'draft': False,
        }
        namespace['requests'].get.return_value = response

        with self.assertRaisesRegex(github_update.GitHubUpdateError, 'prerelease tag'):
            self.updater.get_latest_release()

    def test_prerelease_setting_selects_highest_non_draft_release(self):
        self.updater.include_prerelease_updates = True
        self.updater.github_author = 'dj-kata'
        self.updater.github_repo = 'inf_daken_counter_obsw'
        response = Mock()
        response.json.return_value = [
            {
                'tag_name': 'v3.2.0',
                'prerelease': False,
                'draft': False,
            },
            {
                'tag_name': 'v3.3.0-beta.1',
                'prerelease': True,
                'draft': False,
            },
            {
                'tag_name': 'v4.0.0-alpha.1',
                'prerelease': True,
                'draft': True,
            },
        ]
        namespace['requests'].get.return_value = response

        release = self.updater.get_latest_release()

        self.assertEqual(release['tag_name'], 'v3.3.0-beta.1')
        namespace['requests'].get.assert_called_once_with(
            'https://api.github.com/repos/dj-kata/inf_daken_counter_obsw/'
            'releases?per_page=30',
            headers={'Accept': 'application/vnd.github+json'},
            timeout=15,
        )

    def test_update_check_keeps_release_notes_for_confirmation(self):
        self.updater.current_version = '3.1.2'
        self.updater.github_author = 'dj-kata'
        self.updater.github_repo = 'inf_daken_counter_obsw'
        self.updater.get_latest_release = Mock(return_value={
            'tag_name': 'v3.2.0',
            'body': 'Release notes',
            'html_url': 'https://github.com/dj-kata/inf_daken_counter_obsw/releases/tag/v3.2.0',
            'prerelease': False,
            'draft': False,
            'assets': [
                release_asset(name='Source code'),
                release_asset(name='inf_daken_counter.zip', state='starter'),
                release_asset(
                    browser_download_url=ASSET_URL,
                    digest='sha256:' + 'A' * 64,
                ),
            ],
        })

        available, latest, download_url = self.updater.check_for_updates()

        self.assertTrue(available)
        self.assertEqual(latest, 'v3.2.0')
        self.assertEqual(self.updater.last_release_notes, 'Release notes')
        self.assertFalse(self.updater.last_release_is_prerelease)
        self.assertEqual(
            self.updater.last_release_url,
            'https://github.com/dj-kata/inf_daken_counter_obsw/releases/tag/v3.2.0',
        )
        self.assertEqual(download_url, ASSET_URL)
        self.assertEqual(self.updater.last_download_digest, ASSET_DIGEST)

    def test_new_release_without_valid_asset_keeps_notes_but_cannot_update(self):
        self.updater.current_version = '3.1.2'
        for assets in (
            [],
            [release_asset(name='Source code (zip)')],
            [release_asset(state='starter')],
            [release_asset(digest=None)],
            [release_asset(digest='sha256:abc')],
            [release_asset(browser_download_url=None)],
            [release_asset(browser_download_url='http://github.com/test.zip')],
            [release_asset(browser_download_url=ASSET_URL.replace('dj-kata', 'other-owner'))],
            [release_asset(browser_download_url=ASSET_URL.replace('v3.2.0', 'v3.1.3'))],
            [release_asset(browser_download_url=ASSET_URL.replace('inf_daken_counter.zip', 'other.zip'))],
        ):
            with self.subTest(assets=assets):
                self.updater.last_download_digest = ASSET_DIGEST
                self.updater.get_latest_release = Mock(return_value={
                    'tag_name': 'v3.2.0',
                    'body': 'Preview the notes',
                    'assets': assets,
                })
                self.assertEqual(self.updater.check_for_updates(), (False, 'v3.2.0', None))
                self.assertTrue(self.updater.last_release_is_newer)
                self.assertEqual(self.updater.last_release_notes, 'Preview the notes')
                self.assertIsNone(self.updater.last_download_digest)

    def test_notes_only_prerelease_does_not_offer_an_older_package(self):
        self.updater.current_version = '3.1.2'
        self.updater.include_prerelease_updates = True
        response = Mock()
        response.json.return_value = [
            {'tag_name': 'v3.2.0', 'assets': [release_asset()]},
            {'tag_name': '3.3.0-beta.1', 'prerelease': True, 'body': 'Preview', 'assets': []},
        ]
        namespace['requests'].get.return_value = response
        self.assertEqual(self.updater.check_for_updates(), (False, '3.3.0-beta.1', None))
        self.assertEqual(self.updater.last_release_notes, 'Preview')

    def test_startup_does_not_show_unpublished_package_or_start_download(self):
        self.updater.current_version = '3.1.2'
        self.updater.get_latest_release = Mock(return_value={'tag_name': '3.2.0', 'assets': []})
        self.updater.create_gui = Mock()
        self.updater.download_file = Mock()
        self.assertFalse(self.updater.check_and_update())
        self.updater.create_gui.assert_not_called()
        self.updater.download_file.assert_not_called()

    def test_manual_entry_point_shows_notes_only_without_claiming_latest(self):
        self.updater.current_version = '3.1.2'
        self.updater.get_latest_release = Mock(return_value={
            'tag_name': '3.2.0', 'body': 'New notes', 'assets': [],
        })
        self.updater.create_gui = Mock()
        self.updater.confirm_update = Mock(return_value=False)
        self.updater.download_file = Mock()
        entry = SOURCE.parents[1] / 'notes_counter.pyw'
        parsed = ast.parse(entry.read_text(encoding='utf-8'))
        manual = next(n for n in ast.walk(parsed) if isinstance(n, ast.FunctionDef) and n.name == 'manual_update')
        app = Mock()
        messages = Mock()
        entry_scope = {'QApplication': app, 'QMessageBox': messages}
        exec(compile(ast.Module(body=[manual], type_ignores=[]), str(entry), 'exec'), entry_scope)
        window = Mock()
        window.updater = self.updater

        entry_scope['manual_update'](window)

        self.assertEqual(self.updater.last_release_notes, 'New notes')
        self.updater.confirm_update.assert_called_once_with('3.2.0', can_update=False)
        self.updater.download_file.assert_not_called()
        messages.information.assert_not_called()
        messages.warning.assert_not_called()
        app.quit.assert_not_called()

    def test_notes_only_dialog_has_close_but_no_update_button(self):
        self.updater.last_release_notes = 'New notes'
        self.updater.root.winfo_screenwidth.return_value = 1920
        self.updater.root.winfo_screenheight.return_value = 1080
        tk = Mock()
        ttk = Mock()
        with patch.dict(namespace, {'tk': tk, 'ttk': ttk}):
            self.assertFalse(self.updater.confirm_update('3.2.0', can_update=False))
        self.assertEqual([call.kwargs['text'] for call in ttk.Button.call_args_list], ['閉じる'])
        tk.Text.return_value.insert.assert_called_once_with(tk.END, 'New notes')

    def test_release_page_opens_in_default_browser(self):
        self.updater.last_release_url = (
            'https://github.com/dj-kata/inf_daken_counter_obsw/releases/tag/v3.2.0'
        )
        namespace['webbrowser'].open.return_value = True

        self.assertTrue(self.updater.open_release_page())

        namespace['webbrowser'].open.assert_called_once_with(
            self.updater.last_release_url
        )

    def test_update_check_marks_prerelease_for_confirmation(self):
        self.updater.include_prerelease_updates = True
        self.updater.current_version = '3.2.0'
        self.updater.get_latest_release = Mock(return_value={
            'tag_name': 'v3.3.0-beta.1',
            'body': 'Preview notes',
            'html_url': 'https://example.invalid/release',
            'prerelease': True,
            'draft': False,
            'assets': [release_asset(browser_download_url=ASSET_URL.replace('v3.2.0', 'v3.3.0-beta.1'))],
        })

        available, latest, _download_url = self.updater.check_for_updates()

        self.assertTrue(available)
        self.assertEqual(latest, 'v3.3.0-beta.1')
        self.assertTrue(self.updater.last_release_is_prerelease)

    def run_update_with_archive(self, packaged_version='3.1.3', bad_digest=False):
        archive = BytesIO()
        with ZipFile(archive, 'w') as zf:
            zf.writestr('inf_daken_counter/notes_counter.exe', b'new')
            zf.writestr('inf_daken_counter/version.txt', packaged_version + '\n')
            zf.writestr('inf_daken_counter/lib/Qt6Core.dll', b'new')
        data = archive.getvalue()
        digest = ASSET_DIGEST if bad_digest else f'sha256:{hashlib.sha256(data).hexdigest()}'
        response = Mock(status_code=200, headers={'Content-Length': str(len(data))})
        response.iter_content.return_value = (data[:30], b'', data[30:])
        namespace['requests'].get.return_value = nullcontext(response)
        self.updater.current_version = '3.1.2'
        self.updater.get_latest_release = Mock(return_value={
            'tag_name': 'v3.1.3',
            'assets': [release_asset(
                digest=digest, browser_download_url=ASSET_URL.replace('v3.2.0', 'v3.1.3'),
            )],
        })
        self.updater.create_gui = Mock()
        self.updater.confirm_update = Mock(return_value=True)
        self.updater.update_status = Mock()
        namespace['threading'].Thread.side_effect = lambda target, **kw: SimpleNamespace(start=target)
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(subprocess, 'CREATE_NEW_CONSOLE', 16, create=True), \
                patch.object(subprocess, 'Popen') as launch:
            result = self.updater.check_and_update()
        return result, launch

    def test_matching_digest_and_release_version_reach_handoff(self):
        result, launch = self.run_update_with_archive()
        self.assertTrue(result)
        launch.assert_called_once()
        self.assertTrue((self.base / 'restart_update.bat').exists())
        self.assertEqual((self.base / 'lib' / 'Qt6Core.dll').read_bytes(), b'old')

    def test_download_keeps_existing_zip_on_mismatch(self):
        target = self.base / 'update.zip'
        target.write_bytes(b'old')
        response = Mock(status_code=200, headers={'Content-Length': '3'})
        response.iter_content.return_value = (b'bad',)
        namespace['requests'].get.return_value = nullcontext(response)
        self.updater.update_status = Mock()
        with self.assertRaisesRegex(RuntimeError, 'SHA-256'):
            self.updater.download_file(ASSET_URL, target, ASSET_DIGEST)
        self.assertEqual(target.read_bytes(), b'old')
        self.assertEqual(list(self.base.glob('*.part')), [])
        self.assertEqual(self.updater.update_status.call_args.args[1], 50)

    def test_download_follows_github_asset_redirect(self):
        target = self.base / 'update.zip'
        payload = b'zip payload'
        asset_host = 'https://release-assets.githubusercontent.com/asset'
        redirect = Mock(status_code=302, headers={'Location': asset_host})
        response = Mock(status_code=200, headers={'Content-Length': str(len(payload))})
        response.iter_content.return_value = (payload,)
        get = namespace['requests'].get
        get.side_effect = [nullcontext(redirect), nullcontext(response)]
        self.updater.update_status = Mock()

        self.updater.download_file(
            ASSET_URL, target, f'sha256:{hashlib.sha256(payload).hexdigest()}',
        )

        self.assertEqual(target.read_bytes(), payload)
        self.assertEqual([call.args[0] for call in get.call_args_list], [ASSET_URL, asset_host])
        self.assertTrue(all(call.kwargs['allow_redirects'] is False for call in get.call_args_list))

    def test_wrong_digest_prevents_extraction_and_keeps_running_app(self):
        result, launch = self.run_update_with_archive(bad_digest=True)
        self.assertFalse(result)
        launch.assert_not_called()
        self.assertFalse(self.source.exists())
        self.assertFalse((self.base / 'restart_update.bat').exists())
        root = self.updater.root

        root.after.call_args.args[1]()

        root.destroy.assert_called_once()
        namespace['messagebox'].showerror.assert_called_once()
        self.assertIn('SHA-256', namespace['messagebox'].showerror.call_args.args[1])
        self.assertEqual((self.base / 'lib' / 'Qt6Core.dll').read_bytes(), b'old')

    def test_wrong_packaged_version_prevents_handoff(self):
        result, launch = self.run_update_with_archive(packaged_version='3.1.2')
        self.assertFalse(result)
        launch.assert_not_called()
        self.assertFalse((self.base / 'restart_update.bat').exists())
        self.assertEqual((self.base / 'version.txt').read_bytes(), b'old')

    def test_extraction_uses_base_directory_even_with_different_cwd(self):
        archive = self.base / 'update.zip'
        with ZipFile(archive, 'w') as zipfile:
            zipfile.writestr('inf_daken_counter/new.dll', b'dll')
        self.updater.extract_zip_file(archive)
        self.assertEqual((self.source / 'new.dll').read_bytes(), b'dll')

    def test_restart_launches_external_process_and_requests_main_thread_exit(self):
        self.script()
        with patch.object(subprocess, 'Popen') as launch, patch.object(
                subprocess, 'CREATE_NEW_CONSOLE', 16, create=True):
            self.updater.restart_program()
        self.assertTrue(self.updater.update_pending)
        self.updater.root.after.assert_called_once_with(0, self.updater.root.destroy)
        self.assertEqual(launch.call_args.args[0],
                         ['cmd.exe', '/d', '/c', str(self.base / 'restart_update.bat')])
        self.assertEqual(launch.call_args.kwargs['cwd'], self.base)
        self.assertNotIn('shell', launch.call_args.kwargs)

    def test_failed_launch_does_not_request_exit(self):
        self.script()
        with patch.object(subprocess, 'Popen', side_effect=OSError('launch failed')), \
                patch.object(subprocess, 'CREATE_NEW_CONSOLE', 16, create=True), \
                self.assertRaises(OSError):
            self.updater.restart_program()
        self.assertFalse(self.updater.update_pending)
        self.updater.root.after.assert_not_called()

    def test_update_flow_hands_off_without_copying_or_renaming_running_files(self):
        self.updater.check_for_updates = Mock(return_value=(True, '3.1.3', 'url'))
        self.updater.last_release_notes = 'Release notes shown before updating'
        self.updater.confirm_update = Mock(return_value=True)
        self.updater.create_gui = Mock()
        self.updater.cleanup = Mock()
        self.updater.download_file = Mock()
        self.updater.extract_zip_file = Mock()
        self.updater.update_status = Mock()
        # Run the download worker synchronously; GUI callbacks stay queued.
        namespace['threading'].Thread.side_effect = lambda target, **kw: SimpleNamespace(start=target)
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(subprocess, 'CREATE_NEW_CONSOLE', 16, create=True), \
                patch.object(subprocess, 'Popen'), \
                patch.object(os, 'rename', side_effect=AssertionError('running exe renamed')), \
                patch.object(shutil, 'copy2', side_effect=AssertionError('running DLL copied')):
            self.assertTrue(self.updater.check_and_update())
        self.assertEqual((self.base / 'lib/Qt6Core.dll').read_bytes(), b'old')
        self.updater.confirm_update.assert_called_once_with('3.1.3')

    def test_failed_handoff_is_not_reported_as_an_update(self):
        self.updater.check_for_updates = Mock(return_value=(True, '3.1.3', 'url'))
        self.updater.confirm_update = Mock(return_value=True)
        for name in ('create_gui', 'cleanup', 'download_file', 'extract_zip_file', 'update_status'):
            setattr(self.updater, name, Mock())
        namespace['threading'].Thread.side_effect = lambda target, **kw: SimpleNamespace(start=target)
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(subprocess, 'CREATE_NEW_CONSOLE', 16, create=True), \
                patch.object(subprocess, 'Popen', side_effect=OSError('launch failed')):
            self.assertFalse(self.updater.check_and_update())
        self.assertEqual((self.base / 'version.txt').read_bytes(), b'old')

    def test_check_result_is_available_to_manual_update_ui(self):
        self.updater.check_for_updates = Mock(return_value=(False, '3.1.2', None))

        self.assertFalse(self.updater.check_and_update())

        self.assertFalse(self.updater.last_update_available)
        self.assertEqual(self.updater.last_latest_version, '3.1.2')

    def test_entry_point_guards_automatic_check_with_config(self):
        entry = SOURCE.parents[1] / 'notes_counter.pyw'
        tree = ast.parse(entry.read_text(encoding='utf-8'))
        auto_guard = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Attribute)
            and node.test.attr == 'enable_auto_update'
        )
        self.assertTrue(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'check_and_update'
            for node in ast.walk(auto_guard)
        ))
        updater = Mock()
        exec(
            compile(ast.Module(body=[auto_guard], type_ignores=[]), str(entry), 'exec'),
            dict(app_config=SimpleNamespace(enable_auto_update=False), updater=updater, sys=sys),
        )
        updater.check_and_update.assert_not_called()

    def test_entry_point_exits_in_main_thread_after_handoff(self):
        entry = SOURCE.parents[1] / 'notes_counter.pyw'
        tree = ast.parse(entry.read_text(encoding='utf-8'))
        guard = next(node for node in ast.walk(tree) if isinstance(node, ast.If)
                     and isinstance(node.test, ast.Call)
                     and isinstance(node.test.func, ast.Attribute)
                     and node.test.func.attr == 'check_and_update')
        updater = Mock()
        with self.assertRaises(SystemExit):
            exec(compile(ast.Module(body=[guard], type_ignores=[]), str(entry), 'exec'),
                 dict(updater=updater, sys=sys))

    def test_entry_point_passes_prerelease_setting_to_updater(self):
        entry = SOURCE.parents[1] / 'notes_counter.pyw'
        source = entry.read_text(encoding='utf-8')

        self.assertIn(
            'create_updater(app_config.include_prerelease_updates)',
            source,
        )
        self.assertIn(
            'self.updater.include_prerelease_updates = (',
            source,
        )


if __name__ == '__main__':
    unittest.main()
