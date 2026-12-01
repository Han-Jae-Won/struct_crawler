"""위키독스 구조 정의: 왼쪽 = 목차, 오른쪽 = 본문."""
import json
import re

NAME = "wikidocs"
HOST = re.compile(r"^https?://(www\.)?wikidocs\.net/(book/)?\d+/?([?#].*)?$")

# 캡처할 본문 영역
CONTENT = "#load_content"
# 새 글로 바뀌었는지 판단할 요소
BODY = "#load_content .page-content"

# 자동 방문이 저자의 광고 노출로 집계되지 않도록 광고 요청 자체를 막는다
BLOCK_URLS = ["*googlesyndication.com*", "*doubleclick.net*",
              "*fundingchoicesmessages.google.com*", "*googleadservices.com*"]

# 스크롤할 때 따라다니는 제목을 고정 해제하고 본문이 아닌 요소를 숨긴다
CSS = """
html { scroll-behavior: auto !important; }
.page-header-wrapper { position: static !important; }
.scroll-progress-container, .menu-group, #asideRight, .mobile-toc-btn,
.prev_icon, .next_icon, .wikidocs-home, .toggle-theme, .back-to-top, .modal,
.modal-backdrop, .wikidocs-ad-block, .ad-wrapper, ins.adsbygoogle,
#load_content > div > .clearfix, #load_content .user_comments,
#load_content .page-prev-next { display: none !important; }
"""

# 인덱스 추출. 접혀 있는 항목도 DOM에는 모두 있다.
INDEX_JS = """
(() => ({
  book: (document.querySelector('.sidebar .book-title, .list-group-toc .book-title')
         ?.innerText || document.title).trim(),
  bookUrl: document.querySelector('.list-group-toc .book-title')?.href || location.href,
  items: [...document.querySelectorAll('.list-group-toc a.toc-item[data-id]')].map(a => ({
    id: a.dataset.id,
    parent: a.dataset.parentId || null,
    depth: Number(a.dataset.depth || 0),
    title: (a.querySelector('span[title]')?.title || a.innerText).trim(),
    url: a.href,
  })),
}))()
"""


def click_js(item):
    """왼쪽 목차 항목을 화면에 보이게 한 뒤 클릭."""
    sel = json.dumps(f'.list-group-toc a.toc-item[data-id="{item["id"]}"]')
    return f"""
(() => {{
  const a = document.querySelector({sel});
  if (!a) return false;
  a.scrollIntoView({{block: 'center'}});
  a.click();
  return true;
}})()
"""


def arrived_js(item):
    return f"location.pathname.replace(/\\/$/, '') === '/{item['id']}'"
