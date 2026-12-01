
import re
import time
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, Error


# =====================================
# 설정
# =====================================

CDP_URL = "http://127.0.0.1:9222"

SAVE_DIR = Path("captures")
SAVE_DIR.mkdir(exist_ok=True)

SCROLL_DELAY = 800          # 스크롤 후 대기(ms)
MAX_SCROLL_COUNT = 150      # 최대 스크롤 횟수
STABLE_COUNT = 4            # 페이지 높이 안정 횟수

# None이면 마지막으로 열린 탭을 선택하는 실용적인 기본값
# 정확한 탭 선택은 URL 키워드 지정 권장
TARGET_URL_KEYWORD = None


# =====================================
# 파일명 생성
# =====================================

def make_filename(page):

    parsed = urlparse(page.url)

    domain = parsed.netloc or "website"
    domain = re.sub(r"[^a-zA-Z0-9_-]", "_", domain)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    return SAVE_DIR / f"{domain}_{timestamp}.png"


# =====================================
# 현재 탭 확인
# =====================================

def select_page(browser):

    contexts = browser.contexts

    if not contexts:
        raise RuntimeError("Chrome 브라우저 Context를 찾을 수 없습니다.")

    context = contexts[0]
    pages = context.pages

    if not pages:
        raise RuntimeError("열려 있는 탭이 없습니다.")

    print("\n[열려 있는 탭 목록]")

    for i, tab in enumerate(pages):
        print(f"[{i}] {tab.url} | {tab.title()}")

    if TARGET_URL_KEYWORD:
        matched = [
            tab for tab in pages
            if TARGET_URL_KEYWORD in tab.url
        ]

        if not matched:
            raise RuntimeError("지정한 URL의 탭을 찾지 못했습니다.")

        return matched[0]

    # CDP의 페이지 목록에서 마지막 탭 선택
    # Chrome의 실제 활성 탭과 항상 일치하는 것은 아님
    return pages[-1]


# =====================================
# 전체 페이지 스크롤
# =====================================

def scroll_page(page):

    print("\n[스크롤 시작]")

    previous_height = 0
    stable_count = 0

    for i in range(MAX_SCROLL_COUNT):

        height = page.evaluate("""
            () => Math.max(
                document.body.scrollHeight,
                document.documentElement.scrollHeight
            )
        """)

        page.evaluate("""
            () => window.scrollTo(
                0,
                window.scrollY + window.innerHeight * 0.8
            )
        """)

        page.wait_for_timeout(SCROLL_DELAY)

        new_height = page.evaluate("""
            () => Math.max(
                document.body.scrollHeight,
                document.documentElement.scrollHeight
            )
        """)

        current_y = page.evaluate("() => window.scrollY")
        viewport_height = page.evaluate("() => window.innerHeight")

        print(
            f"스크롤 {i + 1:03d} | "
            f"위치: {int(current_y)} | "
            f"전체 높이: {new_height}"
        )

        if new_height == previous_height:
            stable_count += 1
        else:
            stable_count = 0

        previous_height = new_height

        if (
            current_y + viewport_height >= new_height
            and stable_count >= STABLE_COUNT
        ):
            print("페이지 끝 도달")
            break

    else:
        print("최대 스크롤 횟수에 도달했습니다.")

    # 최하단에서 추가 콘텐츠 로딩 대기
    page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(1500)


# =====================================
# 이미지 로딩 대기
# =====================================

def wait_images(page):

    print("\n[이미지 로딩 확인]")

    page.evaluate("""
        async () => {
            const images = Array.from(document.images);

            await Promise.all(
                images.map(async img => {
                    if (!img.complete) {
                        await new Promise(resolve => {
                            img.addEventListener(
                                'load', resolve, { once: true }
                            );
                            img.addEventListener(
                                'error', resolve, { once: true }
                            );
                            setTimeout(resolve, 5000);
                        });
                    }

                    if (img.decode) {
                        await img.decode().catch(() => {});
                    }
                })
            );
        }
    """)

    print("이미지 확인 완료")


# =====================================
# 전체 페이지 캡처
# =====================================

def capture_page(page):

    # 원래 스크롤 위치 저장
    original_y = page.evaluate("() => window.scrollY")

    # 최상단 이동
    page.evaluate("() => window.scrollTo(0, 0)")
    page.wait_for_timeout(500)

    height = page.evaluate("""
        () => Math.max(
            document.body.scrollHeight,
            document.documentElement.scrollHeight
        )
    """)

    print(f"\n최종 페이지 높이: {height}px")

    save_path = make_filename(page)

    page.screenshot(
        path=str(save_path),
        full_page=True,
        animations="disabled",
        caret="hide",
        type="png",
        timeout=120000
    )

    # 기존 스크롤 위치 복원
    page.evaluate(
        "(y) => window.scrollTo(0, y)",
        original_y
    )

    print("\n=================================")
    print("캡처 완료")
    print(f"파일: {save_path.resolve()}")
    print("=================================")


# =====================================
# 메인
# =====================================

def main():

    with sync_playwright() as p:

        print("[Chrome CDP 연결 확인]")

        try:
            browser = p.chromium.connect_over_cdp(
                CDP_URL,
                timeout=5000
            )

        except Error as e:
            print("\nChrome CDP 연결 실패")
            print("원인: 원격 디버깅 포트가 열려 있지 않을 수 있습니다.")
            print("Chrome을 종료하지 않았습니다.")
            print("\nChrome을 원격 디버깅 모드로 실행해야 합니다.")
            print(f"CDP 주소: {CDP_URL}")
            print(f"상세 오류: {e}")
            return

        try:

            # 기존 브라우저 탭 선택
            page = select_page(browser)

            print("\n[선택된 페이지]")
            print("URL:", page.url)
            print("제목:", page.title())

            # 스크롤 및 로딩
            scroll_page(page)

            # 이미지 로딩
            wait_images(page)

            # 전체 캡처
            capture_page(page)

        finally:

            # CDP 연결만 해제
            # Chrome 브라우저는 종료하지 않음
            browser.close()


if __name__ == "__main__":
    main()
