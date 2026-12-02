"""직접 열어 둔 브라우저 창을 스크롤하며 캡처하고, OCR로 글자를 뽑는다.

- 글 제목과 창 제목이 맞는 창만 찍는다. 주소를 옮기거나 글을 열지 않는다.
- 디버깅 포트나 자동화 도구를 쓰지 않는다. 화면 캡처와 휠 스크롤만 한다.
- OCR은 Windows 내장 한국어 OCR을 쓴다 (PC 밖으로 나가지 않음).

  python capture.py "글 제목" [--save]     글자를 출력. --save면 captures 폴더에 그림도 저장
"""
import base64
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil
import win32con
import win32gui
import win32process
import win32ui
from PIL import Image, ImageChops, ImageStat

from paths import ROOT, safe_name
from reading import _key

BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "brave.exe"}
SAVE_DIR = ROOT / "captures"
MAX_FRAMES = 80          # 최대 캡처 수
STEP = 0.55              # 한 번에 내릴 화면 비율 (나머지는 겹쳐서 이어붙임에 사용)
SETTLE = 2.5             # 스크롤이 멈추기를 기다리는 최대 시간(초)
SAME = 0.002             # 이 비율보다 적게 바뀌면 같은 화면으로 본다


class Resized(ValueError):
    """캡처하는 동안 웹페이지 영역의 크기나 위치가 바뀜."""


class NoWindow(ValueError):
    """글을 연 브라우저 창을 찾지 못함."""


# =====================================
# 창 찾기
# =====================================

def select_window(title):
    """제목이 글 제목으로 시작하는 브라우저 창. (앞에 보이는 탭만 창 제목이 된다)"""
    want, found, hidden = _key(title), [], []

    def each(h, _):
        if (not win32gui.IsWindowVisible(h) or win32gui.GetClassName(h) != "Chrome_WidgetWin_1"
                or not _key(win32gui.GetWindowText(h)).startswith(want)):
            return
        try:
            name = psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).name().lower()
        except psutil.Error:
            return
        if name in BROWSERS:
            (hidden if win32gui.IsIconic(h) else found).append(h)
    if want:
        win32gui.EnumWindows(each, None)
    if found:
        return found[0]
    if hidden:
        raise NoWindow("브라우저 창이 최소화되어 있습니다. 창을 다시 띄운 뒤 시도하세요.")
    raise NoWindow(f"이 글을 연 브라우저 창을 찾지 못했습니다.\n\n{title}\n\n"
                   "글을 먼저 열고, 그 탭이 앞에 보이는 상태에서 다시 누르세요.")


BLOCKED = ("브라우저에 대화상자가 떠 있거나 화면이 비어 있어 캡처하지 못했습니다.\n"
           "로그인 안내 같은 창을 닫고, 글이 보이는 상태에서 다시 누르세요.")


def page_window(h):
    """창 안에서 웹페이지가 그려지는 영역."""
    best, area = None, 0

    def each(c, _):
        nonlocal best, area
        if win32gui.GetClassName(c) == "Chrome_RenderWidgetHostHWND" and win32gui.IsWindowVisible(c):
            x0, y0, x1, y1 = win32gui.GetWindowRect(c)
            if (x1 - x0) * (y1 - y0) > area:
                best, area = c, (x1 - x0) * (y1 - y0)
    try:
        win32gui.EnumChildWindows(h, each, None)
    except win32gui.error:
        pass
    return best


def visible(page):
    """화면에 드러난 비율. 가려진 Chrome은 화면을 갱신하지 않는다."""
    x0, y0, x1, y1 = win32gui.GetWindowRect(page)
    root = win32gui.GetAncestor(page, win32con.GA_ROOT)
    above = []

    def each(h, _):
        if h == root:
            return False  # 여기부터는 뒤에 있는 창
        style = win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE)
        hidden = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(hidden), 4)
        # 투명한 덮개(레이어 창)와 보이지 않는 창은 가리는 것으로 보지 않는다
        if (win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h) and not hidden.value
                and not style & (win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT)):
            above.append(win32gui.GetWindowRect(h))
        return True
    try:
        win32gui.EnumWindows(each, None)
    except win32gui.error:
        pass  # 중간에 멈추면 오류로 알려 온다
    seen = 0
    for i in range(1, 7):
        for j in range(1, 7):
            x, y = x0 + (x1 - x0) * i // 7, y0 + (y1 - y0) * j // 7
            seen += not any(a <= x < c and b <= y < d for a, b, c, d in above)
    return seen / 36


