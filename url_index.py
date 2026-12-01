"""URL 한 페이지를 읽어 목차(인덱스)를 만든다.

- robots.txt를 먼저 확인하고, 허용되지 않으면 읽지 않는다.
- 프로그램 이름을 그대로 밝히고 페이지 한 장만 요청한다.
- 거부 응답이면 다시 시도하거나 우회하지 않는다.
"""
import re
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from paths import safe_name

AGENT = "struct-crawler"
MAX_BYTES = 5_000_000
# 자동 접속을 403으로 거부한 사이트: 프로그램이 요청하거나 타이머로 열지 않는다.
# 사이트의 허용을 받은 경우에만 목록에서 뺀다.
NO_AUTO_HOSTS = {"wikidocs.net", "www.wikidocs.net"}

MENUS = ("nav, aside, [role=navigation], [class*=toc], [id*=toc], [class*=sidebar], "
         "[id*=sidebar], [class*=menu], [id*=menu]")
FILES = re.compile(r"\.(png|jpe?g|gif|svg|webp|pdf|zip|exe|msi|mp[34]|css|js|xml|json)$", re.I)


def check_url(url):
    url = url.strip()
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("http:// 또는 https:// 로 시작하는 주소를 입력하세요.")
    return url


def no_auto(url):
    return urlsplit(url).hostname in NO_AUTO_HOSTS


class _Redirect(urllib.request.HTTPRedirectHandler):
    """다른 호스트로 넘어가면 robots.txt를 확인하지 않은 곳이므로 멈춘다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).netloc != urlsplit(req.full_url).netloc:
            raise ValueError(f"다른 사이트로 이동합니다. 그 주소를 직접 입력하세요: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    return urllib.request.build_opener(_Redirect).open(req, timeout=15)


def _robots(url):
    rp = urllib.robotparser.RobotFileParser()
    try:
        with _get(urljoin(url, "/robots.txt")) as r:
            rp.parse(r.read(MAX_BYTES).decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            rp.allow_all = True  # robots.txt가 없으면 제한 없음
        else:
            raise ValueError(f"robots.txt를 확인할 수 없어 멈췄습니다 (HTTP {e.code}).")
    return rp


def fetch_page(url):
    """robots.txt를 확인하고 한 페이지만 읽는다. → (soup, 최종 주소, 허용 확인 함수)"""
    url = check_url(url)
    if no_auto(url):
        raise ValueError("자동 접속을 거부한 사이트입니다.")
    try:
        rp = _robots(url)
        if not rp.can_fetch(AGENT, url):
            raise ValueError("robots.txt가 이 주소의 자동 접속을 허용하지 않습니다.")
        with _get(url) as r:
            if "html" not in r.headers.get("Content-Type", ""):
                raise ValueError("HTML 페이지가 아닙니다.")
            body, final = r.read(MAX_BYTES), r.geturl()
            charset = r.headers.get_content_charset()
    except urllib.error.HTTPError as e:
        raise ValueError(f"사이트가 거부하거나 페이지가 없습니다 (HTTP {e.code}). 다시 시도하지 않습니다.")
    except OSError as e:
        raise ValueError(f"접속 실패: {getattr(e, 'reason', e)}")
    if not rp.can_fetch(AGENT, final):
        raise ValueError("robots.txt가 이동한 주소의 자동 접속을 허용하지 않습니다.")
    return (BeautifulSoup(body, "html.parser", from_encoding=charset), final,
            lambda u: rp.can_fetch(AGENT, u))


def fetch_index(url):
    """index_import.read_html과 같은 모양의 dict를 돌려준다. 실패하면 ValueError."""
    return parse(*fetch_page(url))


def parse(soup, url, allowed=lambda u: True):
    base = urljoin(url, soup.base["href"]) if soup.base and soup.base.get("href") else url
    host = urlsplit(url).netloc

    def links(box):
        out, seen = [], set()
        for a in box.select("a[href]"):
            link = urldefrag(urljoin(base, a["href"].strip()))[0]
            u = urlsplit(link)
            title = " ".join(a.get_text(" ", strip=True).split())
            if (u.scheme not in ("http", "https") or u.netloc != host or not title
                    or link in seen or FILES.search(u.path) or not allowed(link)):
                continue
            seen.add(link)
            depth = 0
            for p in a.parents:
                if p is box:
                    break
                depth += p.name in ("ul", "ol")
            out.append((link, title, depth))
        return out

    # 링크가 가장 많은 메뉴 영역을 목차로 본다
    best = max((links(m) for m in soup.select(MENUS)), key=len, default=[])
    if len(best) < 3:
        best = links(soup.body or soup)
    if not best:
        raise ValueError("목차로 쓸 링크를 찾지 못했습니다. (자바스크립트로 그리는 페이지일 수 있습니다)")
    low = min(d for _, _, d in best)
    items = [{"id": str(n), "parent": None, "depth": d - low, "title": t, "url": link, "no": n,
              "file": f"{n:03d}_{safe_name(t)}.png"} for n, (link, t, d) in enumerate(best, 1)]
    name = soup.title.get_text(" ", strip=True) if soup.title else ""
    return {"book": name or url, "bookUrl": url, "items": items}
