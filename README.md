# Dinero Universal (DUN)

Red P2P poscuantica bajo **Licencia MIT**.

- **Portal Oficial:** https://dinerouniversal.org | **Windows (.EXE):** https://github.com/drorlenis/DUN-Protocol/releases/latest
- **SHA-256 Win64:** aaa6605d1a034c50e500ab7b3fe9a31448d325a6ef17c5d54d987d4bfc44b73d
- **Linux / Ubuntu:** `curl -sSL https://raw.githubusercontent.com/drorlenis/DUN-Protocol/main/instalar_dun_linux.sh | bash`
- **Nodo Comunitario:** `export URL_NODO_PUBLICO="https://tu-dominio.com" && python3 lanzador_dun.py`


## Como funciona el Consenso P2P (Modo Simple y Desarrolladores)

- **Para Cualquier Persona:** Cada computadora que ejecuta el nodo DUN conserva su propia copia completa del libro contable desde el Bloque Genesis `#0` (`000e025e...`). Todas las computadoras verifican las operaciones al mismo tiempo y rechazan automaticamente cualquier intento de falsificacion, igual que Bitcoin. 100% Nodos Completos en computadora (Windows / Linux) con recompensa integra de 50 DUN/bloque, Halving cada 210,000 bloques y Scrypt Memory-Hard PoW.
- **Para Desarrolladores:** Cada Full Node (`DUN_Final.py`) mantiene su base `SQLite WAL` (`cadena_dun.db`) y valida de forma autonoma firmas poscuanticas **ML-DSA-65** / **ECDSA P-256**, `tx_nonce` anti-replay, dificultad PoW dinamica por carril (`50% ASIC / 35% PC / 15% Movil`), Staking O(1) cero-inflacion y techo de **21,000,000 DUN**, convergiendo por cadena valida mas larga.
