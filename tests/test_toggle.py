import _env
import sys, time, json, tempfile, threading, subprocess

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import win32gui, onetab, viewer, desktop
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b=b"<title>local</title>"; self.send_response(200); self.send_header("Content-Type","text/html"); self.send_header("Content-Length",str(len(b))); self.end_headers()
        try: self.wfile.write(b)
        except OSError: pass
    def log_message(self,*a): pass
s=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
real=subprocess.Popen; procs=[]
def popen(a,**k): p=real(a,**k); procs.append(p); return p
onetab.subprocess.Popen=popen
bad=[]
def check(name, ok, info=""):
    print("OK  " if ok else "문제", name, info); ok or bad.append(name)
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    t=Path(t).resolve(); onetab.SOLO_PROFILE=t/"profile"; d=t/"output"/"x"/"b"; d.mkdir(parents=True)
    (d/"index.json").write_text(json.dumps({"book":"b","items":[{"title":"a","url":f"http://localhost:{s.server_port}/1"},{"title":"b","url":f"http://localhost:{s.server_port}/2"}]}),encoding="utf-8")
    v=viewer.Viewer(t/"output"); v.update()
    def pump(x):
        e=time.time()+x
        while time.time()<e: v.update(); time.sleep(.03)
    def toggle(on): v.side.set(on); v.toggle_side(); pump(.8)
    vh=lambda: int(v.wm_frame(),16)
    bh=lambda: desktop.browser_window(onetab.SOLO_PROFILE)
    R=win32gui.GetWindowRect
    near=lambda a,b: all(abs(x-y)<=4 for x,y in zip(a,b))
    joined=lambda: abs(R(bh())[2]-R(vh())[0])<=4 and abs(R(vh())[1]-R(bh())[1])<=4
    def open_(n): v.select(n); v.open_selected()
    def wait_browser():
        e=time.time()+15
        while time.time()<e and not bh(): pump(.1)
        pump(2)
    try:
        toggle(True); check("단독 브라우저가 꺼진 채 체크: 켜라고 안내", "단독 브라우저" in v.auto_info.cget("text") and "켜" in v.auto_info.cget("text"), v.auto_info.cget("text"))
        toggle(False); check("해제하면 안내 문구 정리", "나란히" not in v.auto_info.cget("text"), repr(v.auto_info.cget("text")))
        v.solo.set(True); v.toggle_solo(); r0=R(vh()); open_(0); wait_browser(); check("해제 상태로 열면 배치 안 함", near(R(vh()),r0))
        b0=R(bh()); toggle(True); check("열린 뒤 체크하면 배치", joined())
        toggle(False); check("해제하면 뷰어 원위치", near(R(vh()),r0), f"{R(vh())} / 원래 {r0}"); check("해제하면 브라우저 원위치", near(R(bh()),b0), f"{R(bh())} / 원래 {b0}")
        ok=True
        for _ in range(3):
            toggle(True); ok&=joined(); toggle(False); ok&=near(R(vh()),r0) and near(R(bh()),b0)
        check("체크/해제 3회 반복", ok)
        win32gui.ShowWindow(bh(),3); pump(.6); toggle(True); check("브라우저 최대화 상태에서 체크", joined()); toggle(False); check("해제하면 다시 최대화", win32gui.GetWindowPlacement(bh())[1]==3)
        win32gui.ShowWindow(bh(),9); pump(.6); win32gui.ShowWindow(bh(),6); pump(.6); toggle(True); check("브라우저 최소화 상태에서 체크", joined() and not win32gui.IsIconic(bh())); toggle(False); check("해제해도 최소화로 숨기지 않음", not win32gui.IsIconic(bh()))
        toggle(True); win32gui.SetWindowPos(vh(),0,300,120,900,800,0x14); pump(.4); moved=R(vh()); toggle(False); check("배치 뒤 직접 옮긴 창은 건드리지 않음", near(R(vh()),moved), f"{R(vh())} / {moved}")
        toggle(True); v.solo.set(False); v.toggle_solo(); toggle(False); r1=R(vh()); v.side.set(True); v.save_option(); v.solo.set(True); v.toggle_solo(); pump(.8); check("단독 브라우저를 나중에 켜도 배치", joined()); 
        win32gui.SetWindowPos(vh(),0,300,120,900,800,0x14); pump(.4); q=R(vh()); v.one.set(True); v.toggle_one(); pump(.6); check("한 개 탭 체크는 창을 옮기지 않음", near(R(vh()),q)); r2=R(vh()); procs[0].terminate(); pump(6); check("브라우저를 닫은 뒤 해제해도 오류 없음", (toggle(False) is None)); 
        toggle(True); open_(1); wait_browser(); check("다시 열리면 배치", bh() is not None and joined(), f"browser={bh()} viewer={R(vh())} b={R(bh()) if bh() else None} launches={len(procs)} clients={v.tabs[True].clients}")
        v.destroy(); v=viewer.Viewer(t/"output"); v.update(); check("체크 상태 저장", v.side.get())
    finally:
        try: v.destroy()
        except Exception: pass
        for p in procs: p.kill()
        time.sleep(2)
print("문제:", bad if bad else "없음")