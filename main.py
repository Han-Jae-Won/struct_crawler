"""명령줄 실행.

  python main.py URL --index-only        인덱스만 추출
  python main.py URL                     전체 캡처 (이미 받은 글은 건너뜀)
  python main.py URL --pages 1-5,8       일부만 캡처
"""
import argparse
import sys

from crawler import Crawler


def parse_pages(text):
    out = set()
    for part in text.split(","):
        a, _, z = part.strip().partition("-")
        out.update(range(int(a), int(z or a) + 1))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="구조별 크롤러 - 위키독스")
    ap.add_argument("url")
    ap.add_argument("--index-only", action="store_true", help="인덱스만 추출")
    ap.add_argument("--pages", type=parse_pages, help="캡처할 순번. 예: 1-5,8")
    ap.add_argument("--scale", type=int, default=2, choices=[1, 2, 3], help="해상도 배율")
    ap.add_argument("--delay", type=float, default=2.0, help="글 사이 대기(초)")
    ap.add_argument("--force", action="store_true", help="이미 있는 파일도 다시 캡처")
    a = ap.parse_args()
    try:
        c = Crawler(a.url, a.scale, a.delay, a.force)
        r = c.run(a.pages, a.index_only)
    except Exception as e:
        print(f"오류: {e}")
        return 1
    return 1 if r["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
