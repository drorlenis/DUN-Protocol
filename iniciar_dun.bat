@echo off
title DUN Wallet & Nodo Oficial
echo Instalando motores criptograficos poscuanticos...
pip install flask mnemonic pqcrypto cryptography waitress requests
echo Iniciando Nodo DUN...
start http://127.0.0.1:5000
python DUN_Final.py
pause