# =====================================
# 화면 캡처
# =====================================

def grab(h, page):
    """창의 웹페이지 영역만 그림으로. 다른 창에 가려져 있어도 된다."""
    x0, y0, x1, y1 = win32gui.GetWindowRect(h)
    hdc = win32gui.GetWindowDC(h)
    dc = win32ui.CreateDCFromHandle(hdc)
    mem, bmp = dc.CreateCompatibleDC(), win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(dc, x1 - x0, y1 - y0)
        mem.SelectObject(bmp)
        ctypes.windll.user32.PrintWindow(h, mem.GetSafeHdc(), 2)  # 2: GPU로 그린 내용까지
        i = bmp.GetInfo()
        img = Image.frombuffer("RGB", (i["bmWidth"], i["bmHeight"]), bmp.GetBitmapBits(True),
                               "raw", "BGRX", 0, 1)
        px0, py0, px1, py1 = win32gui.GetWindowRect(page)
        return img.crop((max(0, px0 - x0), max(0, py0 - y0), min(img.width, px1 - x0),
                         min(img.height, py1 - y0))).copy()
    finally:
        mem.DeleteDC()
        dc.DeleteDC()
        win32gui.ReleaseDC(h, hdc)
        win32gui.DeleteObject(bmp.GetHandle())


def changed(a, b):
    """바뀐 픽셀의 비율."""
    if a.size != b.size:
        return 1.0
    d = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 24 else 0)
    return d.histogram()[255] / (d.width * d.height)


def settled(h, page, check):
    """스크롤이 멈춘 화면."""
    end = time.time() + SETTLE
    time.sleep(0.15)
    last = grab(h, page)
    while time.time() < end:
        check()
        time.sleep(0.12)
        now = grab(h, page)
        if changed(last, now) < SAME:
            return now
        last = now
    return last


# =====================================
# 스크롤
# =====================================

def wheel(page, notches):
    """본문 쪽(오른쪽)에서 휠을 굴린다. 마우스 커서는 움직이지 않는다."""
    x0, y0, x1, y1 = win32gui.GetWindowRect(page)
    x, y = x0 + (x1 - x0) * 65 // 100, y0 + (y1 - y0) // 2
    pos = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    delta = win32con.WHEEL_DELTA * (1 if notches > 0 else -1)
    for _ in range(abs(notches)):
        win32gui.PostMessage(page, win32con.WM_MOUSEWHEEL, (delta & 0xFFFF) << 16, pos)


def roll(h, page, notches, before, check):
    """휠을 굴리고, 움직이기 시작해서 멈출 때까지 기다린 화면."""
    wheel(page, notches)
    end = time.time() + 1.5
    while time.time() < end and changed(before, grab(h, page)) < SAME:
        check()
        time.sleep(0.08)
    return settled(h, page, check)


def moved(a, b, limit=0.9):
    """a에서 b로 몇 픽셀 올라갔는지. 알 수 없으면 None."""
    w, h = a.size
    # 고정된 목차와 제목줄에 끌려가지 않게 바뀐 영역만 비교한다
    box = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box:
        return 0
    x0, x1 = box[0], box[2]
    a, b = (i.convert("L").crop((x0, 0, x1, h)).resize((120, h), Image.BOX) for i in (a, b))
    top, best, at = h // 6, None, None
    for s in range(4, int(h * limit)):
        rows = h - s - top
        if rows < h * 0.08:
            break
        d = ImageChops.difference(a.crop((0, top + s, 120, h)), b.crop((0, top, 120, h - s)))
        v = ImageStat.Stat(d).mean[0]
        if best is None or v < best:
            best, at = v, s
    base = ImageStat.Stat(ImageChops.difference(a, b)).mean[0]
    return at if best is not None and best < base * 0.3 else None


