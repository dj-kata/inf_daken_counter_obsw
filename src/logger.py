import logging
import os
import sys
from threading import RLock
from weakref import WeakKeyDictionary

from stream_helper_core.logging_utils import attach_rotating_file_handler

# ログ保存ディレクトリの作成
LOG_DIR = "log"
os.makedirs(LOG_DIR, exist_ok=True)

# The file handler registry requires the same formatter for a shared path.
_FORMATTER = logging.Formatter(
    '[%(asctime)s] [%(levelname)s] %(filename)s:%(lineno)d:%(funcName)s - %(message)s'
)
_INIT_LOCK = RLock()
_HANDLERS = WeakKeyDictionary()

def get_logger(name=None):
    '''
    モジュール名に基づいてloggerを取得
    
    Args:
        name: モジュール名（通常は __name__ を渡す）
              Noneの場合はメインスクリプト名を使用
    
    Returns:
        logging.Logger: 指定されたモジュール用のlogger
    
    使用例:
        # 各モジュールで以下のように使用
        from src.logger import get_logger
        logger = get_logger(__name__)
    '''
    if name is None:
        # nameが指定されていない場合はメインスクリプト名を使用
        main_file = os.path.splitext(os.path.basename(sys.argv[0]))[0]
        log_file = os.path.join(LOG_DIR, f"{main_file}.log")
        # get_logger("notes_counter") と同じハンドラを使う。Windowsでは
        # 同じログを別ハンドラで開くとローテーション時にリネームできない。
        logger_name = main_file or "app_logger"
    else:
        # モジュール名からファイル名を生成
        # 例: 'src.result' -> 'result'
        #     'result' -> 'result'
        module_name = name.split('.')[-1] if '.' in name else name
        log_file = os.path.join(LOG_DIR, f"{module_name}.log")
        logger_name = name

    # 指定された名前でloggerを取得
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.DEBUG)
    
    # 親loggerへの伝播を無効化（重複ログを防ぐ）
    logger.propagate = False

    with _INIT_LOCK:
        file_handler, console = _HANDLERS.get(logger, (None, None))
        if file_handler not in logger.handlers:
            file_handler = attach_rotating_file_handler(
                logger, log_file, max_bytes=2 * 1024 * 1024,
                backup_count=3, encoding='utf-8', formatter=_FORMATTER,
            )
        if console not in logger.handlers:
            # Keep an existing console without suppressing the file output.
            console = next((
                handler for handler in logger.handlers
                if isinstance(handler, logging.StreamHandler)
                and not isinstance(handler, logging.FileHandler)
                and handler.stream in (sys.stderr, sys.stdout)
            ), None)
            if console is None:
                console = logging.StreamHandler()
                console.setFormatter(_FORMATTER)
                logger.addHandler(console)
        _HANDLERS[logger] = (file_handler, console)

    return logger

# デフォルトインスタンス（後方互換性のため）
# 既存コードで `from src.logger import logger` を使っている場合に対応
logger = get_logger()
