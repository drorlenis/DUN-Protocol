@echo off
title NODO DINERO UNIVERSAL (DUN)
pip install -r requirements.txt >nul 2>&1
start "Explorador Mempool" /MIN python mempool_dun.py
start "" http://127.0.0 DUN_Final.py
pause
