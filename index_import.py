"""브라우저에서 직접 저장한 위키독스 HTML 파일에서 목차를 읽는다 (사이트 접속 없음)."""
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from paths import safe_name

BASE = "https://wikidocs.net/"
HOSTS = {"wikidocs.net", "www.wikidocs.net"}


def read_html(path):
    """{'book', 'bookUrl', 'items'} 를 돌려준다. 목차가 없으면 ValueError."""
    soup = BeautifulSoup(Path(path).read_bytes(), "html.parser", from_encoding="utf-8")
    toc = soup.select_one(".list-group-toc")
    items, seen = [], set()
    for a in toc.select("a.toc-item[data-id]") if toc else []:
        url = urljoin(BASE, a.get("href", ""))
        u = urlsplit(url)
        # 위키독스 글 주소만 받는다
        if u.scheme != "https" or u.hostname not in HOSTS or not re.fullmatch(r"/\d+/?", u.path):
            continue
        if a["data-id"] in seen:
            continue
        seen.add(a["data-id"])
        span = a.select_one("span[title]")
        title = (span["title"] if span else a.get_text(" ", strip=True)).strip()
        depth = a.get("data-depth") or "0"
        items.append({"id": a["data-id"], "parent": a.get("data-parent-id") or None,
                      "depth": int(depth) if depth.isdigit() else 0, "title": title, "url": url})
    if not items:
        raise ValueError("위키독스 목차를 찾지 못했습니다. 왼쪽 목차가 보이는 책 페이지를 저장해 주세요.")
    for n, it in enumerate(items, 1):
        it["no"] = n
        it["file"] = f"{n:03d}_{safe_name(it['title'])}.png"
    title = toc.select_one(".book-title")
    book_url = urljoin(BASE, title.get("href", "")) if title else BASE
    name = title.get_text(" ", strip=True) if title else ""
    return {"book": name or Path(path).stem, "bookUrl": book_url, "items": items}


def save(data, start, output):
    """start(1부터)번 글부터 끝까지 저장한다. 같은 책이 있으면 합친다. → (경로, 추가된 수)"""
    if not 1 <= start <= len(data["items"]):
        raise ValueError(f"시작 번호는 1~{len(data['items'])} 사이여야 합니다.")
    m = re.search(r"/book/(\d+)", data["bookUrl"])
    host = urlsplit(data["bookUrl"]).netloc
    site = "wikidocs" if urlsplit(data["bookUrl"]).hostname in HOSTS else safe_name(host)
    # 위키독스는 책 번호, 그 밖의 사이트는 주소로 같은 책인지 구분한다
    if site == "wikidocs":
        key = m.group(1) if m else ""
    else:
        key = hashlib.sha1(data["bookUrl"].encode()).hexdigest()[:8]
    folder = Path(output) / site / ((f"{key}_" if key else "") + safe_name(data["book"]))
    # 제목이 바뀌어도 같은 폴더를 쓴다
    if key and not folder.exists():
        folder = next(iter(sorted(folder.parent.glob(f"{key}_*"))), folder)
    path = folder / "index.json"
    old = []
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))["items"]
        path.with_name("index.backup.json").write_bytes(path.read_bytes())
    old_urls = {i["url"] for i in old}
    new_urls = {i["url"] for i in data["items"]}
    merged = [i for i in data["items"] if i["no"] >= start or i["url"] in old_urls]
    merged += [i for i in old if i["url"] not in new_urls]  # 새 목차에 없는 기존 글도 남긴다
    added = sum(i["url"] not in old_urls for i in merged)
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**data, "items": merged}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    with open(folder / "index.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["no", "depth", "title", "url", "file"])
        for i in merged:
            w.writerow([i.get("no", ""), i.get("depth", 0), i["title"], i["url"], i.get("file", "")])
    return path, added
