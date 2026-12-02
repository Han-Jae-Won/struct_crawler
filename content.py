"""요약할 본문을 얻는다: 연결한 PDF, 저장한 HTML, 복사한 글, (허용된 사이트의) 웹페이지."""
import difflib
import re
from pathlib import Path

from bs4 import BeautifulSoup

import capture
import url_index
from reading import _key

MIN_CHARS = 80


class NoText(ValueError):
    """PDF에 읽을 글자가 없다. 다시 읽어도 같다."""


class NeedText(ValueError):
    """자동으로 가져올 수 없어 사용자가 본문을 넣어 주어야 한다."""


def clean(text):
    lines = [" ".join(s.split()) for s in text.replace("\x00", "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def check(text):
    text = clean(text)
    if len(text) < MIN_CHARS:
        raise ValueError(f"본문이 너무 짧습니다 ({len(text)}자).")
    return text


def from_soup(soup):
    for t in soup.select("script, style, noscript, nav, header, footer, aside, form, iframe, "
                         "ins, .ad-wrapper, .wikidocs-ad-block, .user_comments"):
        t.decompose()
    box = (soup.select_one("#load_content .page-content") or soup.select_one(".page-content")
           or soup.find("article") or soup.find("main") or soup.select_one("[role=main]")
           or soup.body or soup)
    return check(box.get_text("\n"))


def from_html(path):
    return from_soup(BeautifulSoup(Path(path).read_bytes(), "html.parser", from_encoding="utf-8"))


def from_pdf(path, stop=lambda: None, on_text=lambda s: None):
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(path))
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
        if len(clean(text)) < MIN_CHARS:  # 캡처해서 만든 그림 PDF는 글자를 인식한다
            images = [i.image.convert("RGB") for p in reader.pages for i in p.images]
            if images:
                on_text("PDF의 글자를 읽는 중...")
                text = capture.read_images(images, stop, on_text=on_text)
    except ValueError as e:
        if "글자 인식" in str(e) or "OCR" in str(e):
            raise
        raise ValueError(f"PDF를 읽지 못했습니다: {e}")
    except Exception as e:
        if type(e).__name__ == "Cancelled":
            raise
        raise ValueError(f"PDF를 읽지 못했습니다: {e}")
    try:
        return check(text)
    except ValueError:
        raise NoText("PDF에서 글자를 찾지 못했습니다.")


def from_clipboard(text, items):
    """페이지 전체를 복사했을 때 섞이는 왼쪽 목차(글 제목과 똑같은 줄)를 뺀다."""
    titles = {" ".join(i["title"].split()) for i in items}
    return check("\n".join(s for s in text.splitlines() if " ".join(s.split()) not in titles))


def from_ocr(text, items, title):
    """OCR에 섞인 다른 글 제목(왼쪽 목차)을 뺀다. 한두 글자 잘못 읽어도 알아본다."""
    others = {_key(i["title"]) for i in items} - {_key(title)}

    def menu(line):
        k = _key(line)
        return k in others or len(k) >= 6 and bool(difflib.get_close_matches(k, others, 1, 0.9))
    return check("\n".join(s for s in text.splitlines() if not menu(s)))


def get(url, pdf=None):
    """PDF가 연결되어 있으면 PDF, 아니면 웹페이지. → (본문, 출처)"""
    if pdf:
        return from_pdf(pdf), "연결한 PDF"
    if url_index.no_auto(url):
        raise NeedText("이 사이트는 자동 접속을 거부해 본문을 자동으로 가져오지 않습니다.\n\n"
                       "1. 글을 열고 브라우저에서 Ctrl+A, Ctrl+C\n"
                       "2. 여기서 [본문 붙여넣기]\n\n"
                       "PDF를 연결했거나 [파일에서]로 저장한 HTML·PDF를 골라도 됩니다.")
    return from_soup(url_index.fetch_page(url)[0]), "웹페이지"
