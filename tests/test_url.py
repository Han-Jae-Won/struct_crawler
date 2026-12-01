import _env
import sys, time, json, tempfile, shutil, threading

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import viewer, url_index as ui, index_import as ii
hits=[]; robots=(200,"User-agent: *\nDisallow: /private\n")
PAGE='<title>문서</title><nav><a href="/home">홈</a></nav><aside class="sidebar"><ul><li><a href="/1">하나</a><ul><li><a href="2#x">둘</a></li></ul></li><li><a href="/3">셋</a></li><li><a href="/1#dup">중복</a></li><li><a href="/private/x">비공개</a></li><li><a href="https://other.test/">외부</a></li><li><a href="/f.pdf">파일</a></li></ul></aside><p><a href="/z">본문</a></p>'
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append((self.path,self.headers["User-Agent"])); code,body,loc=200,PAGE,None
        if self.path=="/robots.txt": code,body=robots
        elif self.path=="/deny": code,body=403,""
        elif self.path=="/out": code,body,loc=302,"","https://wikidocs.net/book/1"
        elif self.path=="/empty": body="<p>x</p>"
        self.send_response(code); self.send_header("Content-Type","text/html; charset=utf-8")
        if loc: self.send_header("Location",loc)
        self.end_headers(); self.wfile.write(body.encode())
    def log_message(self,*a): pass
s=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=s.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{s.server_port}"
d=ui.fetch_index(base+"/docs")
assert [(i["title"],i["url"],i["depth"]) for i in d["items"]]==[("하나",base+"/1",0),("둘",base+"/2",1),("셋",base+"/3",0)], d
assert [h[0] for h in hits]==["/robots.txt","/docs"] and all(h[1]=="struct-crawler" for h in hits); print("목차 생성, 한 페이지만 요청 OK")
def fails(u, word):
    try: ui.fetch_index(u)
    except ValueError as e: assert word in str(e),(u,e); return
    raise AssertionError(u)
fails(base+"/private/a","robots"); assert hits[-1][0]=="/robots.txt"
n=len(hits); fails(base+"/deny","403"); assert len(hits)==n+2
fails(base+"/out","다른 사이트"); fails(base+"/empty","찾지 못")
robots=(403,""); n=len(hits); fails(base+"/docs","robots"); assert len(hits)==n+1
robots=(404,""); assert len(ui.fetch_index(base+"/docs")["items"])==4
n=len(hits); fails("https://wikidocs.net/book/1","거부"); fails("file:///c:/a","http"); fails("abc","http"); assert len(hits)==n; print("robots/거부/이동/빈 페이지/잘못된 주소 OK")
robots=(200,""); opened=[]; viewer.webbrowser.open=opened.append
with tempfile.TemporaryDirectory() as t:
    out=Path(t)/"output"; shutil.copytree(viewer.OUTPUT, out, ignore=shutil.ignore_patterns("19104_*","reading.json")); (out/"viewer_option.json").unlink(missing_ok=True)
    old={p:p.read_bytes() for p in out.rglob("index.json")}
    v=viewer.Viewer(out); v.update()
    asked=[]; v.ask_start=lambda data:(asked.append(data), v.import_index(data,2))
    v.url.set(base+"/docs"); v.make_index(); e=time.time()+5
    while not asked and time.time()<e: v.update(); time.sleep(.02)
    assert len(v.items)==3 and v.items[0]["title"]=="둘" and "127.0.0.1" in str(v.path); print("뷰어 생성+시작 글 OK")
    v.url.set("https://wikidocs.net/book/22343"); n=len(hits); v.make_index(); v.update()
    assert opened==["https://wikidocs.net/book/22343"] and "Ctrl+S" in v.notice.cget("text") and len(hits)==n; print("위키독스: 브라우저로 열고 안내 OK")
    v.url.set(base+"/deny"); v.make_index(); e=time.time()+3
    while "403" not in v.notice.cget("text") and time.time()<e: v.update(); time.sleep(.02)
    assert "403" in v.notice.cget("text") and str(v.b_url["state"])=="normal"
    assert all(p.read_bytes()==b for p,b in old.items()); v.destroy()
print("ALL OK")