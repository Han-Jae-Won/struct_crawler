"""테스트 격리: 가짜 책, 임시 전용 프로필, 내 PC 밖 접속 차단, 멈춤 감지.

모든 테스트는 맨 위에서 이 모듈을 먼저 불러온다.
"""
import atexit
import faulthandler
import json
import shutil
import socket
import sys
import tempfile
from pathlib import Path

faulthandler.dump_traceback_later(120, exit=True)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_real = socket.socket.connect


def _connect(self, address):
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "localhost", "::1"):
        raise AssertionError(f"테스트가 외부에 접속하려 했습니다: {address}")
    return _real(self, address)


socket.socket.connect = _connect

TMP = Path(tempfile.mkdtemp(prefix="viewer_test_")).resolve()
atexit.register(shutil.rmtree, TMP, True)

import desktop  # noqa: E402
import onetab  # noqa: E402
import viewer  # noqa: E402


def _no_browser(url):
    raise AssertionError(f"기본 브라우저를 열려고 했습니다: {url}")


viewer.webbrowser.open = _no_browser
viewer.OUTPUT = TMP / "data"
onetab.SOLO_PROFILE = TMP / "profile"
desktop.idle_seconds = lambda: 0

book = viewer.OUTPUT / "wikidocs" / "22343_가짜 책"
book.mkdir(parents=True)
(book / "index.json").write_text(json.dumps({
    "book": "가짜 책", "bookUrl": "https://wikidocs.net/book/22343",
    "items": [{"id": str(500000 + n), "no": n, "depth": 0 if n % 6 == 1 else 1,
               "title": f"{n:02d}. 가짜 글", "url": f"https://wikidocs.net/{500000 + n}"}
              for n in range(1, 67)]}, ensure_ascii=False), encoding="utf-8")
