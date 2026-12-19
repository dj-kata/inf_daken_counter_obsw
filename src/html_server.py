"""OBSカタログ用HTMLをlocalhostだけに配信するHTTPサーバー。"""

from functools import partial
from pathlib import Path
import sys
import threading
from urllib.parse import unquote, urlsplit

from stream_helper_core.loopback_http import LoopbackHTTPServer, NoCacheStaticRequestHandler

from src.logger import get_logger


logger = get_logger(__name__)


class _CatalogHTTPServer(LoopbackHTTPServer):
    """カタログ配信用サーバー。

    ポートを変更してすぐ元に戻すと、直前に配信した接続が TIME_WAIT に
    残り、再確保に失敗することがある。POSIX の SO_REUSEADDR は
    TIME_WAIT 中の再確保を許すだけで、待受中の別プロセスとは重ならない
    ため有効化する。Windows では同じポートを二重に待受できてしまう
    場合があるため、core の既定どおり無効のままにする。
    """

    allow_reuse_address = sys.platform != "win32"


class _CatalogRequestHandler(NoCacheStaticRequestHandler):
    def __init__(self, *args, application_root: Path, **kwargs):
        self.application_root = application_root.resolve()
        self.template_dir = (self.application_root / "template").resolve()
        self.websocket_css = (self.application_root / "out" / "websocket.css").resolve()
        super().__init__(*args, directory=str(self.application_root), **kwargs)

    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        target = (self.application_root / path.lstrip("/")).resolve()
        if not self._is_allowed(target):
            self.send_error(404, "File not found")
            return None
        return super().send_head()

    def _is_allowed(self, target: Path) -> bool:
        return target == self.websocket_css or target.is_relative_to(self.template_dir)


class HtmlCatalogHTTPServer:
    """設定された固定ポートでHTMLを配信する。"""

    def __init__(self, application_root: Path):
        self.application_root = Path(application_root).resolve()
        self.httpd: LoopbackHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int | None = None

    def start(self, port: int) -> int | None:
        if self.httpd is not None:
            return self.port

        port = int(port)
        handler = partial(
            _CatalogRequestHandler,
            application_root=self.application_root,
        )
        try:
            self.httpd = _CatalogHTTPServer(port, handler)
        except OSError as error:
            logger.error(f"OBSカタログHTTPポート {port} を使用できません: {error}")
            self.httpd = None
            return None
        self.port = port

        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            name="HtmlCatalogHTTPServer",
            daemon=True,
        )
        self.thread.start()
        logger.info(f"OBSカタログHTTPサーバー起動: http://127.0.0.1:{self.port}/")
        return self.port

    def stop(self):
        if self.httpd is None:
            return
        httpd = self.httpd
        thread = self.thread
        self.httpd = None
        self.thread = None
        self.port = None
        try:
            httpd.shutdown()
            httpd.server_close()
            if thread and thread.is_alive():
                thread.join(timeout=2.0)
        except Exception as error:
            logger.error(f"OBSカタログ用HTTPサーバー停止エラー: {error}")
        finally:
            logger.info("OBSカタログHTTPサーバー停止")