def bring_up(h):
    """가려진 Chrome은 화면을 그리지 않으므로 맨 앞으로 올린다. 키보드 초점은 옮기지 않는다."""
    flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
    top = bool(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST)
    win32gui.SetWindowPos(h, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
    if not top:
        win32gui.SetWindowPos(h, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, flags)
    time.sleep(0.4)


def wait_page(h, check=lambda: None, sec=12):
    """웹페이지 영역. 막 열려 비어 있으면 잠시 기다린다."""
    end = time.time() + sec
    while True:
        page = page_window(h)
        if page:
            lo_hi = grab(h, page).resize((200, 150), Image.BOX).getextrema()
            if max(b - a for a, b in lo_hi) >= 16:
                return page
        if time.time() > end:
            raise NoWindow(BLOCKED)
        check()
        time.sleep(0.3)


def scroll_frames(h, check=lambda: None, on_step=lambda n: None):
    """맨 위로 간 뒤 끝까지 내리며 찍은 화면들."""
    bring_up(h)
    page = wait_page(h, check)
    title = win32gui.GetWindowText(h)
    if visible(page) < 0.3:
        raise NoWindow("글을 연 브라우저 창이 다른 창에 가려져 있습니다. 보이게 놓은 뒤 다시 누르세요.\n"
                       "(나란히 배치를 켜면 편합니다)")
    place = win32gui.GetWindowRect(page)
    now = grab(h, page)
    if now.width < 200 or now.height < 150:
        raise ValueError("브라우저 창이 너무 작습니다.")
    for _ in range(60):  # 맨 위로
        check()
        top = roll(h, page, 12, now, check)
        if changed(now, top) < SAME:
            break
        now = top
    # 휠 한 칸에 움직이는 거리는 설정마다 다르므로 먼저 한 칸을 굴려 잰다
    first = roll(h, page, -1, top, check)
    if changed(top, first) < SAME:
        first = roll(h, page, -1, top, check)
        if changed(top, first) < SAME:
            return [top], True  # 스크롤이 없는 짧은 글
    per = moved(top, first) or first.height * 0.3
    notches = max(1, int(first.height * STEP / per))
    frames, ended = [top, first], False
    while len(frames) < MAX_FRAMES:
        check()
        on_step(len(frames))
        now = roll(h, page, -notches, frames[-1], check)
        if changed(frames[-1], now) < SAME:
            now = roll(h, page, -notches, frames[-1], check)  # 정말 끝인지 한 번 더 확인
        if win32gui.GetWindowText(h) != title:
            raise ValueError("캡처하는 동안 탭이 바뀌어 멈췄습니다.")
        if now.size != frames[-1].size or win32gui.GetWindowRect(page) != place:
            raise Resized("캡처하는 동안 창 크기가 바뀌어 멈췄습니다.")
        if changed(frames[-1], now) < SAME:
            ended = True
            break
        far = moved(frames[-1], now)
        if notches > 1 and far and far > now.height * 0.8:
            notches = max(1, notches // 2)  # 예상보다 많이 움직이면 다음부터 줄인다
        frames.append(now)
    wheel(page, 400)  # 맨 위로 되돌림
    return frames, ended


def body_area(frames):
    """스크롤할 때 움직인 영역만 남긴다. 고정된 왼쪽 목차와 위쪽 제목줄이 빠진다."""
    w, h = frames[0].size
    if len(frames) < 2:
        return (0, 0, w, h)
    diffs = [ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 24 else 0)
             for a, b in zip(frames, frames[1:])]

    def often(profiles):
        """화면마다의 변화량 중 가운데 값. 한 번만 흔들린 부분은 빠진다."""
        return [sorted(v)[(len(v) - 1) // 2] for v in zip(*profiles)]
    cols = often([list(d.resize((w, 1), Image.BOX).getdata()) for d in diffs])
    live = [x for x in range(w - round(w * 0.015)) if cols[x] > 4]
    if not live:
        return (0, 0, w, h)
    # 가장 넓은 덩어리(본문)를 고른다. 글자 사이 여백은 이어진 것으로 본다.
    gap, runs, start = max(24, w // 30), [], live[0]
    for a, b in zip(live, live[1:] + [None]):
        if b is None or b - a > gap:
            runs.append((start, a))
            start = b
    x0, x1 = max(runs, key=lambda r: r[1] - r[0])
    rows = often([list(d.crop((x0, 0, x1 + 1, h)).resize((1, h), Image.BOX).getdata()) for d in diffs])
    y0 = next((y for y in range(h) if rows[y] > 2), 0)
    return (max(0, x0 - 12), y0 if y0 < h * 0.3 else 0, min(w, x1 + 13), h)


# =====================================
# OCR
# =====================================

OCR_PS = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
[void][Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function W($o,$t){$k=$as.MakeGenericMethod($t).Invoke($null,@($o));$k.Wait()|Out-Null;$k.Result}
$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]::new('ko'))
if(-not $e){throw 'NO_KO'}
foreach($p in (Get-ChildItem -LiteralPath $env:OCR_DIR -Filter *.png|Sort-Object Name)){
 $done=Join-Path $env:OCR_DIR ($p.BaseName+'.json')
 if(Test-Path -LiteralPath $done){continue}
 $f=W ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p.FullName)) ([Windows.Storage.StorageFile])
 $s=W ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
 $d=W ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $b=W ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
 $r=W ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
 $lines=@()
 foreach($l in $r.Lines){$y0=1e9;$y1=0;$x0=1e9;foreach($w in $l.Words){$q=$w.BoundingRect;$y0=[Math]::Min($y0,$q.Y);$y1=[Math]::Max($y1,$q.Y+$q.Height);$x0=[Math]::Min($x0,$q.X)}
  $lines+=@{t=$l.Text;x=$x0;y=$y0;b=$y1}}
 $s.Dispose(); $b.Dispose()
 $j=ConvertTo-Json -InputObject @($lines) -Depth 4 -Compress
 [IO.File]::WriteAllText($done+'.part',$j,(New-Object Text.UTF8Encoding $false))
 Move-Item -LiteralPath ($done+'.part') -Destination $done -Force
}
"""


STALL = 90       # 한 장을 읽는 데 이보다 오래 걸리면 멈춘 것으로 본다(초)
OCR_WIDTH = 2400  # 작은 글씨는 키워야 잘 읽히지만 너무 크면 느리다


def ocr(images, check=lambda: None, on_process=lambda kill: None, on_step=lambda n, total: None):
    """그림마다 [(글, 왼쪽, 위, 아래)] 목록. 좌표는 원래 그림 기준.

    장마다 결과를 파일로 남긴다. 한 장에서 오래 멈추면 남은 장만 한 번 더 읽는다.
    """
    with tempfile.TemporaryDirectory(prefix="viewer_ocr_", ignore_cleanup_errors=True) as d:
        d, scales = Path(d), []
        for n, img in enumerate(images):
            k = max(1.0, min(2.0, OCR_WIDTH / img.width, 9500 / max(img.size)))
            k = min(k, 9500 / max(img.size))
            scales.append(k)
            img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS).save(d / f"{n:04d}.png")
        check()
        code = base64.b64encode(OCR_PS.encode("utf-16-le")).decode()
        total = len(images)
        for attempt in range(2):
            p = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
                env={**os.environ, "OCR_DIR": str(d)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            on_process(p.kill)
            err, last, seen = [], time.monotonic(), -1
            reader = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
            reader.start()
            try:
                while p.poll() is None:
                    time.sleep(0.25)
                    check()
                    done = len(list(d.glob("*.json")))
                    if done != seen:
                        seen, last = done, time.monotonic()
                        on_step(done, total)
                    elif time.monotonic() - last > STALL:
                        break
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            reader.join(5)
            check()
            done = len(list(d.glob("*.json")))
            on_step(done, total)
            if done == total:
                break
            if b"NO_KO" in b"".join(e or b"" for e in err):
                raise ValueError("Windows에 한국어 OCR이 없습니다. 설정 → 언어에서 한국어를 추가하세요.")
            if attempt:
                raise ValueError(f"글자 인식이 멈췄습니다. ({done}/{total}장까지 읽음) 잠시 뒤 다시 시도하세요.")
        out = []
        for n, k in enumerate(scales):
            lines = json.loads((d / f"{n:04d}.json").read_text(encoding="utf-8-sig") or "[]")
            if isinstance(lines, dict):
                lines = [lines]
            out.append([(x["t"], x["x"] / k, x["y"] / k, x["b"] / k) for x in lines or []])
    return out


# =====================================
# 이어붙이기
# =====================================

def stitch(frames):
    """움직인 거리만큼 새로 나온 아랫부분만 이어 붙인다. → (긴 그림들, 이어지지 않은 곳의 수)"""
    x0, y0, x1, y1 = body_area(frames)
    parts, breaks = [[frames[0].crop((x0, y0, x1, y1))]], 0
    steps = [moved(a, b) for a, b in zip(frames, frames[1:])]
    # 두 번째 칸부터는 같은 칸 수를 굴렸으므로 이동량도 같아야 한다 (마지막은 짧을 수 있음)
    middle = sorted(m for m in steps[1:-1] if m)
    usual = middle[len(middle) // 2] if len(middle) >= 2 else None
    for k, (b, m) in enumerate(zip(frames[1:], steps)):
        if m == 0:
            continue
        last = k == len(steps) - 1
        if usual and k and m and abs(m - usual) > usual * 0.06 and not (last and m < usual):
            breaks += 1  # 이동량이 어긋남: 빠졌을 수 있으니 알린다
        if m is None:
            breaks += 1
            parts.append([b.crop((x0, y0, x1, y1))])  # 이어지는지 모르면 통째로 따로 둔다
        else:
            parts[-1].append(b.crop((x0, max(y0, y1 - m), x1, y1)))
    out = []
    for group in parts:
        tall = Image.new("RGB", (x1 - x0, sum(g.height for g in group)), "white")
        y = 0
        for g in group:
            tall.paste(g, (0, y))
            y += g.height
        out.append(tall)
    return out, breaks


def slices(img, size=1400):
    """글자가 잘리지 않게 빈 줄에서 나눈다."""
    gray, out, y = img.convert("L"), [], 0
    while img.height - y > size:
        cut, run = y + size, 0
        for r in range(y + size, y + size // 2, -1):
            lo, hi = gray.crop((0, r, gray.width, r + 1)).getextrema()
            run = run + 1 if hi - lo < 16 else 0
            if run >= 4:
                cut = r + 2
                break
        out.append(img.crop((0, y, img.width, cut)))
        y = cut
    return out + [img.crop((0, y, img.width, img.height))]


def capture_images(title, check=lambda: None, on_text=lambda s: None):
    """글 제목과 맞는 창을 캡처해 이어 붙인다. → (긴 그림들, 안내)"""
    h = select_window(title)
    on_text("브라우저 화면을 캡처하는 중... 끝날 때까지 그 창을 건드리지 마세요.")
    step = lambda n: on_text(f"브라우저 화면을 캡처하는 중... {n}장")  # noqa: E731
    try:
        frames, ended = scroll_frames(h, check, step)
    except Resized:  # 알림 줄이 나타나거나 사라진 경우. 한 번만 다시 시도한다.
        time.sleep(1.5)
        frames, ended = scroll_frames(h, check, step)
    images, breaks = stitch(frames)
    notes = []
    if not ended:
        notes.append(f"글이 길어 앞 {len(frames)}장까지만 읽음")
    if breaks:
        notes.append(f"이어붙임이 불확실한 곳 {breaks}곳")
    return images, ", ".join(notes)


def save_png(images, path):
    """그림이 여러 개로 나뉘면 이름 뒤에 번호를 붙인다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for n, img in enumerate(images, 1):
        target = path if n == 1 else path.with_name(f"{path.stem}_{n}.png")
        tmp = target.with_suffix(".part")
        img.save(tmp, "PNG")
        tmp.replace(target)


def save_pdf(images, path):
    """A4 비율로 나눠 여러 쪽 PDF로 저장한다. (글자가 아닌 그림으로 된 PDF)"""
    pages = []
    for img in images:
        w, size = img.width + 80, int((img.width + 80) * 297 / 210)
        for part in slices(img, size - 80):
            page = Image.new("RGB", (w, size), "white")
            page.paste(part, (40, 40))
            pages.append(page)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    pages[0].save(tmp, "PDF", save_all=True, append_images=pages[1:], quality=92,
                  resolution=pages[0].width / 8.27)
    tmp.replace(path)


def read_images(images, check=lambda: None, on_process=lambda kill: None, on_text=lambda s: None):
    parts = [s for img in images for s in slices(img)]
    step = lambda n, total: on_text(f"글자를 읽는 중... {n}/{total}장")  # noqa: E731
    return "\n".join(t for page in ocr(parts, check, on_process, step)
                     for t, _, _, _ in sorted(page, key=lambda v: (v[2], v[1])))


def capture_text(title, check=lambda: None, on_text=lambda s: None, on_process=lambda kill: None,
                 save=False):
    """글 제목과 맞는 창을 캡처해 글자를 뽑는다. → (글, 안내)"""
    images, note = capture_images(title, check, on_text)
    if save:
        save_png(images, SAVE_DIR / f"{safe_name(title, 60)}_{datetime.now():%Y%m%d_%H%M%S}.png")
    on_text("글자를 읽는 중...")
    return read_images(images, check, on_process, on_text), note


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if a != "--save"]
    if not args:
        print(__doc__)
        return 1
    try:
        text, note = capture_text(args[0], on_text=lambda s: print(s, file=sys.stderr),
                                  save="--save" in sys.argv)
    except ValueError as e:
        print(f"오류: {e}")
        return 1
    print(text)
    if note:
        print(f"({note})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    sys.exit(main())
