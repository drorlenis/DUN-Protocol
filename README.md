# Dinero Universal (DUN) - Red Descentralizada Poscuantica

Protocolo financiero descentralizado de codigo abierto bajo **Licencia MIT**, disenado para correr libremente en telefonos moviles, computadoras personales y servidores en todo el mundo.

## Caracteristicas Principales

- **Suministro Maximo Inmutable:** 21,000,000 DUN (Halving cada 4 anos / 1,051,200 bloques).
- **Mineria Inclusiva en 3 Carriles:** 40% Telefonos Moviles, 30% Computadoras PC, 30% Equipos ASIC / Rig.
- **Staking Libre Cero-Inflacion:** Retiro parcial o total en cualquier segundo, financiado al 100% por la comision fija de red del **0.01%**.
- **Seguridad Poscuantica:** Firmas digitales **ML-DSA-65** (NIST FIPS 204), usuarios `@alias` unicos e irrepetibles y pagos Escrow protegidos con PIN.
- **Arquitectura Unificada:** Nodo P2P (puerto `5000`) y Explorador Mempool en vivo (puerto `5001`) integrados.

## Como Participar en la Red Mundial

### 1. Telefonos Moviles (Android / iOS)
Abre directamente la aplicacion web progresiva (PWA) sin tiendas ni intermediarios:
- **Wallet y Mineria Movil:** https://dinerouniversal.org 2. Windows 64-bit (Ejecutable Todo-en-Uno)
1. Descarga **`DUN-Node-Win64.exe`** desde la seccion oficial de [Releases](https://github.com).
2. Verifica su integridad **SHA-256**: `ddcea7b27e10e901455a408f57c1e7071bfcde21a90be8e063292088dc3e88c2`
3. Haz doble clic para iniciar el Nodo (`5000`) y el Explorador Mempool (`5001`) automaticamente.

### 3. Linux / Ubuntu (Instalacion en 1 Comando)
```bash
curl -sSL https://githubusercontent.com | bash
```

### 4. Operar un Nodo Publico Comunitario (Descentralizacion P2P)
Cualquier servidor con IP o dominio publico puede unirse como nodo par para fortalecer la red mundial definiendo su URL publica antes de iniciar:
```bash
export URL_NODO_PUBLICO="https://tu-nodo-publico.com"
python3 lanzador_dun.py
```

## Genesis Oficial
`000e025e89d573a4863ec74c0c471a3635e9dc85d7e89637efd42b9c2acea32c`
