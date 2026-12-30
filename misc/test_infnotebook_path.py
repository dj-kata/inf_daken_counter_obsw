"""Regression coverage for inf-notebook's unqualified sibling imports."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


HELPER = Path(__file__).resolve().parents[1] / "src" / "infnotebook_path.py"


class InfNotebookPathTests(unittest.TestCase):
    def check_import(self, frozen):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "app"
            notebook = app / "infnotebook"
            notebook.mkdir(parents=True)
            helper = app / "src"
            helper.mkdir()
            shutil.copy2(HELPER, helper / HELPER.name)
            (notebook / "define.py").write_text("Graphtypes = 'correct module'\n")
            (notebook / "recog.py").write_text("from define import Graphtypes\n")
            archive = app / "library.zip"
            with ZipFile(archive, "w") as bundle:
                bundle.writestr("define.py", "Graphtypes_not_defined_here = True\n")
            code = """
from pathlib import Path
import sys
app = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(app))
sys.path.insert(0, str(app / "library.zip"))
if sys.argv[2] == "True":
    sys.frozen = True
    sys.executable = str(app / "notes_counter.exe")
sys.path.append(str(app / "infnotebook"))
try:
    import recog
except ImportError as e:
    assert "Graphtypes" in str(e) and "library.zip" in str(e), str(e)
else:
    raise AssertionError("old append path should pick the wrong define")
sys.modules.pop("define")
from src.infnotebook_path import prefer_infnotebook
prefer_infnotebook()
prefer_infnotebook()
import recog
assert recog.Graphtypes == "correct module"
assert Path(sys.modules["define"].__file__).parent == app / "infnotebook"
assert sys.path.count(str(app / "infnotebook")) == 1
"""
            subprocess.run([sys.executable, "-B", "-c", code, str(app), str(frozen)],
                           cwd=root, check=True)

    def test_source_import_is_independent_of_working_directory(self):
        self.check_import(False)

    def test_frozen_import_beats_library_zip(self):
        self.check_import(True)
