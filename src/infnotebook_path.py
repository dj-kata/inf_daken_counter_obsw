"""Find the bundled inf-notebook modules ahead of generic import locations."""

from pathlib import Path
import sys


def prefer_infnotebook():
    # Upstream uses absolute sibling imports (e.g. "from define import ...").
    # In a frozen application, library.zip would otherwise win over an
    # appended path; the current working directory may not be our install.
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).resolve().parent
    else:
        root = Path(__file__).resolve().parent.parent

    notebook = root / "infnotebook"
    if not notebook.is_dir():
        return
    path = str(notebook)
    if not sys.path or sys.path[0] != path:
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)
