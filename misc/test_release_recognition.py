"""Release dictionaries: verify actual recognition trie leaves, not metadata."""
import bz2
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from zipfile import ZipFile

from misc import release_inputs as inputs
from misc import release_windows as release
from src.classes import play_style, difficulty
from src.funcs import calc_chart_id


class RecognitionCoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.database = self.root / 'songinfo.infdc'
        (self.root / 'musicnamechanges.res').write_text('[]', encoding='utf-8')
        # Two charts of one title still count as a single required title.
        with bz2.open(self.database, 'wb') as stream:
            pickle.dump({str(i): SimpleNamespace(title=title) for i, title in
                         enumerate(('Croissant', 'ネハン', 'ネハン'))}, stream)
        self.select = {'musicname': {
            'infinitas': {'table': {'c': {'d': 'Croissant'}}},
            'leggendaria': {'table': {'a': 'ネハン'}},
            'arcade': {'table': {}},
        }}
        self.result = {'music': {'tables': {'gray': {'a': 'Croissant'},
                                             'blue': {'b': {'c': 'ネハン'}}, 'red': {}}}}
        self.table = {'musics': {'Croissant': {}, 'ネハン': {}}}

    def verify(self):
        for name, value in zip(inputs.SONG_RESOURCES, (self.result, self.select, self.table)):
            with gzip.open(self.root / name, 'wb') as stream:
                pickle.dump(value, stream)
        with redirect_stdout(io.StringIO()):
            inputs.verify_coverage(self.root, self.database, check_snapshot=False)

    def test_all_titles_present_in_both_trie_formats_and_music_table(self):
        self.verify()

    def test_missing_select_title_not_satisfied_by_metadata_or_key(self):
        self.select['musicname']['leggendaria'] = {'table': {'ネハン': 'Croissant'}, 'metadata': 'ネハン'}
        with self.assertRaisesRegex(ValueError, 'musicselect2.3.res: 1 missing: ネハン'):
            self.verify()

    def test_missing_result_title_not_satisfied_by_selection(self):
        self.result['music']['tables']['blue'] = {}
        with self.assertRaisesRegex(ValueError, 'informations4.1.res: 1 missing: ネハン'):
            self.verify()

    def test_missing_music_table_title_blocks(self):
        del self.table['musics']['Croissant']
        with self.assertRaisesRegex(ValueError, 'musictable1.2.res: 1 missing: Croissant'):
            self.verify()

    def test_exact_title_identity_no_casefold_or_unicode_normalization(self):
        self.select['musicname']['infinitas']['table'] = {'a': 'croissant'}
        with self.assertRaisesRegex(ValueError, 'musicselect2.3.res: 1 missing: Croissant'):
            self.verify()

    def renamed_charts(self, *, missing=False, wrong_level=False, wrong_key=False):
        """Old/new entries coexist under independently calculated chart IDs."""
        old, new = '旧称', 'ネハン'
        (self.root / 'musicnamechanges.res').write_text(
            json.dumps([[old, new]]), encoding='utf-8')
        songs = {}
        for style in (play_style.sp, play_style.dp):
            for title in (old, new):
                if missing and title == new and style == play_style.dp:
                    continue
                level = 9 if wrong_level and title == new and style == play_style.dp else 8
                key = calc_chart_id(title, style, difficulty.hyper)
                if wrong_key and title == new and style == play_style.dp:
                    key = 'wrong'
                songs[key] = SimpleNamespace(title=title, play_style=style,
                                             difficulty=difficulty.hyper, level=level)
        with bz2.open(self.database, 'wb') as stream:
            pickle.dump(songs, stream)
        return self.database.read_bytes()

    def test_old_and_new_titles_with_matching_charts_pass_without_mutation(self):
        before = self.renamed_charts()
        self.verify()
        self.assertEqual(self.database.read_bytes(), before)

    def test_missing_new_chart_blocks_even_if_title_appears(self):
        self.renamed_charts(missing=True)
        with self.assertRaisesRegex(ValueError, 'missing or mismatched canonical chart'):
            self.verify()

    def test_level_mismatch_blocks(self):
        self.renamed_charts(wrong_level=True)
        with self.assertRaisesRegex(ValueError, 'missing or mismatched canonical chart'):
            self.verify()

    def test_wrong_chart_id_blocks(self):
        self.renamed_charts(wrong_key=True)
        with self.assertRaisesRegex(ValueError, 'missing or mismatched canonical chart'):
            self.verify()

    def test_canonical_title_must_exist_in_each_dictionary_even_if_old_present(self):
        for dictionary in ('select', 'result', 'table'):
            with self.subTest(dictionary=dictionary):
                self.renamed_charts()
                if dictionary == 'select':
                    self.select['musicname']['leggendaria']['table'] = {'a': '旧称'}
                    expected = 'musicselect2.3.res'
                elif dictionary == 'result':
                    self.result['music']['tables']['blue'] = {'b': '旧称'}
                    expected = 'informations4.1.res'
                else:
                    del self.table['musics']['ネハン']
                    self.table['musics']['旧称'] = {}
                    expected = 'musictable1.2.res'
                with self.assertRaisesRegex(ValueError, expected + ': 1 missing: ネハン'):
                    self.verify()
                # Restore all fixtures before the next independent case.
                self.select['musicname']['leggendaria']['table'] = {'a': 'ネハン'}
                self.result['music']['tables']['blue'] = {'b': 'ネハン'}
                self.table['musics'] = {'Croissant': {}, 'ネハン': {}}

    def test_rename_table_missing_or_ambiguous_blocks(self):
        self.renamed_charts()
        path = self.root / 'musicnamechanges.res'
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()
        for value in ([['旧称', 'ネハン'], ['旧称', 'other']], [['旧称', '旧称']],
                      [['旧称', 'ネハン'], ['ネハン', 'other']]):
            path.write_text(json.dumps(value), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'invalid or ambiguous musicnamechanges'):
                self.verify()

    def test_invalid_trie_and_missing_recognition_variant_block(self):
        self.result['music']['tables']['gray'] = {'x': 17}
        with self.assertRaisesRegex(ValueError, 'malformed recognition trie'):
            self.verify()
        del self.result['music']['tables']['gray']
        with self.assertRaises(KeyError):
            self.verify()

    def test_empty_database_blocks(self):
        with bz2.open(self.database, 'wb') as stream:
            pickle.dump({}, stream)
        with self.assertRaisesRegex(ValueError, 'invalid or empty songinfo database'):
            self.verify()

    def test_snapshot_integrity_and_allowlist(self):
        manifest = {'sha256': {}}
        for name in inputs.SNAPSHOT_FILES:
            data = name.encode()
            (self.root / name).write_bytes(data)
            manifest['sha256'][name] = sha256(data).hexdigest()
        info = self.root / 'manifest.json'
        info.write_text(json.dumps(manifest), encoding='utf-8')
        self.assertEqual(set(inputs.snapshot_bytes(self.root)), set(inputs.SNAPSHOT_FILES))
        (self.root / inputs.SNAPSHOT_FILES[0]).write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            inputs.snapshot_bytes(self.root)
        manifest['sha256']['secret.json'] = 'a'*64
        info.write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'exactly the reviewed files'):
            inputs.snapshot_bytes(self.root)

    def test_packaged_data_not_equal_to_reviewed_data_blocks_before_pickle(self):
        (self.root / 'informations4.1.res').write_bytes(b'wrong')
        with patch.object(inputs, 'snapshot_bytes', return_value={'informations4.1.res': b'approved'}):
            with self.assertRaisesRegex(ValueError, 'packaged recognition snapshot differs'):
                inputs.verify_coverage(self.root, self.database)

    def test_archive_inputs_exact_roundtrip_and_changed_resource(self):
        path = self.root / 'test.zip'
        snapshot = {'informations4.1.res': b'approved'}
        rename_data = b'[]'
        with (patch.object(inputs, 'snapshot_bytes', return_value=snapshot),
              patch.object(inputs, 'MUSICNAMECHANGES_SHA256', sha256(rename_data).hexdigest())):
            for actual in (b'approved', b'wrong'):
                with ZipFile(path, 'w') as archive:
                    archive.writestr('app/infnotebook/resources/informations4.1.res', actual)
                    archive.writestr('app/songinfo.infdc', self.database.read_bytes())
                    archive.writestr('app/infnotebook/resources/musicnamechanges.res', rename_data)
                if actual == b'approved':
                    inputs.verify_archive_inputs(path, 'app', self.database)
                else:
                    with self.assertRaisesRegex(ValueError, 'ZIP recognition snapshot differs'):
                        inputs.verify_archive_inputs(path, 'app', self.database)

    def test_rename_table_hash_requires_pinned_bytes(self):
        with patch.object(inputs, 'MUSICNAMECHANGES_SHA256', sha256(b'[]').hexdigest()):
            inputs.verify_rename_table(b'[]')
            with self.assertRaisesRegex(ValueError, 'pinned musicnamechanges.res SHA-256 mismatch'):
                inputs.verify_rename_table(b'[[\"old\", \"new\"]]')

    def test_tag_and_manual_notes_required_in_target_commit(self):
        for mode in ('manual', 'tag'):
            plan = release.Plan(mode, 'a'*40, '3.11.0')
            with patch.object(release.subprocess, 'check_output', return_value=b''):
                with self.assertRaisesRegex(release.ReleaseError, 'missing or not a regular committed file'):
                    release.committed_notes(plan, self.root)


if __name__ == '__main__':
    unittest.main()
