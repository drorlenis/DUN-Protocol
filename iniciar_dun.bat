@echo off
title DUN Wallet, Nodo y Explorador Oficial
echo Instalando motores criptograficos poscuanticos...
pip install flask mnemonic pqcrypto cryptography waitress requests
echo Iniciando Explorador Mempool (puerto 5001) y Nodo DUN (puerto 5000)...
start /B python mempool_dun.py
timeout /t 2 >nul
start http://127.0.0.1:5000
start http://127.0.0.1:5001
python DUN_Final.py
pause
