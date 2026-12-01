"""사이트별 구조 모음. 새 구조는 모듈을 추가하고 SITES에 등록한다."""
from . import wikidocs

SITES = [wikidocs]


def find_site(url):
    for s in SITES:
        if s.HOST.match(url):
            return s
    raise ValueError("지원하지 않는 주소입니다. 예: https://wikidocs.net/book/1")
