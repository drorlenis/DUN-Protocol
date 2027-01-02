

## Nodo Semilla Comunitario (Multi-Seed P2P & Capa 2)
Cualquier desarrollador o minero con un servidor Linux/VPS puede aportar descentralizacion e independencia de servidores centrales levantando un nodo semilla publico:
```bash
curl -sSL https://raw.githubusercontent.com/drorlenis/DUN-Protocol/main/instalar_dun_linux.sh | bash
URL_NODO_PUBLICO=https://tu-nodo-publico.com python3 DUN_Final.py
```
- **Endpoints Capa 2 (`L2-Ready`):** `/api/pares` (descubrimiento P2P), `/api/bloques_desde?indice=N` (sincronizacion incremental -99% ancho de banda) y `/api/htlc/crear` (contratos Hash Time-Locked SHA3-512).
- **Cuenta Oficial X:** [@DUNprotocol](https://x.com/DUNprotocol)
