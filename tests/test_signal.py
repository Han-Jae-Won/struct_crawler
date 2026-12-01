import _env
import sys, time, socket, threading, urllib.request

import onetab
onetab.webbrowser.open=lambda u: None
T=onetab.OneTab(); from urllib.parse import urlsplit
u=urlsplit(T.control_url)
def conn():
    s=socket.create_connection(("127.0.0.1",u.port)); s.sendall(f"GET {u.path}events HTTP/1.1\r\nHost: x\r\n\r\n".encode()); return s
lost=0
for k in range(20):
    a=conn(); time.sleep(.15); b=conn(); time.sleep(.15); b.settimeout(1.5)
    a.close()                      # 죽은 연결
    T.open(f"http://x/{k}"); buf=b""
    try:
        end=time.time()+2.5
        while b"data:" not in buf:
            if time.time()>end: raise socket.timeout
            buf+=b.recv(4096)
    except socket.timeout: lost+=1
    b.close(); time.sleep(.1)
print("신호 유실", lost, "/ 20")
assert lost == 0
