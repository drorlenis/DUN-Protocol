import os, threading, webbrowser
from waitress import serve
import DUN_Final, mempool_dun

def _run_explorer():
    serve(mempool_dun.app, host=os.environ.get("HOST_MEMPOOL", "0.0.0.0"), port=5001, threads=16)

if __name__ == "__main__":
    print("=== NODO DUN COMPLETO (5000) + EXPLORADOR MEMPOOL (5001) ACTIVO ===")
    threading.Thread(target=_run_explorer, daemon=True).start()
    if os.name == "nt": if os.name == "nt": threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    serve(DUN_Final.app, host=os.environ.get("HOST_DUN", "0.0.0.0"), port=int(os.environ.get("PUERTO_DUN", 5000)), threads=16)
