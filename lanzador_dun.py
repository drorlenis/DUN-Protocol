import os, socket, threading, webbrowser
from waitress import serve

_LOCK_SOCK = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    _LOCK_SOCK.bind(("127.0.0.1", 49999))
except OSError:
    if os.name == "nt":
        webbrowser.open("http://127.0.0.1:5000")
    os._exit(0)

import DUN_Final, mempool_dun

if __name__ == "__main__":
    threading.Thread(target=lambda: serve(mempool_dun.app, listen="*:5001", threads=4), daemon=True).start()
    rp = int(os.environ.get("PORT", 10000))
    if rp not in (5000, 5001):
        threading.Thread(target=lambda: serve(DUN_Final.app, listen=f"*:{rp}", threads=2), daemon=True).start()
    if os.name == "nt":
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    serve(DUN_Final.app, listen="*:5000", threads=4)
