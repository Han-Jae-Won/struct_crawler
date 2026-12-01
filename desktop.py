"""Windows 기능: 전역 단축키(F7/F8)와 창 나란히 배치."""
import ctypes
import threading
from ctypes import wintypes

import psutil
import win32api
import win32con
import win32gui
import win32process

MOD_NOREPEAT = 0x4000  # 누르고 있어도 한 번만
KEYS = {1: (0x76, -1), 2: (0x77, 1)}  # F7 이전, F8 다음


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    """마지막 키보드/마우스 입력 뒤 지난 시간."""
    i = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - i.dwTime) & 0xFFFFFFFF) / 1000


class Hotkeys:
    """다른 창을 보고 있어도 F7/F8을 받는다. 한 번 누를 때 on_key(-1 또는 1) 한 번."""

    def __init__(self, on_key):
        self.on_key, self.error, self.tid = on_key, None, None
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self.thread.start()
        ready.wait(5)

    def _run(self, ready):
        user = ctypes.windll.user32
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # 메시지 큐 생성
        got = []
        for i, (vk, _) in KEYS.items():
            if user.RegisterHotKey(None, i, MOD_NOREPEAT, vk):
                got.append(i)
            else:
                self.error = "다른 프로그램이 F7 또는 F8을 쓰고 있습니다."
        if self.error:
            for i in got:
                user.UnregisterHotKey(None, i)
            ready.set()
            return
        ready.set()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == win32con.WM_HOTKEY and msg.wParam in KEYS:
                self.on_key(KEYS[msg.wParam][1])
        for i in got:
            user.UnregisterHotKey(None, i)

    def stop(self):
        if self.thread.is_alive() and self.tid:
            ctypes.windll.user32.PostThreadMessageW(self.tid, win32con.WM_QUIT, 0, 0)
            self.thread.join(3)


def browser_window(profile):
    """전용 프로필로 뜬 Chrome 창의 핸들. 없으면 None."""
    want = f"--user-data-dir={profile}".lower()
    pids = set()
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() not in ("chrome.exe", "msedge.exe"):
            continue
        try:
            cmd = [c.lower() for c in p.cmdline()]
        except psutil.Error:
            continue
        if want in cmd and not any(c.startswith("--type=") for c in cmd):
            pids.add(p.pid)
    found = []

    def each(h, _):
        if (pids and win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h)
                and win32gui.GetClassName(h) == "Chrome_WidgetWin_1"
                and win32process.GetWindowThreadProcessId(h)[1] in pids):
            found.append(h)
    if pids:
        win32gui.EnumWindows(each, None)
    return found[0] if found else None


def placement(h):
    """되돌릴 때 쓸 창 위치. 최소화된 창은 보통 크기로 되돌리도록 기록한다."""
    flags, show, lo, hi, rect = win32gui.GetWindowPlacement(h)
    show = show if show == win32con.SW_SHOWMAXIMIZED else win32con.SW_SHOWNOACTIVATE
    return flags, show, lo, hi, rect


def restore(h, saved, arranged):
    """배치했던 자리에 그대로 있는 창만 되돌린다. 사용자가 옮긴 창은 두고 False."""
    if not win32gui.IsWindow(h) or not same_rect(win32gui.GetWindowRect(h), arranged):
        return False
    win32gui.SetWindowPlacement(h, saved)
    return True


def same_rect(a, b):
    return all(abs(x - y) <= 4 for x, y in zip(a, b))


def side_by_side(viewer, browser, ratio=0.38, min_width=780):
    """뷰어가 있는 모니터에서 브라우저는 왼쪽, 뷰어는 오른쪽에 놓는다."""
    x0, y0, x1, y1 = win32api.GetMonitorInfo(
        win32api.MonitorFromWindow(viewer, win32con.MONITOR_DEFAULTTONEAREST))["Work"]
    w = min(max(int((x1 - x0) * ratio), min_width), (x1 - x0) * 2 // 3)
    flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
    for h, x, width in ((browser, x0, x1 - x0 - w), (viewer, x1 - w, w)):
        if win32gui.GetWindowPlacement(h)[1] != win32con.SW_SHOWNORMAL:
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
        win32gui.SetWindowPos(h, 0, x, y0, width, y1 - y0, flags)
    return (x0, y0, x1, y1), w
