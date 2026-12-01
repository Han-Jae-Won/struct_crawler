import _env
import sys, time, json, tempfile, shutil, threading, subprocess, urllib.request

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import onetab, viewer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b=f"<title>{self.path}</title>".encode(); self.send_response(200); self.send_header("Content-Type","text/html"); self.send_header("Content-Length",str(len(b))); self.end_headers()
        try: self.wfile.write(b)
        except OSError: pass
    def log_message(self,*a): pass
s=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
base=f"http://localhost:{s.server_port}"
def nope(u): raise AssertionError("기본 브라우저가 열림 "+u)
onetab.webbrowser.open=nope; viewer.webbrowser.open=nope
real=subprocess.Popen; cmds=[]; procs=[]
def popen(a,**k):
    cmds.append(list(a)); p=real(a[:-1]+["--remote-debugging-port=0",a[-1]],**k); procs.append(p); return p  # 테스트 관찰용 포트
onetab.subprocess.Popen=popen
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    t=Path(t); onetab.SOLO_PROFILE=t/"profile"; out=t/"output"; shutil.copytree(viewer.OUTPUT,out,ignore=shutil.ignore_patterns("19104_*","reading.json")); (out/"viewer_option.json").unlink(missing_ok=True)
    v=viewer.Viewer(out); v.update()
    for i,it in enumerate(v.items): it["url"]=f"{base}/{i}"
    def pump(x):
        e=time.time()+x
        while time.time()<e: v.update(); time.sleep(.02)
    def pages():
        port=int((onetab.SOLO_PROFILE/"DevToolsActivePort").read_text().split()[0])
        return [x["url"] for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")) if x["type"]=="page"]
    def until(f,sec=15):
        e=time.time()+sec
        while time.time()<e:
            pump(.2)
            try:
                if f(): return True
            except OSError: pass
        return False
    try:
        v.solo.set(True); v.toggle_one()
        v.select(0); v.open_selected(); v.select(1); v.open_selected()
        assert len(cmds)==1 and not any("remote-debugging" in a or "automation" in a for a in cmds[0]); print("전용 창 1회만 실행, 자동화 연결 없음 OK")
        assert until(lambda: base+"/1" in pages()), pages(); print("버튼 없이 글 열림 OK", len(pages()))
        for n in (2,3,30):
            v.select(n); v.open_selected(); ok=until(lambda: base+f"/{n}" in pages(),8); T=v.tabs[True]; ok or print("FAIL n",n,"seq",T.seq,"claimed",T.claimed,"clients",T.clients,"launches",len(cmds)); assert ok, pages(); assert len([p for p in pages() if p.startswith(base)])==1, pages()
        print("같은 탭 재사용 OK"); assert not v.notice.cget("text")
        procs[0].terminate(); procs[0].wait(10); pump(6)
        v.select(5); v.open_selected(); assert until(lambda: base+"/5" in pages()), "재실행 실패"; assert len(cmds)==2; print("창을 닫은 뒤 다시 열림 OK")
        for x in v.tabs.values(): x.server.shutdown(); x.server.server_close()
        v.destroy(); v=viewer.Viewer(out); assert v.solo.get(); print("옵션 저장 OK"); 
        onetab.find_chrome=lambda: (_ for _ in ()).throw(viewer.CDPError("없음"))
        v.select(0); v.open_selected(); assert "열지 못" in v.notice.cget("text"); print("Chrome 없음 안내 OK"); v.destroy()
    finally:
        for p in procs:
            if p.poll() is None: subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],capture_output=True) if False else p.kill()
print("ALL OK")