"""Initialize the lazy pHash backend away from live recognition."""
from threading import Event, Thread

import imagehash
from PIL import Image

from src.logger import get_logger

logger = get_logger(__name__)


def start_result_hash_warmup() -> Event:
    """Return readiness immediately; never queue or retain a captured frame."""
    ready = Event()

    def warmup():
        for attempt in range(2):
            try:
                imagehash.phash(Image.new("1", (23, 15)))
            except Exception:
                if attempt == 0:
                    logger.warning("判定ハッシュの初期化に失敗しました。バックグラウンドで再試行します", exc_info=True)
                else:
                    logger.exception("判定ハッシュを初期化できません。アプリ再起動までリザルト詳細を読み取れません")
            else:
                ready.set()
                return

    try:
        Thread(target=warmup, name="result-hash-warmup", daemon=True).start()
    except RuntimeError:
        logger.exception("判定ハッシュの初期化スレッドを開始できません")
    return ready
