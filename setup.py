"""
IIDX Helper - cx_Freeze ビルド設定（PySide6対応版）
"""

import sys
from cx_Freeze import setup, Executable
import os
from pathlib import Path
from importlib.resources import files

# PySide6のパスを取得
try:
    import PySide6
    # cx_Freeze's Qt hook resolves PySide6.QtCore as a package attribute.
    # Load it before scanning PIL.ImageQt, which can trigger that hook first.
    import PySide6.QtCore
    from src.webengine_runtime import validate_webengine_version
    validate_webengine_version(PySide6.QtCore.QLibraryInfo.version().toString())
    pyside6_path = Path(PySide6.__file__).parent
    
    # PySide6のプラグインディレクトリを含める
    include_files = []
    
    # プラグインディレクトリ（platforms, stylesなど）
    plugins_dir = pyside6_path / "plugins"
    if plugins_dir.exists():
        include_files.append((str(plugins_dir), "lib/PySide6/plugins"))
    
    # Qt翻訳ファイル
    translations_dir = pyside6_path / "translations"
    if translations_dir.exists():
        include_files.append((str(translations_dir), "lib/PySide6/translations"))
    
    # Qt.conf（プラグインパスを指定）
    qt_conf_content = """[Paths]
Prefix = .
Binaries = .
Plugins = lib/PySide6/plugins
LibraryExecutables = lib/PySide6
Data = lib/PySide6
Translations = lib/PySide6/translations
"""
    # Qt.confを一時的に作成
    with open("qt.conf", "w") as f:
        f.write(qt_conf_content)
    include_files.append(("qt.conf", "qt.conf"))

except ImportError as exc:
    raise RuntimeError(
        "PySide6/QtCore could not be loaded. Check the original ImportError "
        "below. If PySide6 DLLs are missing, repair the environment with: "
        "uv sync --reinstall-package pyside6-essentials "
        "--reinstall-package pyside6-addons"
    ) from exc

# infnotebook関連のファイルがあれば含める
if os.path.exists("infnotebook"):
    include_files.append(("infnotebook/", "infnotebook/"))

# データファイルがあれば含める
if os.path.exists("recognition_images"):
    include_files.append(("recognition_images/", "recognition_images/"))

if os.path.exists("template/mobile_score_viewer.html"):
    include_files.append(("template/mobile_score_viewer.html", "template/mobile_score_viewer.html"))

# アイコンファイル
if os.path.exists('src/icon.ico'):
    include_files.append(('src/icon.ico', 'src/icon.ico'))

# 共通Spoutコードのライセンスを配布物にも入れる。
spout_licenses = files("stream_helper_core").joinpath("_licenses")
for name in ("Apache-2.0.txt", "Spout-NOTICE.txt"):
    include_files.append((str(spout_licenses.joinpath(name)), f"licenses/stream-helper-core/{name}"))

# ビルドオプション
build_exe_options = {
    # 含めるパッケージ
    "packages": [
        "PySide6.QtCore",
        "PySide6.QtGui", 
        "PySide6.QtWidgets",
        "PySide6.QtMultimedia",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "obsws_python",  # OBS WebSocket連携に必要
        "websocket",     # obsws_pythonの依存関係（websocket-client）
        "websockets",    # 配信サーバーと入力ビューアへの接続
        "http",
        "PIL",
        "numpy",
        "imagehash",
        "pickle",
        "bz2",
        "json",
        "traceback",
        "logging",
        "logging.handlers",
        "hashlib",
        "math",
        "datetime",
        "time",
        "threading",
        "os",
        "sys",
        "enum",
        "bs4",
        "html",
        "typing",
        "ctypes",
        "ctypes.wintypes",
        "dxcam",
        "SpoutGL",
        "comtypes",
        "tkinter",      # GUIに必要
        "winsound",     # サウンド再生に必要
        # infnotebookはinclude_filesで対応（パッケージスキャンを回避）
    ],
    
    # 含めるモジュール
    "includes": [
        "src",
        "src.config",
        "src.theme",
        "src.classes",
        "src.funcs",
        "src.logger",
        "src.obs_control",
        "src.result",
        "src.database_sqlite",
        "src.result_database",
        "src.rival_data",
        "src.legacy_migration",
        "src.screen_reader",
        "src.songinfo",
        "src.config_dialog",
        "src.obs_dialog",
        "src.direct_window_capture",
        "src.dxcam_window_capture",
        "src.random_lane_analysis",
        "src.random_lane_templates",
        "src.spout_capture",
        "src.mobile_http_server",
        "stream_helper_core.loopback_http",
        "stream_helper_core.websocket",
        "stream_helper_core.obs",
        "stream_helper_core.spout",
        "stream_helper_core.qt",
        "stream_helper_core.github_update",
        "src.game_overlay",
        "src.webengine_runtime",
        # ctypes関連（Windows APIアクセスに必要）
        "ctypes",
        "ctypes.wintypes",
        "ctypes.util",
        # GUI/サウンド関連
        "tkinter",
        "winsound",
        # obsws_pythonはpackagesで指定
        # infnotebookはinclude_filesで対応（パッケージスキャンを回避）
        "obsws_python.events", 
        "obsws_python.subs",
        # "obsws_python.base"
        # 認識用
        "PIL.ImageGrab",
    ],
    
    # 除外するパッケージ（サイズ削減のため）
    "excludes": [
        # infnotebook/define.py is copied as a file, not a ZIP module.
        # Keep the unrelated top-level name out of library.zip.
        "define",
        # 認証情報の平文版は除外（暗号化版を使用）
        "src.credentials",
        "credentials",
        # 以下既存の除外設定
        # tkinterとwinsoundは必要なので除外しない
        "matplotlib",
        # "scipy",
        "pandas",
        "test",
        "unittest",
        "email",
        "html",
        # "urllib",
        # "xml",
        # "pydoc",
        "distutils",
        "setuptools",
        "pip",
        # PySide6の不要なモジュール
        "PySide6.QtSql",
        "PySide6.QtTest",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        # obsws_pythonの存在しないサブモジュール（エラー回避）
        "obsws_python.requests",
        "obsws_python.events",
        # infnotebookはpackagesに含めていないので、excludes不要
    ],
    
    # 含めるファイル
    "include_files": include_files,
    
    # MSVCランタイムを含める
    "include_msvcr": True,
    
    # zip圧縮の設定
    # zip圧縮を完全に無効化
    # infnotebookはinclude_filesで直接コピーされるため、zip設定は不要
    "zip_include_packages": [],  # 全て展開
    "zip_exclude_packages": ["obsws_python"],
    
    # 最適化レベル（2が最大）
    "optimize": 2,
    
    # ビルドディレクトリ名
    "build_exe": "inf_daken_counter",
}

# ベースの設定
base = None
if sys.platform == "win32":
    # Windowsの場合、コンソールを非表示にする
    base = "Win32GUI"
elif sys.platform == "darwin":
    # macOSの場合
    base = None

# 実行ファイルの設定
executables = [
    Executable(
        script="notes_counter.pyw",
        base=base,
        target_name="notes_counter.exe" if sys.platform == "win32" else "IIDXHelper",
        icon='src/icon.ico',  # アイコンファイルがあれば指定: "resources/icon.ico"
        shortcut_name="notes_counter",
        shortcut_dir="DesktopFolder",
    )
]

# セットアップ
setup(
    name="INFINITAS_daken_counter",
    version="1.0.0",
    description="OBS連携による自動リザルト保存アプリケーション",
    options={
        "build_exe": build_exe_options,
    },
    executables=executables,
)
