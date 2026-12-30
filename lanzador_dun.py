import os, threading, webbrowser
from waitress import serve
import DUN_Final, mempool_dun

def _run_explorer():
    serve(mempool_dun.app, host="0.0.0.0", port=5001, threads=4)

def _run_render_port():
    rp = int(os.environ.get("PORT", 10000))
    if rp not in (5000, 5001):
        serve(DUN_Final.app, host="0.0.0.0", port=rp, threads=2)

if __name__ == "__main__":
    print("=== NODO DUN (5000/10000) + EXPLORADOR MEMPOOL (5001) ACTIVO ===")
    threading.Thread(target=_run_explorer, daemon=True).start()
    threading.Thread(target=_run_render_port, daemon=True).start()
    if os.name == "nt":
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    serve(DUN_Final.app, host="0.0.0.0", port=5000, threads=4)
