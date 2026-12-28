@echo off
pip install -r requirements.txt
start "DUN Mempool" python mempool_dun.py
start "DUN Nodo" python DUN_Final.py
timeout /t 3 /nobreak >nul
start http://127.0.0.1:5000