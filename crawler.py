"""1) 인덱스 추출  2) 인덱스를 차례로 클릭하며 본문만 스크롤 캡처."""
import base64
import csv
import io
import json
import math
import random
import re
import time
from pathlib import Path

from PIL import Image

from cdp import Browser, CDPError
from paths import ROOT, safe_name
from sites import find_site

PROFILE = ROOT / ".chrome_profile"
OUTPUT = ROOT / "output"
BLOCKED_STATUS = {401, 403, 429, 503}


class Blocked(RuntimeError):
    """사이트가 접근을 거부함. 우회하지 않고 전체 작업을 멈춘다."""


class Crawler:
    def __init__(self, url, scale=2, delay=2.0, force=False,
                 log=print, should_stop=lambda: False, on_item=lambda item, state: None):
        self.url = url.strip()
        self.site = find_site(self.url)
        self.scale, self.delay, self.force = scale, delay, force
        self.log, self.should_stop, self.on_item = log, should_stop, on_item
        self.index = None
        self.out = None

    # ---------- 실행 ----------
    def run(self, select=None, index_only=False):
        """select: 캡처할 순번(1부터) 집합. None이면 전체."""
        with Browser(PROFILE, scale=self.scale) as b:
            b.call("Network.setBlockedURLs", urls=self.site.BLOCK_URLS)
            self._extract_index(b)
            if index_only:
                return {"ok": 0, "skip": 0, "fail": []}
            return self._capture_all(b, select)

    # ---------- 1단계: 인덱스 ----------
    def _extract_index(self, b):
        self._goto(b, self.url)
        if not b.wait("document.querySelector('.list-group-toc a.toc-item')", 15):
            raise CDPError("왼쪽 목차를 찾지 못했습니다.")
        data = b.js(self.site.INDEX_JS)
        for n, it in enumerate(data["items"], 1):
            it["no"] = n
            it["file"] = f"{n:03d}_{safe_name(it['title'])}.png"
        self.index = data
        m = re.search(r"/book/(\d+)", data["bookUrl"])
        prefix = f"{m.group(1)}_" if m else ""
        self.out = OUTPUT / self.site.NAME / (prefix + safe_name(data["book"]))
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "index.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(self.out / "index.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["no", "depth", "title", "url", "file"])
            for it in data["items"]:
                w.writerow([it["no"], it["depth"], it["title"], it["url"], it["file"]])
        self.log(f"[인덱스] {data['book']} - {len(data['items'])}개 → {self.out}")

    # ---------- 2단계: 클릭 + 캡처 ----------
    def _capture_all(self, b, select):
        items = [i for i in self.index["items"] if select is None or i["no"] in select]
        result = {"ok": 0, "skip": 0, "fail": []}
        for k, it in enumerate(items, 1):
            if self.should_stop():
                self.log("[중지] 다음 실행 때 이어서 진행합니다.")
                break
            path = self.out / it["file"]
            if path.exists() and not self.force:
                result["skip"] += 1
                self.on_item(it, "건너뜀")
                continue
            self.on_item(it, "진행 중")
            try:
                self._open(b, it)
                size, shots = self._scroll_capture(b, path)
                result["ok"] += 1
                self.on_item(it, "완료")
                self.log(f"[{k}/{len(items)}] {it['title']}  {size[0]}x{size[1]}  ({shots}컷)")
            except Blocked:
                self.on_item(it, "실패")
                raise
            except Exception as e:
                result["fail"].append({"no": it["no"], "title": it["title"], "error": str(e)})
                self.on_item(it, "실패")
                self.log(f"[{k}/{len(items)}] 실패: {it['title']} - {e}")
            if k < len(items):
                self._sleep(self.delay + random.uniform(0, 0.8))
        self.log(f"[끝] 완료 {result['ok']} / 건너뜀 {result['skip']} / 실패 {len(result['fail'])}")
        return result

    def _open(self, b, it):
        body = json.dumps(self.site.BODY)
        # 이전 본문에 표시를 남겨, 새 본문으로 교체됐는지 확인한다
        b.js(f"document.querySelector({body})?.setAttribute('data-cap-old', '1')")
        clicked = b.js(self.site.click_js(it))
        ready = (f"{self.site.arrived_js(it)} && document.querySelector({body}) && "
                 f"!document.querySelector({body}).hasAttribute('data-cap-old')")
        if not (clicked and b.wait(ready, 12)):
            self.log(f"  클릭 전환 실패 → 주소로 직접 이동: {it['url']}")
            self._goto(b, it["url"])
            if not b.wait(ready, 15):
                raise CDPError("본문을 찾지 못했습니다.")
        self._settle(b)

    def _settle(self, b):
        """CSS 적용, 지연 로딩 이미지와 글꼴, 수식 렌더링을 기다린다."""
        b.js(f"""
(async () => {{
  let s = document.getElementById('__cap_css');
  if (!s) {{ s = document.createElement('style'); s.id = '__cap_css'; document.head.append(s); }}
  s.textContent = {json.dumps(self.site.CSS)};
  const limit = (p, ms) => Promise.race([p, new Promise(r => setTimeout(r, ms))]);
  const imgs = [...document.querySelectorAll({json.dumps(self.site.CONTENT + " img")})];
  imgs.forEach(i => i.loading = 'eager');
  await limit(Promise.all(imgs.map(i => i.complete ? 0 : new Promise(r => {{
    i.addEventListener('load', r); i.addEventListener('error', r);
  }}))), 15000);
  await limit(document.fonts.ready, 5000);
  if (window.MathJax?.startup?.promise) await limit(window.MathJax.startup.promise, 5000);
}})()""")
        # 높이가 더 변하지 않을 때까지 확인
        last, same = None, 0
        for _ in range(20):
            h = self._rect(b)["h"]
            same = same + 1 if h == last else 0
            if same >= 2:
                return
            last = h
            time.sleep(0.2)

    def _rect(self, b):
        r = b.js(f"""
(() => {{
  const e = document.querySelector({json.dumps(self.site.CONTENT)});
  if (!e) return null;
  const r = e.getBoundingClientRect();
  return {{x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height, vh: innerHeight}};
}})()""")
        if not r:
            raise CDPError("본문 영역이 없습니다.")
        return r

    def _scroll_capture(self, b, path):
        r = self._rect(b)
        x, top = math.floor(r["x"]), math.floor(r["y"])
        w, bottom, vh = math.ceil(r["w"]), math.ceil(r["y"] + r["h"]), int(r["vh"])
        if w < 50 or bottom - top < 20:
            raise CDPError(f"본문 크기가 비정상입니다: {w}x{bottom - top}")
        pieces = []
        y = top
        while y < bottom:
            h = min(vh, bottom - y)
            # 한 화면 내리고, 그려질 때까지 두 프레임 기다린 뒤 캡처
            b.js(f"""new Promise(r => {{ window.scrollTo(0, {y});
                 requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 120))); }})""")
            data = b.call("Page.captureScreenshot", format="png",
                          clip={"x": x, "y": y, "width": w, "height": h, "scale": 1})["data"]
            pieces.append(Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB"))
            y += h
        after = self._rect(b)
        if abs(after["h"] - r["h"]) > 2:
            raise CDPError(f"캡처 중 본문 높이가 변했습니다: {r['h']:.0f} → {after['h']:.0f}")
        full = Image.new("RGB", (max(p.width for p in pieces), sum(p.height for p in pieces)), "white")
        pos = 0
        for p in pieces:
            full.paste(p, (0, pos))
            pos += p.height
        # 저장 도중 끊긴 파일이 '완료'로 남지 않게 임시 파일에 쓴 뒤 바꾼다
        tmp = path.with_suffix(".part")
        full.save(tmp, "PNG")
        tmp.replace(path)
        return full.size, len(pieces)

    # ---------- 보조 ----------
    def _goto(self, b, url):
        try:
            status = b.goto(url)
        except CDPError as e:
            # 본문 없는 오류 응답은 상태 코드를 알 수 없으므로 거부로 보고 멈춘다
            if "ERR_HTTP_RESPONSE_CODE_FAILURE" in str(e):
                raise Blocked("사이트가 오류 응답을 보냈습니다. 작업을 멈춥니다.")
            raise
        self._check(status)

    def _check(self, status):
        if status in BLOCKED_STATUS:
            raise Blocked(f"사이트가 접근을 거부했습니다 (HTTP {status}). 작업을 멈춥니다.")
        if status >= 400:
            raise CDPError(f"HTTP {status}")

    def _sleep(self, sec):
        end = time.time() + sec
        while time.time() < end and not self.should_stop():
            time.sleep(0.1)
