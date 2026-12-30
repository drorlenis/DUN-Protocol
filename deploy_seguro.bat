@echo off
cd /d C:\Users\drorl\DUN-Protocol
python respaldar_cadena.py || exit /b 1
python -m py_compile DUN_Final.py mempool_dun.py lanzador_dun.py || exit /b 1
git add -A && git commit -m "Actualizacion blindada con cadena en vivo" && git push mirror main
pause
