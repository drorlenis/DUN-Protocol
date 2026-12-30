# BITACORA MAESTRA Y ARQUITECTURA COMPLETA - DINERO UNIVERSAL (DUN)
Fecha de generacion: 2026-12-30 19:21:43

## 1. IDENTIDAD Y PARAMETROS DE CONSENSO (MAINNET v2.0.7)
- Protocolo: Dinero Universal (DUN) - Red P2P Poscuantica (Licencia MIT)
- Bloque Genesis #0 Oficial: 000e025e89d573a4863ec74c0c471a3635e9dc85d7e89637efd42b9c2acea32c
- Suministro Maximo Fijo: 21,000,000 DUN (cero inflacion oculta)
- Tiempo Objetivo por Bloque: 10 minutos (600 segundos)
- Ajuste de Dificultad: Dinamico cada 2,016 bloques
- Ciclo de Halving: Cada 210,000 bloques (4 anos exactos) | Recompensa base inicial: 50 DUN
- Reparto por Carril de Mineria: ASIC 50% (25 DUN) | PC 35% (17.5 DUN) | MOVIL 15% (7.5 DUN)
- Comision de Red: 0.01% (minimo 0.0001 DUN), destinada al Pool Staking O(1) cero-inflacion
- Estado al corte: 133 bloques sellados | 2020.00 DUN emitidos

## 2. CRIPTOGRAFIA Y SEGURIDAD IMPLEMENTADA
- Escritorio (Win64 / Linux): Firmas poscuanticas ML-DSA-65 (FIPS 204) + boveda Fernet AES-256-GCM con PBKDF2-SHA256 (600,000 rondas, retrocompatible con 250k/100k/200k rondas)
- Movil (PWA): Firmas ECDSA P-256 + WebCrypto AES-256-GCM + auto-limpieza de cache (sw.js)
- Proteccion @alias: Firma criptografica vinculada a direccion DUN1_... + bloqueo de colisiones + respaldo cifrado de 16 KB recuperable en cualquier dispositivo
- Anti-Abuso: Rate-limit por IP real (CF-Connecting-IP / X-Forwarded-For), bloqueo de wallet movil en PC (exige nodo de escritorio), ventana Escrow PIN 4 digitos

## 3. USUARIOS Y BOVEDAS REGISTRADAS
- Boveda Principal PC: DUN1_eb3179c4edbeaef7f03fb67c432b13df (archivo cifrado: C:\Users\drorl\DolarSatochi\boveda_soberana_dun.enc)
- Alias en Directorio Local: [('@dinerouniversal', 'DUN1_eb3179c4edbeaef7f03fb67c432b13df')]
- Recuperacion Universal: 1) @alias + Clave de Recuperacion | 2) Archivo boveda_soberana_dun.enc | 3) 24 Palabras Semilla BIP-39

## 4. MAPA COMPLETO DE INFRAESTRUCTURA Y CARPETAS
- Nodo Activo Local (PC): C:\Users\drorl\DolarSatochi (Wallet: http://127.0.0.1:5000 [muestra ultimos 8 bloques] | Mempool: http://127.0.0.1:5001)
- Repositorio Codigo Fuente y Git: C:\Users\drorl\DUN-Protocol -> https://github.com/drorlenis/DUN-Protocol (rama main)
- Ejecutable Windows 64-bit: dist\DUN-Node-Win64.exe -> https://github.com/drorlenis/DUN-Protocol/releases/latest
- Instalador Linux 1-Comando: instalar_dun_linux.sh (descarga DUN_Final.py, mempool_dun.py, lanzador_dun.py y cadena_semilla.db)
- Nodo Semilla Nube 24/7: https://dun-protocol.onrender.com (Explorador publico: https://dun-protocol.onrender.com/mempool)
- Portal Web Oficial y PWA Movil: C:\Users\drorl\DUN_Web -> https://dinerouniversal.org (Cloudflare Pages proyecto late-feather-6b94)
- Respaldo Maestro Fisico: F:\Respaldo_DUN_Protocol_Completo (4 subcarpetas: Codigo, Web, Base de Datos, Ejecutable Win64)

## 5. REGLAS OPERATIVAS PARA FUTURAS ACTUALIZACIONES
1) Antes de hacer git push a GitHub/Render, ejecutar siempre python respaldar_cadena.py (o deploy_seguro.bat) para guardar todos los bloques vivos de Render en cadena_semilla.db.
2) Al editar archivos de C:\Users\drorl\DUN_Web (index.html, wallet.html, sw.js), subir la carpeta en Cloudflare Pages -> late-feather-6b94 -> New deployment.
3) Mantener activo GitHub 2FA (fecha limite: 13 de febrero de 2027) con codigos de recuperacion guardados en F:.
