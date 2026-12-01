import _env
import sys, json, time, tempfile, shutil, threading, urllib.request, re

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import onetab, viewer
from cdp import Browser
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b = f"<title>{self.path}</title>".encode()
        self.send_response(200); self.send_header("Content-Type","text/html"); self.end_headers(); self.wfile.write(b)
    def log_message(self,*a): pass
s = ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
base = f"http://localhost:{s.server_port}"   # 연결 탭(127.0.0.1)과 다른 출처
launched = []
onetab.webbrowser.open = launched.append
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    out = Path(d)/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json"))
    (out/'viewer_option.json').unlink(missing_ok=True)
    v = viewer.Viewer(out); v.update()
    for i, it in enumerate(v.items): it["url"] = f"{base}/{i}"
    v.one.set(True); v.save_option()
    v.select(0); v.open_selected()
    assert len(launched) == 1 and launched[0].startswith("http://127.0.0.1")
    with Browser(Path(d)/"profile", scale=1) as b:
        def pump(sec=1.0):
            e = time.time()+sec
            while time.time()<e: v.update(); time.sleep(.02)
        def pages(): return [t["url"] for t in b.call("Target.getTargets")["targetInfos"] if t["type"]=="page"]
        b.goto(launched[0]); pump(2)
        print("안내:", v.notice.cget("text")); assert v.notice.cget("text")
        r = b.js("(()=>{const r=document.querySelector('#go').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
        for t in ("mousePressed","mouseReleased"):
            b.call("Input.dispatchMouseEvent", type=t, x=r[0], y=r[1], button="left", clickCount=1)
        pump(2); assert base+"/0" in pages(), pages(); assert not v.notice.cget("text")
        for n in (1,2,40):
            v.select(n); v.open_selected(); pump(1.5)
            t0=time.time(); p=pages()
            while f'{base}/{n}' not in p and time.time()-t0<8: pump(.2); p=pages()
            print('nav', n, 'extra wait', round(time.time()-t0,2), p if len(p)!=2 else '')
            assert len(p)==2 and f'{base}/{n}' in p, p
        assert len(launched)==1
        print("탭 2개 유지(연결 탭 + 글 탭):", len(pages()))
        tid = next(t["targetId"] for t in b.call("Target.getTargets")["targetInfos"] if t["url"]==base+"/40")
        b.call("Target.closeTarget", targetId=tid); pump(1)
        v.select(5); v.open_selected(); pump(1.5); assert v.notice.cget("text"); print("글 탭 닫힘 감지 OK")
    pump_end = time.time()+4
    while time.time()<pump_end: v.update(); time.sleep(.05)
    v.select(6); v.open_selected(); assert len(launched)==2, launched; print("연결 탭 닫힘 후 재연결 OK")
    v.destroy()
    v = viewer.Viewer(out); assert v.one.get(); v.one.set(False); v.select(0); v.open_selected()
    assert launched[-1]==v.items[0]["url"]; print("옵션 저장/해제 OK"); v.destroy()
print("ALL OK")