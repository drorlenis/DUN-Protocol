

## Nodo Semilla Comunitario (Multi-Seed P2P & Capa 2)
Cualquier desarrollador o minero con un servidor Linux/VPS puede aportar descentralizacion e independencia de servidores centrales levantando un nodo semilla publico:
```bash
curl -sSL https://raw.githubusercontent.com/drorlenis/DUN-Protocol/main/instalar_dun_linux.sh | bash
URL_NODO_PUBLICO=https://tu-nodo-publico.com python3 DUN_Final.py
```
- **Endpoints Capa 2 (`L2-Ready`):** `/api/pares` (descubrimiento P2P), `/api/bloques_desde?indice=N` (sincronizacion incremental -99% ancho de banda) y `/api/htlc/crear` (contratos Hash Time-Locked SHA3-512).
- **Cuenta Oficial X:** [@DUNprotocol](https://x.com/DUNprotocol)


## Escala Logaritmica de Dificultad y Mineria Justa en PC
A diferencia de blockchains desplazadas por granjas ASIC, Dinero Universal (DUN v3.0) protege la mineria domestica mediante tres mecanismos matematicos:
- **Escala Logaritmica (`3 + log10(nodos)`):** `Dif 3` (1-9 nodos), `Dif 4` (10-99 nodos), `Dif 5` (100-999 nodos), `Dif 6` (1,000-9,999 nodos), evitando saltos explosivos de dificultad.
- **Carril Unico 100% PC (`Scrypt` memory-hard):** Todas las computadoras compiten en igualdad de condiciones (50 DUN/bloque).
- **Enfriamiento Anti-Monopolio (`k_cool`):** Reparte turnos entre los distintos mineros activos para impedir que un solo actor acapare bloques consecutivos.
