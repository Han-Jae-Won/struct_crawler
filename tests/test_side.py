import _env
import sys, time, json, tempfile, threading, subprocess

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import win32gui, onetab, viewer, desktop
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b=b"<title>local</title>"; self.send_response(200); self.send_header("Content-Type","text/html"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self,*a): pass
s=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
real=subprocess.Popen; procs=[]
def popen(a,**k): p=real(a,**k); procs.append(p); return p
onetab.subprocess.Popen=popen
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    t=Path(t).resolve(); onetab.SOLO_PROFILE=t/"profile"; d=t/"output"/"x"/"b"; d.mkdir(parents=True)
    (d/"index.json").write_text(json.dumps({"book":"b","items":[{"title":"a","url":f"http://localhost:{s.server_port}/1"}]}),encoding="utf-8")
    v=viewer.Viewer(t/"output"); v.update(); assert desktop.browser_window(onetab.SOLO_PROFILE) is None
    try:
        v.side.set(True); v.toggle_side(); assert "켜세요" in v.auto_info.cget("text")
        v.solo.set(True); v.toggle_one(); v.select(0); v.open_selected()
        e=time.time()+15
        while time.time()<e and not desktop.browser_window(onetab.SOLO_PROFILE): v.update(); time.sleep(.05)
        e=time.time()+2
        while time.time()<e: v.update(); time.sleep(.05)
        def rects(): return win32gui.GetWindowRect(int(v.wm_frame(),16)), win32gui.GetWindowRect(desktop.browser_window(onetab.SOLO_PROFILE))
        l,r=rects(); print(l,r); assert abs(r[2]-l[0])<=4 and abs(l[1]-r[1])<=4 and abs(l[3]-r[3])<=4; print("뜰 때 자동 배치 OK")
        win32gui.ShowWindow(desktop.browser_window(onetab.SOLO_PROFILE),3); v.state("zoomed"); v.update(); time.sleep(.5)
        assert v.arrange(); e=time.time()+1
        while time.time()<e: v.update(); time.sleep(.05)
        l,r=rects(); print(l,r); assert abs(r[2]-l[0])<=4; print("최대화 상태에서 배치 OK")
    finally:
        v.destroy()
        for p in procs: p.kill()
print("ALL OK")