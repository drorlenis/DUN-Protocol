import os, socket, threading, webbrowser
from waitress import serve
import DUN_Final, mempool_dun

def _puerto_en_uso(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", p)) == 0

if __name__ == "__main__":
    if _puerto_en_uso(5000):
        if os.name == "nt": webbrowser.open("http://127.0.0.1:5000")
        raise SystemExit(0)
    threading.Thread(target=lambda: serve(mempool_dun.app, listen="*:5001", threads=4), daemon=True).start()
    rp = int(os.environ.get("PORT", 10000))
    if rp not in (5000, 5001):
        threading.Thread(target=lambda: serve(DUN_Final.app, listen=f"*:{rp}", threads=2), daemon=True).start()
    if os.name == "nt": threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    serve(DUN_Final.app, listen="*:5000", threads=4)
