from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
try:
    import qrcode
    from PIL import Image
    TIENE_QR = True
except Exception:
    TIENE_QR = False
import base64
import hashlib
import html
import io
import ipaddress
import json
import math
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
import zipfile
from decimal import Decimal, ROUND_DOWN
from urllib.parse import urlparse
import requests
from cryptography.fernet import Fernet
from flask import Flask, request, send_file
from mnemonic import Mnemonic
from pqcrypto.sign.ml_dsa_65 import keygen, sign, verify

def verificar_ml_dsa_65(pub_b, msg, sig_b):
    try:
        res = verify(pub_b, msg, sig_b)
        return res is None or bool(res)
    except Exception:
        return False



from waitress import serve

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024

ARCHIVO_DB = "cadena_dun.db"
ARCHIVO_BOVEDA = "boveda_soberana_dun.enc"
def prep_semilla():
    import sys, shutil, sqlite3
    b = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    src = os.path.join(b, "cadena_semilla.db")
    if not os.path.exists(src): return
    necesita = not os.path.exists(ARCHIVO_DB)
    if not necesita:
        try:
            c = sqlite3.connect(ARCHIVO_DB)
            necesita = c.execute("SELECT COUNT(*) FROM bloques").fetchone()[0] < 1
            c.close()
        except Exception: necesita = True
    if necesita: shutil.copy2(src, ARCHIVO_DB)
prep_semilla()

ARCHIVO_PARES = "pares_dun.json"

# Lista abierta de nodos semilla (IPs publicas o direcciones .onion gratuitas de Tor)
NODOS_SEMILLA_DUN = ["https://dun-protocol.onrender.com"]
HASH_GENESIS_OFICIAL = "000e025e89d573a4863ec74c0c471a3635e9dc85d7e89637efd42b9c2acea32c"
CEDULA_FUNDADOR_GENESIS = "DUN1_eb3179c4edbeaef7f03fb67c432b13df"
ALIAS_FUNDADOR_GENESIS = "@dinerouniversal"

# Reglas monetarias inmutables del protocolo DUN
MAX_SUMINISTRO_DUN = Decimal("21000000")
TIEMPO_OBJETIVO_SEG = 600
INTERVALO_MINIMO_BLOQUE_SEG = 15
BLOQUES_POR_HALVING = 210000
RECOMPENSA_INICIAL = Decimal("50")
TASA_COMISION = Decimal("0.0001")
COMISION_MINIMA_DUN = Decimal("0.00001000")
MINIMO_STAKING_DUN = Decimal("1.00000000")
COOLDOWN_MOVIL_SEG = 60
EXPIRACION_ESCROW_SEG = 86400
CARRILES = {"PC": Decimal("1.00")}
BLOQUES_FINALIDAD_INMUTABLE = 12
def calcular_hash_bloque_pq(idx, minero, carril, rec_str, hash_ant, nonce):
    raw = f"{idx}{minero}{carril}{rec_str}{hash_ant}{nonce}".encode()
    slt = str(hash_ant).encode()[:16] or b"dun_pq_genesis00"
    return hashlib.scrypt(raw, salt=slt, n=1024, r=8, p=1, dklen=32).hex()

REGEX_DIRECCION = re.compile(r"^DUN1_[a-f0-9]{32}$")
cerrojo_red = threading.Lock()
cerrojo_memoria = threading.Lock()
ALTURA_LEGACY_VERIFICADA = 0
nodos_activos_mundo = {"127.0.0.1": time.time()}
ultimo_minado_movil = {}
historial_api_ip = {}
fallos_boveda = {"intentos": 0, "bloqueado_hasta": 0}
TOKEN_CSRF = open(".csrf_dun.key").read().strip() if os.path.exists(".csrf_dun.key") else (open(".csrf_dun.key","w").write(secrets.token_hex(24)) and open(".csrf_dun.key").read().strip())
RETO_ACTUAL = secrets.token_hex(16)

@app.after_request
def aplicar_cabeceras_seguridad(response):
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.path == "/movil":
        response.headers["Content-Security-Policy"] = "default-src 'self'; connect-src 'self' https: http:; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; media-src 'self' blob:;"
    else:
        response.headers["Content-Security-Policy"] = "default-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;"
    origen = request.headers.get("Origin", "")
    if request.path.startswith("/api/"):
        response.headers["Access-Control-Allow-Origin"] = origen if origen else "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Nodo-Origen, Cache-Control, Pragma"
    elif origen in ["https://dinerouniversal.org", "http://127.0.0.1:5000", "http://127.0.0.1:5001"] or origen.startswith("http://192.168.") or origen.startswith("http://10."):
        response.headers["Access-Control-Allow-Origin"] = origen
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Nodo-Origen, Cache-Control, Pragma"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

def fmt_dun(valor):
    s = f"{Decimal(str(valor)).quantize(Decimal('0.00000001'), rounding=ROUND_DOWN):f}"
    return s.rstrip("0").rstrip(".") if "." in s else s

def es_direccion_valida(direccion):
    return bool(REGEX_DIRECCION.match(str(direccion)))

def validar_decimal_seguro(valor_str):
    try:
        d = Decimal(str(valor_str).strip())
        if not d.is_finite() or d <= 0:
            return None
        return d.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    except Exception:
        return None

def calcular_comision_ultra_baja(monto_dec):
    fee = (monto_dec * TASA_COMISION).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    return max(fee, COMISION_MINIMA_DUN)

def calcular_recompensa_base(altura):
    halvings = altura // BLOQUES_POR_HALVING
    if halvings >= 64:
        return Decimal("0")
    rec = (RECOMPENSA_INICIAL / (Decimal(2) ** halvings)).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    return rec if rec >= Decimal("0.00000001") else Decimal("0")

def es_ip_publica_segura(ip_str):
    ip = ipaddress.ip_address(ip_str)
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified)

def es_par_seguro(url_par):
    try:
        if not url_par or len(url_par) >= 120:
            return False
        u = urlparse(url_par)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return False
        host = u.hostname.lower()
        if host in ("localhost", "0.0.0.0") or host.endswith(".local"):  # nosec B104
            return False
        if host.endswith(".onion"):
            return True
        try:
            return es_ip_publica_segura(host)
        except ValueError:
            if "." not in host:
                return False
            infos = socket.getaddrinfo(host, None)
            return bool(infos) and all(es_ip_publica_segura(info[4][0].split("%")[0]) for info in infos)
    except Exception:
        return False

def cargar_pares():
    pares = set(NODOS_SEMILLA_DUN)
    if os.path.exists(ARCHIVO_PARES):
        try:
            with open(ARCHIVO_PARES, "r") as f:
                for p in json.load(f):
                    if p and es_par_seguro(p):
                        pares.add(p.rstrip("/"))
        except Exception:
            pass
    return list(pares)

def guardar_par(url_par):
    if not url_par:
        return
    url_limpia = url_par.strip().rstrip("/")
    if not es_par_seguro(url_limpia):
        return
    pares = set(cargar_pares())
    if len(pares) >= 200:
        return
    hosts_existentes = {urlparse(u).hostname for u in pares}
    host_nuevo = urlparse(url_limpia).hostname
    if url_limpia not in pares and host_nuevo not in hosts_existentes and len(pares) < 64:
        pares.add(url_limpia)
        with open(ARCHIVO_PARES, "w") as f:
            json.dump(list(pares), f, indent=2)

def obtener_ip_real():
    ip = request.remote_addr or "unknown"
    if ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        cf_ip = request.headers.get("CF-Connecting-IP", "").strip()
        if cf_ip:
            try:
                ip = str(ipaddress.ip_address(cf_ip))
            except ValueError:
                pass
    return ip

def permitir_peticion_api(ip, limite_por_min=1800):
    ip = obtener_ip_real()
    ahora = time.time()
    with cerrojo_memoria:
        if len(historial_api_ip) > 50000:
            for k_ip in list(historial_api_ip.keys())[:10000]: historial_api_ip.pop(k_ip, None)
        tiempos = [t for t in historial_api_ip.get(ip, []) if (ahora - t) < 60]
        if len(tiempos) >= limite_por_min:
            historial_api_ip[ip] = tiempos
            return False
        tiempos.append(ahora)
        historial_api_ip[ip] = tiempos
        if len(historial_api_ip) > 5000:
            viejas = [k for k, v in historial_api_ip.items() if not v or (ahora - v[-1]) >= 60]
            for k in viejas[:2500]:
                del historial_api_ip[k]
        return True

def conectar_db():
    falta = not os.path.exists(ARCHIVO_DB)
    conn = sqlite3.connect(ARCHIVO_DB, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    if falta:
        conn.close()
        inicializar_db()
        conn = sqlite3.connect(ARCHIVO_DB, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn

def inicializar_db():
    conn = conectar_db()
    try:
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS bloques (
            indice INTEGER PRIMARY KEY, timestamp REAL, minero TEXT, carril TEXT,
            recompensa TEXT, comisiones_dun TEXT, dificultad INTEGER,
            hash_anterior TEXT, nonce TEXT, hash TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS transacciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT, bloque_indice INTEGER,
            de TEXT, para TEXT, dun TEXT, comision_dun TEXT, firma_pq TEXT,
            tx_hash TEXT UNIQUE
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_mempool ON transacciones(bloque_indice)")
        c.execute("""CREATE TABLE IF NOT EXISTS alias_directorio (
            alias TEXT PRIMARY KEY, direccion TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pagos_protegidos (
            id TEXT PRIMARY KEY, de TEXT, para TEXT, dun TEXT,
            comision_dun TEXT, pin_hash TEXT, timestamp_creacion REAL,
            intentos_fallidos INTEGER DEFAULT 0, estado TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS estado_staking_global (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            total_staked TEXT DEFAULT '0',
            indice_recompensa_acumulada TEXT DEFAULT '0',
            fondo_pendiente_reparto TEXT DEFAULT '0'
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS staking_usuarios (
            direccion TEXT PRIMARY KEY,
            monto_bloqueado TEXT DEFAULT '0',
            indice_entrada TEXT DEFAULT '0',
            recompensas_pendientes TEXT DEFAULT '0'
        )""")
        try:
            c.execute("ALTER TABLE alias_directorio ADD COLUMN boveda_cifrada TEXT DEFAULT ''")
        except Exception:
            pass
        c.execute("INSERT OR IGNORE INTO estado_staking_global VALUES (1, '0', '0', '0')")
        if c.execute("SELECT COUNT(*) FROM bloques").fetchone()[0] == 0:
            c.execute("INSERT INTO bloques VALUES (0, ?, 'GENESIS_DUN', 'GENESIS', '50', '0', 3, ?, '0', ?)",
                      (1735300000.0, "0" * 64, HASH_GENESIS_OFICIAL))
        conn.commit()
    finally:
        conn.close()

inicializar_db()

def verificar_bloque_sobre_anterior(ant, a, ahora_limite=None):
    if ahora_limite is None:
        ahora_limite = time.time() + 15
    try:
        idx = int(a["indice"])
        if idx != int(ant["indice"]) + 1 or a["hash_anterior"] != ant["hash"] or float(a["timestamp"]) <= float(ant["timestamp"]):
            return None
        if float(a["timestamp"]) > ahora_limite:
            return None
        carril = str(a.get("carril", ""))
        if carril not in CARRILES or len(str(a.get("nonce", ""))) > 64 or not es_direccion_valida(a.get("minero", "")):
            return None
        rec_dec = Decimal(str(a["recompensa"]))
        rec_max = (calcular_recompensa_base(idx) * CARRILES[carril]).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        if not rec_dec.is_finite() or rec_dec < 0 or rec_dec > rec_max:
            return None
        rec = calcular_hash_bloque_pq(idx, a['minero'], carril, a['recompensa'], a['hash_anterior'], a['nonce'])
        if carril == "MOVIL" and idx > 1:
            return None
        dif_min = 2 if carril == "MOVIL" else 3
        dif_b = int(a.get("dificultad", dif_min))
        if dif_b < dif_min or dif_b > 64:
            return None
        if a["hash"] != rec or not rec.startswith("0" * dif_b):
            return None
        return rec_dec
    except Exception:
        return None

def derivar_direccion_desde_pub(pub_bytes):
    return "DUN1_" + hashlib.sha256(pub_bytes).hexdigest()[:32]

def verificar_firma_tx_remota(t):
    de_dir = str(t.get("de", ""))
    tx_hash = str(t.get("tx_hash", ""))
    firma_pq = str(t.get("firma_pq", ""))
    if ":" not in firma_pq or len(tx_hash) != 64:
        return False
    pub_hex, sig_hex = firma_pq.split(":", 1)
    try:
        pub_bytes = bytes.fromhex(pub_hex)
        sig_bytes = bytes.fromhex(sig_hex)
        if len(sig_bytes) >= 2000:
            if derivar_direccion_desde_pub(pub_bytes) != de_dir:
                return False
            return bool(verificar_ml_dsa_65(pub_bytes, tx_hash.encode(), sig_bytes))
        elif len(pub_hex) == 130 and pub_hex.startswith("04") and len(sig_hex) == 128:
            pk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_bytes)
            pk.verify(encode_dss_signature(int(sig_hex[:64], 16), int(sig_hex[64:], 16)), tx_hash.encode(), ec.ECDSA(hashes.SHA256()))
            return True
    except Exception:
        return False
    return False

def gana_cadena_matematica(blks_rem, alt_loc, hash_loc):
    if len(blks_rem) > alt_loc: return True
    if len(blks_rem) == alt_loc and alt_loc > 0 and hash_loc:
        h_r = str(blks_rem[-1].get("hash", ""))
        if len(h_r) == 64 and len(hash_loc) == 64 and h_r != hash_loc:
            return int(h_r, 16) < int(hash_loc, 16)
    return False

def verificar_lista_bloques(bloques):
    if not bloques or bloques[0]["hash"] != HASH_GENESIS_OFICIAL:
        return False
    if len(bloques) > 175 and not str(bloques[175].get("hash","")).startswith("00063c55c0"):
        return False
    suministro_acum = Decimal("50")
    ahora_limite = time.time() + 15
    for i in range(1, len(bloques)):
        a, ant = bloques[i], bloques[i - 1]
        if int(a.get("indice", -1)) != i:
            return False
        rec_dec = verificar_bloque_sobre_anterior(ant, a, ahora_limite)
        if rec_dec is None:
            return False
        if i >= 200:
            ult_12 = [b["minero"] for b in bloques[max(0, i-12):i] if b.get("minero") != "GENESIS_DUN"]
            m_act = len(set(ult_12))
            if m_act >= 3 and a["minero"] in ult_12[-min(6, m_act // 2):]:
                return False
        suministro_acum += rec_dec
        if suministro_acum > MAX_SUMINISTRO_DUN:
            return False
    return True

def validar_contabilidad_completa(bloques, txs):
    if not verificar_lista_bloques(bloques):
        return False
    saldos = {}
    caja_comisiones = Decimal("0")
    hashes_vistos = set()
    for b in bloques:
        m = b["minero"]
        saldos[m] = saldos.get(m, Decimal("0")) + Decimal(str(b["recompensa"]))
    for t in txs:
        txh = t.get("tx_hash")
        if txh:
            if txh in hashes_vistos:
                return False
            hashes_vistos.add(txh)
        de_dir, para_dir = str(t["de"]), str(t["para"])
        try:
            dun_dec = Decimal(str(t["dun"]))
            fee_dec = Decimal(str(t["comision_dun"]))
        except Exception:
            return False
        if not dun_dec.is_finite() or not fee_dec.is_finite() or dun_dec <= 0 or fee_dec < 0:
            return False
        blk_idx = int(t.get("bloque_indice", -1))
        if de_dir in ("CAJA_COMISIONES_RED", "STAKING_POOL"):
            if caja_comisiones < dun_dec:
                return False
            caja_comisiones -= dun_dec
        else:
            if not es_direccion_valida(de_dir) or not es_direccion_valida(para_dir):
                return False
            if blk_idx > ALTURA_LEGACY_VERIFICADA and not verificar_firma_tx_remota(t):
                return False
            if saldos.get(de_dir, Decimal("0")) < (dun_dec + fee_dec):
                return False
            saldos[de_dir] -= (dun_dec + fee_dec)
            caja_comisiones += fee_dec
        saldos[para_dir] = saldos.get(para_dir, Decimal("0")) + dun_dec
    return True

def prep_semilla():
    import sys, shutil
    if not os.path.exists(ARCHIVO_DB):
        b = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        src = os.path.join(b, "cadena_semilla.db")
        if os.path.exists(src): shutil.copy2(src, ARCHIVO_DB)
prep_semilla()
def auditar_integridad():
    conn = conectar_db()
    try:
        bloques = [dict(r) for r in conn.execute("SELECT * FROM bloques ORDER BY indice ASC").fetchall()]
        txs = [dict(r) for r in conn.execute("SELECT * FROM transacciones WHERE bloque_indice >= 0 ORDER BY id ASC").fetchall()]
    finally:
        conn.close()
    if not validar_contabilidad_completa(bloques, txs):
        import shutil
        shutil.copy2(ARCHIVO_DB, ARCHIVO_DB + ".bak_auto")
        print("AVISO: Respaldo creado y resincronizando cadena limpia desde red...")

auditar_integridad()
def sincronizar_arranque_inicial():
    if os.environ.get("RENDER") or os.environ.get("PORT"): return
    try:
        conn = conectar_db()
        alt_loc = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
        req = urllib.request.Request("https://dun-protocol.onrender.com/api/cadena_completa", headers={"User-Agent": "Mozilla/5.0", "Origin": "https://dinerouniversal.org"})
        d = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
        blks = d.get("bloques", [])
        if len(blks) > alt_loc:
            for b in blks:
                if int(b["indice"]) >= alt_loc:
                    conn.execute("INSERT OR REPLACE INTO bloques (indice, hash_anterior, hash, timestamp, carril, dificultad, nonce, recompensa, comisiones_dun, minero) VALUES (?,?,?,?,?,?,?,?,?,?)", (b["indice"], b["hash_anterior"], b["hash"], b["timestamp"], b["carril"], b["dificultad"], b["nonce"], b["recompensa"], b["comisiones_dun"], b["minero"]))
            conn.commit()
        conn.close()
    except Exception:
        pass
sincronizar_arranque_inicial()


def difundir_bloque_a_pares(bloque_dict):
    def _enviar_bg():
        for url in list(dict.fromkeys(["https://dun-protocol.onrender.com"] + cargar_pares())):
            try:
                requests.post(f"{url}/api/nuevo_bloque", json=bloque_dict, timeout=12, headers={"User-Agent":"Mozilla/5.0","Origin":"https://dinerouniversal.org"}, allow_redirects=False)
            except Exception:
                pass
    threading.Thread(target=_enviar_bg, daemon=True).start()

def difundir_alias_a_pares(payload_alias):
    def _enviar_bg():
        for url in list(dict.fromkeys(["https://dun-protocol.onrender.com"] + cargar_pares())):
            try:
                requests.post(f"{url}/api/registrar_alias", json=payload_alias, timeout=12, headers={"User-Agent":"Mozilla/5.0","Origin":"https://dinerouniversal.org"}, allow_redirects=False)
            except Exception:
                pass
    threading.Thread(target=_enviar_bg, daemon=True).start()

def difundir_tx_a_pares(payload_tx):
    def _enviar_bg():
        for url in list(dict.fromkeys(["https://dun-protocol.onrender.com"] + cargar_pares())):
            try:
                requests.post(f"{url}/api/transmitir_tx", json=payload_tx, timeout=12, headers={"User-Agent":"Mozilla/5.0","Origin":"https://dinerouniversal.org"}, allow_redirects=False)
            except Exception:
                pass
    threading.Thread(target=_enviar_bg, daemon=True).start()

def derivar_direccion_desde_pub(pub_bytes):
    return "DUN1_" + hashlib.sha256(pub_bytes).hexdigest()[:32]

def _arrancar_hilo_sync():
    pass
    
def sincronizar_con_pares():
    import urllib.request, json
    if os.environ.get("RENDER") or os.environ.get("PORT"): return
    d = chr(46)
    url = 'https://dun-protocol' + d + 'onrender' + d + 'com/api/cadena_completa'
    import uuid, platform; nid = hashlib.sha256(f'{uuid.getnode()}:{platform.node()}'.encode()).hexdigest()[:16]; h = {'User-Agent': 'Mozilla/5.0', 'Origin': 'https://dinerouniversal' + d + 'org', 'X-Nodo-ID': nid}
    while True:
        time.sleep(10)
        try:
            est = json.loads(urllib.request.urlopen(urllib.request.Request(url.replace("/api/cadena_completa","/api/estado_red"), headers=h), timeout=8).read().decode())
            c_pre = conectar_db(); alt_p = c_pre.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]; h_p = (c_pre.execute("SELECT hash FROM bloques ORDER BY indice DESC LIMIT 1").fetchone() or [""])[0]; c_pre.close()
            if int(est.get("altura",0)) == alt_p and est.get("ultimo_hash") == h_p and alt_p > 0: continue
            req = urllib.request.Request(url, headers=h)
            data = json.loads(urllib.request.urlopen(req, timeout=12).read().decode())
            blks = data.get('bloques', [])
            if not blks: continue
            conn = conectar_db()
            alt_loc = conn.execute('SELECT COUNT(*) FROM bloques').fetchone()[0]
            ult_idx = int(blks[-1]['indice'])
            ult_hash = blks[-1]['hash']
            row_loc = conn.execute('SELECT hash FROM bloques WHERE indice=?', (ult_idx,)).fetchone()
            hash_loc_en_punta = row_loc[0] if row_loc else None
            if gana_cadena_matematica(blks, alt_loc, hash_loc_en_punta):
                conn.execute('DELETE FROM bloques')
                for b in blks:
                    conn.execute('INSERT OR REPLACE INTO bloques (indice,hash_anterior,hash,timestamp,carril,dificultad,nonce,recompensa,comisiones_dun,minero) VALUES (?,?,?,?,?,?,?,?,?,?)', (b['indice'], b['hash_anterior'], b['hash'], b['timestamp'], b['carril'], b['dificultad'], b['nonce'], b['recompensa'], b['comisiones_dun'], b['minero']))
            txs_loc = [dict(r) for r in conn.execute("SELECT * FROM transacciones ORDER BY id ASC").fetchall()]
            als_loc = [dict(r) for r in conn.execute("SELECT * FROM alias_directorio").fetchall()]
            stk_loc = [dict(r) for r in conn.execute("SELECT * FROM staking_usuarios").fetchall()]
            stkg_row = conn.execute("SELECT * FROM estado_staking_global WHERE id=1").fetchone()
            stkg_loc = dict(stkg_row) if stkg_row else {}
            if alt_loc > len(blks) or (alt_loc == len(blks) and ((len(txs_loc) > len(data.get("transacciones",[]))) or (len(stk_loc) > len(data.get("staking",[]))))):
                todos_loc = [dict(r) for r in conn.execute("SELECT * FROM bloques ORDER BY indice ASC").fetchall()]
                pay_full = {"bloques":todos_loc,"transacciones":txs_loc,"alias":als_loc,"staking":stk_loc,"staking_global":stkg_loc}
                try: urllib.request.urlopen(urllib.request.Request("https://dun-protocol"+d+"onrender"+d+"com/api/reemplazar_cadena_larga", data=json.dumps(pay_full).encode(), headers={"Content-Type":"application/json","Origin":"https://dinerouniversal.org","X-Nodo-ID":nid}), timeout=18)
                except Exception: pass
            if True:
                for tx in (data.get("transacciones",[])+data.get("mempool",[])):
                    conn.execute("INSERT OR REPLACE INTO transacciones (id,bloque_indice,de,para,dun,comision_dun,firma_pq,tx_hash) VALUES (?,?,?,?,?,?,?,?)", (tx.get("id"),tx.get("bloque_indice",-1),tx.get("de",""),tx.get("para",""),tx.get("dun",tx.get("monto","0")),tx.get("comision_dun","0"),tx.get("firma_pq",""),tx.get("tx_hash","")))
                for al in data.get("alias",[]):
                    conn.execute("INSERT OR REPLACE INTO alias_directorio (alias,direccion,boveda_cifrada) VALUES (?,?,?)", (al.get("alias"),al.get("direccion"),al.get("boveda_cifrada","")))
                for st in data.get("staking",[]):
                    conn.execute("INSERT OR REPLACE INTO staking_usuarios (direccion,monto_bloqueado,indice_entrada,recompensas_pendientes) VALUES (?,?,?,?)", (st.get("direccion"),st.get("monto_bloqueado","0"),st.get("indice_entrada","0"),st.get("recompensas_pendientes","0")))
                conn.commit()
            conn.close()
        except Exception:
            pass

threading.Thread(target=sincronizar_con_pares, daemon=True).start()

def acreditar_comision_al_pool_o1(conn, comision_dec):
    if comision_dec <= 0:
        return
    g = conn.execute("SELECT total_staked, indice_recompensa_acumulada, fondo_pendiente_reparto FROM estado_staking_global WHERE id = 1").fetchone()
    total_stk = Decimal(g["total_staked"])
    indice = Decimal(g["indice_recompensa_acumulada"])
    pendiente = Decimal(g["fondo_pendiente_reparto"]) + comision_dec
    if total_stk > 0:
        incremento = (pendiente / total_stk).quantize(Decimal("0.000000000000000001"), rounding=ROUND_DOWN)
        repartido_real = (incremento * total_stk).quantize(Decimal("0.000000000000000001"), rounding=ROUND_DOWN)
        indice += incremento
        pendiente = max(Decimal("0"), pendiente - repartido_real)
    conn.execute("UPDATE estado_staking_global SET indice_recompensa_acumulada = ?, fondo_pendiente_reparto = ? WHERE id = 1",
                 (str(indice), str(pendiente)))

def sincronizar_premio_usuario_o1(conn, direccion):
    g = conn.execute("SELECT indice_recompensa_acumulada FROM estado_staking_global WHERE id = 1").fetchone()
    u = conn.execute("SELECT monto_bloqueado, indice_entrada, recompensas_pendientes FROM staking_usuarios WHERE direccion = ?", (direccion,)).fetchone()
    if not u:
        return Decimal("0"), Decimal("0")
    indice_global = Decimal(g["indice_recompensa_acumulada"])
    bloqueado = Decimal(u["monto_bloqueado"])
    delta = max(Decimal("0"), indice_global - Decimal(u["indice_entrada"]))
    nuevo_premio = (Decimal(u["recompensas_pendientes"]) + (bloqueado * delta)).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    conn.execute("UPDATE staking_usuarios SET indice_entrada = ?, recompensas_pendientes = ? WHERE direccion = ?",
                 (str(indice_global), str(nuevo_premio), direccion))
    return bloqueado, nuevo_premio

def registrar_y_limpiar_nodos(ip):
    ahora = time.time()
    nid = "".join(c for c in str(request.headers.get("X-Nodo-ID","")).lower() if c in "0123456789abcdef")[:16]
    if len(nid) != 16 and request.path != "/api/anunciar_nodo":
        return
    clave = f"{ip}:{nid}" if len(nid) == 16 else ip
    with cerrojo_memoria:
        if len(nid) == 16 and sum(1 for k in nodos_activos_mundo if k.startswith(ip+":")) >= 16 and clave not in nodos_activos_mundo:
            return
        nodos_activos_mundo[clave] = ahora
        if len(nodos_activos_mundo) > 5000:
            for k in [k for k, t in nodos_activos_mundo.items() if (ahora - t) > 600]:
                del nodos_activos_mundo[k]

def contar_nodos():
    ahora = time.time()
    with cerrojo_memoria:
        return max(1, len([k for k, t in nodos_activos_mundo.items() if (ahora - t) < 600]))

def es_localhost():
    if request.remote_addr not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return False
    if request.host not in ("127.0.0.1:5000", "localhost:5000"):
        return False
    for h in ("X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP", "Forwarded"):
        if request.headers.get(h):
            return False
    return True

def validar_csrf():
    return secrets.compare_digest(request.form.get("csrf_token", ""), TOKEN_CSRF)

def boveda_bloqueada():
    if time.time() < fallos_boveda["bloqueado_hasta"]:
        return True
    if fallos_boveda["bloqueado_hasta"] != 0:
        fallos_boveda["intentos"] = 0
        fallos_boveda["bloqueado_hasta"] = 0
    return False

def registrar_fallo_boveda():
    fallos_boveda["intentos"] += 1
    if fallos_boveda["intentos"] >= 3:
        fallos_boveda["bloqueado_hasta"] = time.time() + 900

def descifrar_boveda_compat(pwd, meta):
    salt = bytes.fromhex(meta["salt_hex"])
    ct = meta["datos_cifrados"].encode()
    for r in (600000, 250000, 100000, 200000):
        try:
            dk = hashlib.pbkdf2_hmac("sha256", pwd.encode(), salt, r, dklen=32)
            return json.loads(Fernet(base64.urlsafe_b64encode(dk)).decrypt(ct).decode())
        except Exception:
            pass
    raise ValueError("Clave incorrecta")

def derivar_clave_pbkdf2(password, salt_bytes):
    if not password or len(password) > 128:
        raise ValueError("Longitud invalida")
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt_bytes, 600000, dklen=32)
    return base64.urlsafe_b64encode(dk)

def calcular_dificultad(conn, carril="PC"):
    if carril == "MOVIL":
        base, tope = 2, 4
    else:
        base, tope = 3 + int(math.log(contar_nodos(), 10)), min(3 + contar_nodos(), 64)
    ultimos = conn.execute("SELECT timestamp, dificultad FROM bloques WHERE carril = ? ORDER BY indice DESC LIMIT 2016", (carril,)).fetchall()
    if len(ultimos) < 2016:
        return min(base, tope)
    t_real = float(ultimos[0]["timestamp"]) - float(ultimos[-1]["timestamp"])
    t_esp = TIEMPO_OBJETIVO_SEG * 2015
    dif = int(ultimos[0]["dificultad"])
    if t_real < (t_esp / 2):
        return min(max(dif + 1, base), tope)
    elif t_real > (t_esp * 2):
        return max(dif - 1, base)
    return min(max(dif, base), tope)

_CS={"c":-1,"v":Decimal(0)}
def suministro_total_dec(conn):
    c=conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
    if c==_CS["c"]: return _CS["v"]
    _CS["c"]=c; _CS["v"]=sum((Decimal(f["recompensa"]) for f in conn.execute("SELECT recompensa FROM bloques").fetchall()), Decimal("0"))
    return _CS["v"]
def _old_sum(conn):
    return sum((Decimal(f["recompensa"]) for f in conn.execute("SELECT recompensa FROM bloques").fetchall()), Decimal("0"))

def obtener_saldo_dec(conn, direccion):
    if conn.execute("SELECT 1 FROM pagos_protegidos WHERE estado = 'RETENIDO' LIMIT 1").fetchone():
        conn.execute("UPDATE pagos_protegidos SET estado = 'EXPIRADO' WHERE estado = 'RETENIDO' AND (? - timestamp_creacion) > ?", (time.time(), EXPIRACION_ESCROW_SEG))
        conn.commit()
    minado = sum((Decimal(r["recompensa"]) for r in conn.execute("SELECT recompensa FROM bloques WHERE minero = ?", (direccion,)).fetchall()), Decimal("0"))
    recibido = sum((Decimal(r["dun"]) for r in conn.execute("SELECT dun FROM transacciones WHERE para = ? AND bloque_indice >= 0", (direccion,)).fetchall()), Decimal("0"))
    enviado = sum((Decimal(r["dun"]) + Decimal(r["comision_dun"]) for r in conn.execute("SELECT dun, comision_dun FROM transacciones WHERE de = ?", (direccion,)).fetchall()), Decimal("0"))
    retenido = sum((Decimal(r["dun"]) + Decimal(r["comision_dun"]) for r in conn.execute("SELECT dun, comision_dun FROM pagos_protegidos WHERE de = ? AND estado = 'RETENIDO'", (direccion,)).fetchall()), Decimal("0"))
    conn.execute("CREATE TABLE IF NOT EXISTS htlc_contratos (id TEXT PRIMARY KEY, de TEXT NOT NULL, para TEXT NOT NULL, dun TEXT NOT NULL, hashlock TEXT NOT NULL, bloque_expiracion INTEGER NOT NULL, estado TEXT NOT NULL, firma_pq TEXT NOT NULL)")
    ret_htlc = sum((Decimal(r["dun"]) for r in conn.execute("SELECT dun FROM htlc_contratos WHERE de = ? AND estado = 'RETENIDO'", (direccion,)).fetchall()), Decimal("0"))
    stk = conn.execute("SELECT monto_bloqueado FROM staking_usuarios WHERE direccion = ?", (direccion,)).fetchone()
    bloqueado_stk = Decimal(stk["monto_bloqueado"]) if stk else Decimal("0")
    return (minado + recibido - enviado - retenido - ret_htlc - bloqueado_stk).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)

HTML_BASE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta name="theme-color" content="#0b0e14">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<title>DUN Wallet & Staking Libre</title>
<style>
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
    body { margin: 0; padding: 16px; background: #0b0e14; color: #fff; display: flex; justify-content: center; }
    .app { width: 100%; max-width: 430px; }
    .top-bar { display: flex; justify-content: space-between; align-items: center; padding: 8px 4px 18px 4px; }
    .marca { font-weight: 800; font-size: 18px; display: flex; align-items: center; gap: 8px; }
    .punto { width: 9px; height: 9px; background: #10b981; border-radius: 50%; box-shadow: 0 0 8px #10b981; }
    .pill { background: #161b26; border: 1px solid #262f40; padding: 5px 12px; border-radius: 20px; font-size: 11px; color: #38bdf8; font-weight: 600; text-decoration: none; }
    .hero { text-align: center; padding: 10px 0 22px 0; }
    .saldo { font-size: 42px; font-weight: 800; margin: 0; }
    .sub { font-size: 13px; color: #94a3b8; font-weight: 600; margin-top: 6px; }
    .alias { display: inline-block; background: rgba(56,189,248,0.15); color: #38bdf8; padding: 4px 12px; border-radius: 14px; font-size: 13px; font-weight: 700; margin-top: 8px; }
    .acciones { display: flex; justify-content: center; gap: 14px; margin-bottom: 24px; }
    .act { display: flex; flex-direction: column; align-items: center; gap: 7px; cursor: pointer; }
    .btn-c { width: 52px; height: 52px; border-radius: 50%; background: #1c2333; border: 1px solid #2e384d; display: flex; align-items: center; justify-content: center; font-size: 19px; color: #fff; }
    .btn-c:hover { background: #2563eb; }
    .panel { display: none; background: #141923; border: 1px solid #242d3d; border-radius: 20px; padding: 20px; margin-bottom: 18px; }
    input, select { width: 100%; padding: 13px; margin-bottom: 10px; border-radius: 14px; border: 1px solid #2a3447; background: #0b0e14; color: #fff; font-size: 14px; }
    .btn { width: 100%; padding: 13px; border-radius: 14px; border: none; background: #2563eb; color: #fff; font-size: 14px; font-weight: 700; cursor: pointer; }
    .verde { background: #10b981; }
    .morado { background: #8b5cf6; }
    .ambar { background: #d97706; }
    .rojo { background: #ef4444; padding: 7px 12px; font-size: 12px; border-radius: 10px; border: none; color: #fff; font-weight: 700; cursor: pointer; }
    .card { background: #141923; border: 1px solid #1f2736; border-radius: 20px; padding: 18px; margin-bottom: 16px; }
    .titulo { font-size: 12px; color: #94a3b8; font-weight: 700; text-transform: uppercase; margin: 0 0 12px 0; }
    .fila { display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid #1d2432; }
    .status { font-size: 12px; color: #38bdf8; text-align: center; background: rgba(56,189,248,0.08); padding: 10px; border-radius: 10px; font-weight: 600; }
    .dir-box { background: #0b0e14; padding: 10px; border-radius: 12px; font-family: monospace; font-size: 11px; color: #94a3b8; word-break: break-all; margin: 10px 0; }
    .stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 14px; }
    .stat-box { background: #0b0e14; padding: 12px; border-radius: 14px; text-align: center; border: 1px solid #1e293b; }
@keyframes girar{100%{transform:rotate(360deg)}} .rueda-nodo{display:inline-block;width:14px;height:14px;border:2.5px solid #10b981;border-top-color:transparent;border-radius:50%;animation:girar 1.2s linear infinite;vertical-align:middle;margin-right:6px}@keyframes molino{from{transform:rotate(0deg)}to{transform:rotate(360deg)}} .molino-dun{width:36px;height:36px;min-width:36px;min-height:36px;border-radius:50%;animation:molino 3.5s linear infinite;transform-origin:50% 50%;display:block}@keyframes molino{from{transform:rotate(0deg)}to{transform:rotate(360deg)}} .molino-dun{width:22px!important;height:22px!important;min-width:22px!important;max-width:22px!important;border-radius:50%;animation:molino 3s linear infinite;transform-origin:50% 50%;display:inline-block;flex-shrink:0}@keyframes molino{from{transform:rotate(0deg)}to{transform:rotate(360deg)}} .molino-dun{width:18px!important;height:18px!important;min-width:18px!important;max-width:18px!important;border-radius:50%;animation:molino 3s linear infinite;transform-origin:50% 50%;display:inline-block;flex-shrink:0}</style>
</head>
<body>
__CONTENIDO__
<script>fetch('/api/latido_ui',{method:'POST'}).catch(function(){});setInterval(function(){fetch('/api/latido_ui',{method:'POST'}).catch(function(){});},10000);window.addEventListener('beforeunload',function(){if(navigator.sendBeacon)navigator.sendBeacon('/api/cerrar_al_salir');});</script></body>
</html>"""

@app.route("/manifest.json")
def manifest_pwa():
    return {
        "name": "DUN Wallet - Dinero Universal",
        "short_name": "DUN Wallet",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b0e14",
        "theme_color": "#0b0e14",
        "icons": [{
            "src": "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect width='100' height='100' rx='24' fill='%232563eb'/><text x='50' y='66' font-size='44' font-family='Arial' font-weight='bold' fill='white' text-anchor='middle'>DUN</text></svg>",
            "sizes": "192x192", "type": "image/svg+xml"
        }]
    }

def sellar_bloque_consenso(conn, minero, carril, nonce, hash_cliente=None, audit_hash=None):
    if carril not in CARRILES or not es_direccion_valida(minero):
        return None, "Carril o direccion invalida"
    ult = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 1").fetchone()
    if not ult:
        return None, "Cadena vacia"
    nuevo_idx = int(ult["indice"]) + 1
    hash_ant = str(ult["hash"])
    if audit_hash is not None and str(audit_hash) != hash_ant:
        return None, "Cadena desincronizada, reintentando"
    ult_50 = [r["minero"] for r in conn.execute("SELECT minero FROM bloques WHERE minero != 'GENESIS_DUN' ORDER BY indice DESC LIMIT 50").fetchall()]
    m_act = len(set(ult_50))
    if m_act >= 2 and (time.time() - float(ultimo["timestamp"])) < 45:
        k_cool = min(8, m_act // 2)
        if minero in ult_50[:k_cool]:
            return None, f"Enfriamiento Anti-Monopolio activo ({k_cool} bloques entre turnos)"
    recompensa = (calcular_recompensa_base(nuevo_idx) * CARRILES[carril]).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    circ = suministro_total_dec(conn)
    if circ + recompensa > MAX_SUMINISTRO_DUN:
        recompensa = max(Decimal("0"), MAX_SUMINISTRO_DUN - circ)
    rec_str = fmt_dun(recompensa)
    dif_bloque = calcular_dificultad(conn, carril)
    prefijo = "0" * min(dif_bloque, 64)
    hash_real = calcular_hash_bloque_pq(nuevo_idx, minero, carril, rec_str, hash_ant, nonce)
    if hash_cliente and hash_real != hash_cliente:
        return None, "Hash no coincide"
    if not hash_real.startswith(prefijo):
        return None, "Prueba de trabajo insuficiente"
    ts_ahora = max(time.time(), float(ult["timestamp"]) + 0.01)
    txs_pend = conn.execute("SELECT id, tx_hash, comision_dun FROM transacciones WHERE bloque_indice = -1 ORDER BY CAST(comision_dun AS REAL) DESC, id ASC LIMIT 201600").fetchall()
    fees_bloque = sum((Decimal(t["comision_dun"]) for t in txs_pend), Decimal("0"))
    if fees_bloque > 0:
        acreditar_comision_al_pool_o1(conn, fees_bloque)
    conn.execute(
        "INSERT INTO bloques (indice, timestamp, minero, carril, recompensa, comisiones_dun, dificultad, hash_anterior, nonce, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (nuevo_idx, ts_ahora, minero, carril, rec_str, str(fees_bloque), dif_bloque, hash_ant, str(nonce), hash_real)
    )
    for tx_row in txs_pend:
        conn.execute("UPDATE transacciones SET bloque_indice = ? WHERE id = ?", (nuevo_idx, tx_row["id"]))
    bloque_completo = {"indice": nuevo_idx, "timestamp": ts_ahora, "minero": minero, "carril": carril, "recompensa": rec_str, "comisiones_dun": str(fees_bloque), "dificultad": dif_bloque, "hash_anterior": hash_ant, "nonce": str(nonce), "hash": hash_real, "tx_hashes": [r["tx_hash"] for r in txs_pend]}
    difundir_bloque_a_pares(bloque_completo)
    return {"indice": nuevo_idx, "recompensa": rec_str, "hash": hash_real, "dif": dif_bloque, "bloque": bloque_completo}, None

@app.route("/api/trabajo_movil")
def api_trabajo_movil():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=180):
        return {"error": "Rate limit"}, 429
    conn = conectar_db()
    try:
        ult = conn.execute("SELECT indice, hash FROM bloques ORDER BY indice DESC LIMIT 1").fetchone()
        if not ult:
            return {"error": "Cadena vacia"}, 400
        nuevo_idx = int(ult["indice"]) + 1
        rec_movil = (calcular_recompensa_base(nuevo_idx) * CARRILES["MOVIL"]).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        dif_movil = calcular_dificultad(conn, "MOVIL")
        return {"ok": True, "indice": nuevo_idx, "hash_anterior": str(ult["hash"]), "recompensa": fmt_dun(rec_movil), "dificultad": dif_movil}
    finally:
        conn.close()

@app.route("/api/minar_movil", methods=["POST", "OPTIONS"])
def api_minar_movil():
    if request.method == "OPTIONS": return "", 204
    return {"error": "Mineria movil deshabilitada: solo Nodos Completos PC/Linux"}, 410
    if not permitir_peticion_api(request.remote_addr):
        return {"error": "Rate limit"}, 429
    datos = request.get_json(silent=True) or {}
    minero = str(datos.get("minero", "")).strip()
    nonce = str(datos.get("nonce", "")).strip()
    h_cliente = str(datos.get("hash", "")).strip().lower()
    if not es_direccion_valida(minero) or len(nonce) > 64:
        return {"error": "Datos invalidos"}, 400
    with cerrojo_red:
        conn = conectar_db()
        try:
            ip_real = obtener_ip_real()
            with cerrojo_memoria:
                ult_ip_ts = ultimo_minado_movil.get(ip_real, 0)
            if (time.time() - ult_ip_ts) < float(COOLDOWN_MOVIL_SEG):
                return {"error": f"Cooldown de red movil activo ({COOLDOWN_MOVIL_SEG}s)"}, 429
            ult_movil = conn.execute("SELECT timestamp FROM bloques WHERE carril = 'MOVIL' AND minero = ? ORDER BY indice DESC LIMIT 1", (minero,)).fetchone()
            if ult_movil and (time.time() - float(ult_movil["timestamp"])) < float(COOLDOWN_MOVIL_SEG):
                return {"error": f"Cooldown carril movil activo ({COOLDOWN_MOVIL_SEG}s)"}, 429
            res, err = sellar_bloque_consenso(conn, minero, "MOVIL", nonce, hash_cliente=h_cliente, audit_hash=datos.get("audit_hash", ""))
            if err:
                return {"error": err}, 409
            with cerrojo_memoria:
                ultimo_minado_movil[ip_real] = time.time()
            conn.commit()
            difundir_bloque_a_pares(res["bloque"])
            return {"ok": True, "indice": res["indice"], "recompensa": res["recompensa"], "hash": res["hash"]}
        finally:
            conn.close()

@app.route("/mempool")
def pagina_mempool_publica():
    import mempool_dun
    mempool_dun.DB_PATH = os.environ.get("DB_PATH", "cadena_dun.db")
    mempool_dun._CACHE["t"] = 0
    return mempool_dun.app.test_client().get("/?" + request.query_string.decode()).get_data(as_text=True)

@app.route("/api/precio_dun")
def api_precio_dun():
    px = os.environ.get("PRECIO_DUN_USD", "0.00")
    return {"ok": True, "precio_usd": px, "moneda": "DolarDUN"}

def sincronizar_estado_inmediato():
    try:
        d = chr(46)
        req = urllib.request.Request("https://dun-protocol"+d+"onrender"+d+"com/api/cadena_completa", headers={"User-Agent":"Mozilla/5.0","Origin":"https://dinerouniversal.org"})
        data = json.loads(urllib.request.urlopen(req, timeout=12).read().decode())
        conn = conectar_db()
        try:
            for b in data.get("bloques",[]):
                conn.execute("INSERT OR IGNORE INTO bloques (indice,hash_anterior,hash,timestamp,carril,dificultad,nonce,recompensa,comisiones_dun,minero) VALUES (?,?,?,?,?,?,?,?,?,?)", (b["indice"],b["hash_anterior"],b["hash"],b["timestamp"],b["carril"],b["dificultad"],b["nonce"],b["recompensa"],b["comisiones_dun"],b["minero"]))
            for tx in (data.get("transacciones",[])+data.get("mempool",[])):
                conn.execute("INSERT OR REPLACE INTO transacciones (id,bloque_indice,de,para,dun,comision_dun,firma_pq,tx_hash) VALUES (?,?,?,?,?,?,?,?)", (tx.get("id"),tx.get("bloque_indice",-1),tx.get("de",""),tx.get("para",""),tx.get("dun",tx.get("monto","0")),tx.get("comision_dun","0"),tx.get("firma_pq",""),tx.get("tx_hash","")))
            for al in data.get("alias",[]):
                conn.execute("INSERT OR REPLACE INTO alias_directorio (alias,direccion,boveda_cifrada) VALUES (?,?,?)", (al.get("alias"),al.get("direccion"),al.get("boveda_cifrada","")))
            for st in data.get("staking",[]):
                conn.execute("INSERT OR REPLACE INTO staking_usuarios (direccion,monto_bloqueado,indice_entrada,recompensas_pendientes) VALUES (?,?,?,?)", (st.get("direccion"),st.get("monto_bloqueado","0"),st.get("indice_entrada","0"),st.get("recompensas_pendientes","0")))
            stkg = data.get("staking_global",{})
            if stkg:
                conn.execute("INSERT OR REPLACE INTO estado_staking_global (id,total_staked,indice_recompensa_acumulada,fondo_pendiente_reparto) VALUES (1,?,?,?)", (str(stkg.get("total_staked","0")),str(stkg.get("indice_recompensa_acumulada","0")),str(stkg.get("fondo_pendiente_reparto","0"))))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass

@app.route("/restaurar_alias", methods=["POST"])
def restaurar_alias_web():
    if not es_localhost() or request.form.get("csrf_token") != TOKEN_CSRF: return "Denegado", 403
    al = str(request.form.get("alias", "")).strip().lower()
    pw = str(request.form.get("password", ""))
    if al and not al.startswith("@"): al = "@" + al
    try:
        conn = conectar_db(); row = conn.execute("SELECT boveda_cifrada FROM alias_directorio WHERE alias = ?", (al,)).fetchone(); conn.close()
        bov = row["boveda_cifrada"] if (row and row["boveda_cifrada"]) else ""
        if not bov:
            d_ch = chr(46); req = urllib.request.Request("https://dun-protocol"+d_ch+"onrender"+d_ch+"com/api/recuperar_alias?alias=" + urllib.parse.quote(al), headers={"User-Agent": "Mozilla/5.0", "Origin": "https://dinerouniversal.org"})
            d = json.loads(urllib.request.urlopen(req, timeout=18).read().decode())
            bov = d.get("boveda_cifrada", "") if d.get("ok") else ""
        if not bov: raise ValueError("Alias sin respaldo en red")
        obj = json.loads(bov)
        if not any(try_dec(c, obj) for c in (pw, pw.strip())): raise ValueError("Clave incorrecta")
        with open(ARCHIVO_BOVEDA, "w", encoding="utf-8") as fb: json.dump(obj, fb, indent=4)
        sincronizar_estado_inmediato()
        return HTML_BASE.replace("__CONTENIDO__", "<meta http-equiv='refresh' content='0;url=/'><div class=app><div class=card><h2 style='color:#10b981;'>Wallet Restaurada!</h2><a href='/'><button class=btn>ENTRAR</button></a></div></div>")
    except Exception as e: return HTML_BASE.replace("__CONTENIDO__", f"<div class=app><div class=card><h3>Error: {html.escape(str(e))}</h3><a href='/'><button class=btn>VOLVER</button></a></div></div>"), 400

def try_dec(p, o):
    try: descifrar_boveda_compat(p, o); return True
    except Exception: return False

@app.route("/respaldar_boveda")
def respaldar_boveda_web():
    if not es_localhost() or not os.path.exists(ARCHIVO_BOVEDA): return "Denegado o sin boveda", 403
    from flask import make_response; resp = make_response(open(ARCHIVO_BOVEDA, "rb").read())
    resp.headers["Content-Type"] = "application/octet-stream"
    resp.headers["Content-Disposition"] = "attachment; filename=boveda_soberana_dun.enc"
    return resp

@app.route("/subir_boveda", methods=["POST"])
def subir_boveda_web():
    if not es_localhost() or request.form.get("csrf_token") != TOKEN_CSRF: return "Denegado", 403
    f = request.files.get("archivo_enc")
    if not f: return "Archivo no enviado", 400
    try:
        data = json.loads(f.read().decode("utf-8"))
        if "direccion_publica" not in data or "salt_hex" not in data or "datos_cifrados" not in data: return "Archivo .enc invalido", 400
        with open(ARCHIVO_BOVEDA, "w", encoding="utf-8") as out: json.dump(data, out, indent=4)
        sincronizar_estado_inmediato()
        return HTML_BASE.replace("__CONTENIDO__", "<div class=app><div class=card><h2>Wallet Restaurada</h2><a href='/'><button class=btn>ENTRAR</button></a></div></div>")
    except Exception as e: return f"Error al leer .enc: {e}", 400

@app.route("/restaurar_semilla", methods=["POST"])
def restaurar_semilla_web():
    if not es_localhost() or request.form.get("csrf_token") != TOKEN_CSRF: return "Denegado", 403
    sem = " ".join(str(request.form.get("semilla", "")).strip().lower().split())
    pwd = str(request.form.get("password", ""))
    if not Mnemonic("english").check(sem): return "Frase de 24 palabras invalida", 400
    sal = "@s_" + hashlib.sha256(sem.encode()).hexdigest()[:17]
    conn = conectar_db(); row = conn.execute("SELECT boveda_cifrada FROM alias_directorio WHERE alias = ?", (sal,)).fetchone(); conn.close()
    bov = row["boveda_cifrada"] if (row and row["boveda_cifrada"]) else ""
    if not bov:
        try:
            d_ch = chr(46); rq = urllib.request.Request("https://dun-protocol"+d_ch+"onrender"+d_ch+"com/api/recuperar_alias?alias=" + urllib.parse.quote(sal), headers={"User-Agent": "Mozilla/5.0", "Origin": "https://dinerouniversal.org"})
            ds = json.loads(urllib.request.urlopen(rq, timeout=15).read().decode())
            bov = ds.get("boveda_cifrada", "") if ds.get("ok") else ""
        except Exception: pass
    if bov:
        obj = json.loads(bov)
        if not any(try_dec(c, obj) for c in (pwd, pwd.strip())): return HTML_BASE.replace("__CONTENIDO__", "<div class=app><div class=card><h3>Contrasena incorrecta</h3><a href='/'><button class=btn>VOLVER</button></a></div></div>"), 400
        with open(ARCHIVO_BOVEDA, "w", encoding="utf-8") as out: json.dump(obj, out, indent=4)
        sincronizar_estado_inmediato()
        return HTML_BASE.replace("__CONTENIDO__", "<meta http-equiv='refresh' content='0;url=/'><div class=app><div class=card><h2 style='color:#10b981;'>Wallet Restaurada!</h2><a href='/'><button class=btn>ENTRAR</button></a></div></div>")
    salt = os.urandom(16); si_int = int.from_bytes(Mnemonic("english").to_seed(sem)[:32], "big"); pec = ec.derive_private_key((si_int % (2**256 - 432420386565659656852420866394968145599)) + 1, ec.SECP256R1()); from cryptography.hazmat.primitives import serialization; pb = pec.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint); prb = pec.private_numbers().private_value.to_bytes(32, "big"); dp = "DUN1_" + hashlib.sha256(pb).hexdigest()[:32]; sec = json.dumps({"semilla": sem, "pub": pb.hex(), "priv": prb.hex()}).encode(); cif = Fernet(derivar_clave_pbkdf2(pwd, salt)).encrypt(sec).decode()
    with open(ARCHIVO_BOVEDA, "w", encoding="utf-8") as out: json.dump({"direccion_publica": dp, "salt_hex": salt.hex(), "datos_cifrados": cif}, out, indent=4)
    sincronizar_estado_inmediato()
    return HTML_BASE.replace("__CONTENIDO__", "<meta http-equiv='refresh' content='0;url=/'><div class=app><div class=card><h2 style='color:#10b981;'>Wallet Restaurada!</h2><a href='/'><button class=btn>ENTRAR</button></a></div></div>")

@app.route("/cambiar_password", methods=["POST"])
def cambiar_password_web():
    if not es_localhost() or request.form.get("csrf_token") != TOKEN_CSRF: return "Denegado", 403
    pa = str(request.form.get("pwd_actual", ""))
    pn = str(request.form.get("pwd_nueva", ""))
    if len(pn) < 6 or len(pn) > 128: return HTML_BASE.replace("__CONTENIDO__", "<div class=app><div class=card><h3>La nueva contrasena debe tener entre 6 y 128 caracteres</h3><a href='/'><button class=btn>VOLVER</button></a></div></div>"), 400
    try:
        meta = json.load(open(ARCHIVO_BOVEDA, encoding="utf-8"))
        dat = descifrar_boveda_compat(pa, meta)
        mi_dir = meta["direccion_publica"]
        ns = os.urandom(16)
        ncif = Fernet(derivar_clave_pbkdf2(pn, ns)).encrypt(json.dumps(dat).encode()).decode()
        nmeta = {"direccion_publica": mi_dir, "salt_hex": ns.hex(), "datos_cifrados": ncif}
        with open(ARCHIVO_BOVEDA, "w", encoding="utf-8") as f: json.dump(nmeta, f, indent=4)
        bov_s = json.dumps(nmeta); bov_h = hashlib.sha256(bov_s.encode()).hexdigest()
        conn = conectar_db()
        als = [r["alias"] for r in conn.execute("SELECT alias FROM alias_directorio WHERE direccion = ?", (mi_dir,)).fetchall()]
        for a in als: conn.execute("UPDATE alias_directorio SET boveda_cifrada = ? WHERE alias = ?", (bov_s, a))
        conn.commit(); conn.close()
        def _sync_pw():
            d_ch = chr(46)
            for a in als:
                try:
                    sig = bytes(sign(bytes.fromhex(dat["priv"]), f"ALIAS:{a}:{mi_dir}:{bov_h}".encode())).hex()
                    rq = urllib.request.Request("https://dun-protocol"+d_ch+"onrender"+d_ch+"com/api/registrar_alias", data=json.dumps({"alias":a,"direccion":mi_dir,"boveda_cifrada":bov_s,"firma_pq":dat["pub"]+":"+sig}).encode(), headers={"Content-Type":"application/json","Origin":"https://dinerouniversal.org"})
                    urllib.request.urlopen(rq, timeout=12)
                except Exception: pass
        threading.Thread(target=_sync_pw, daemon=True).start()
        return HTML_BASE.replace("__CONTENIDO__", "<div class=app><div class=card><h2 style='color:#10b981;'>Contrasena Maestra Actualizada!</h2><p style='color:#94a3b8;font-size:13px;'>Tu boveda local y respaldo en la red ya usan tu nueva clave.</p><a href='/'><button class=btn>LISTO</button></a></div></div>")
    except Exception:
        return HTML_BASE.replace("__CONTENIDO__", "<div class=app><div class=card><h3 style='color:#ef4444;'>Contrasena actual incorrecta</h3><a href='/'><button class=btn>VOLVER</button></a></div></div>"), 403

@app.route("/subir_respaldo_alias", methods=["POST"])
def subir_respaldo_alias_web():
    if not es_localhost() or request.form.get("csrf_token") != TOKEN_CSRF: return "Denegado", 403
    pwd = request.form.get("password", "")
    with open(ARCHIVO_BOVEDA, "r") as f: meta = json.load(f)
    mi_dir = meta["direccion_publica"]
    try:
        datos = descifrar_boveda_compat(pwd, meta)
        conn = conectar_db()
        row = conn.execute("SELECT alias FROM alias_directorio WHERE direccion = ? AND alias NOT LIKE '@s_%'", (mi_dir,)).fetchone()
        conn.close()
        if not row: return "Primero registra un @alias arriba", 400
        al = row["alias"]
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        salt_a = os.urandom(16); iv_a = os.urandom(12)
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt_a, iterations=120000)
        ct_a = AESGCM(kdf.derive(pwd.encode("utf-8"))).encrypt(iv_a, json.dumps(datos).encode("utf-8"), None)
        bov_cif = json.dumps({"v": 2, "salt": list(salt_a), "iv": list(iv_a), "ct": list(ct_a)})
        bov_h = hashlib.sha256(bov_cif.encode()).hexdigest()
        msg = f"ALIAS:{al}:{mi_dir}:{bov_h}".encode()
        sig_h = sign(bytes.fromhex(datos["priv"]), msg).hex()
        payload = {"alias": al, "direccion": mi_dir, "firma_pq": datos["pub"] + ":" + sig_h, "boveda_cifrada": bov_cif}
        req = urllib.request.Request("https://dun-protocol.onrender.com/api/registrar_alias", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0", "Origin": "https://dinerouniversal.org"}, method="POST")
        urllib.request.urlopen(req, timeout=12)
        return HTML_BASE.replace("__CONTENIDO__", f"<div class=app><div class=card><h2>{al} Sincronizado en la Nube</h2><p>Ya puedes abrir tu wallet desde cualquier PC o telefono solo con {al} y tu contrasena.</p><a href='/'><button class=btn>ENTRAR</button></a></div></div>")
    except Exception as e: return HTML_BASE.replace("__CONTENIDO__", f"<div class=app><div class=card><h3>Error: {html.escape(str(e))}</h3><a href='/'><button class=btn>VOLVER</button></a></div></div>"), 400

@app.route("/api/estado_red")
def api_estado_red():
    registrar_y_limpiar_nodos(request.remote_addr)
    conn = conectar_db()
    try:
        altura = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
        circ = fmt_dun(suministro_total_dec(conn))
        dif = calcular_dificultad(conn)
        ultimos = [dict(r) for r in conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 20").fetchall()]
    finally:
        conn.close()
    return {"protocolo": "DUN_v1_POST_QUANTUM", "nodos_activos": contar_nodos(), "altura": altura, "suministro_circulante": circ, "dificultad": dif, "ultimos_bloques": ultimos}

@app.route("/api/transmitir_tx", methods=["POST"])
def api_transmitir_tx():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=1800):
        return {"error": "Rate limit"}, 429
    datos_tx = request.get_json(silent=True) or {}
    de_dir = str(datos_tx.get("de", ""))
    para_dir = str(datos_tx.get("para", ""))
    monto_dec = validar_decimal_seguro(datos_tx.get("dun", "0"))
    fee_dec = validar_decimal_seguro(datos_tx.get("comision_dun", "0"))
    firma_pq = str(datos_tx.get("firma_pq", ""))
    tx_hash = str(datos_tx.get("tx_hash", ""))
    tx_nonce = str(datos_tx.get("tx_nonce", ""))

    if not (es_direccion_valida(de_dir) and es_direccion_valida(para_dir) and de_dir != para_dir and monto_dec and fee_dec):
        return {"error": "Transaccion invalida"}, 400
    if monto_dec < Decimal("0.001") or fee_dec < COMISION_MINIMA_DUN:
        return {"error": f"Monto minimo 0.001 DUN y comision minima {fmt_dun(COMISION_MINIMA_DUN)} DUN (Anti-Spam)"}, 400
    if fee_dec < calcular_comision_ultra_baja(monto_dec) or len(tx_hash) != 64 or ":" not in firma_pq:
        return {"error": "Formato de firma invalido"}, 400
    if not tx_nonce or len(tx_nonce) != 32:
        return {"error": "Nonce de transaccion obligatorio o invalido"}, 400
    canon1 = f"{HASH_GENESIS_OFICIAL}:{tx_nonce}:{de_dir}->{para_dir}:{str(monto_dec)}:{str(fee_dec)}"
    canon2 = f"{HASH_GENESIS_OFICIAL}:{tx_nonce}:{de_dir}->{para_dir}:{str(datos_tx.get('dun','')).strip()}:{str(datos_tx.get('comision_dun','')).strip()}"
    if tx_hash not in (hashlib.sha256(canon1.encode()).hexdigest(), hashlib.sha256(canon2.encode()).hexdigest()):
        return {"error": "Hash de transaccion manipulado"}, 400

    pub_hex, sig_hex = firma_pq.split(":", 1)
    try:
        pub_bytes = bytes.fromhex(pub_hex)
        sig_bytes = bytes.fromhex(sig_hex)
        if len(sig_bytes) >= 2000:
            if derivar_direccion_desde_pub(pub_bytes) != de_dir:
                return {"error": "La llave publica no pertenece al emisor"}, 403
            if not verificar_ml_dsa_65(pub_bytes, tx_hash.encode(), sig_bytes):
                return {"error": "Firma poscuantica ML-DSA-65 invalida"}, 400
        elif len(pub_hex) == 130 and pub_hex.startswith("04") and len(sig_hex) == 128:
            pk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_bytes)
            r_int = int(sig_hex[:64], 16)
            s_int = int(sig_hex[64:], 16)
            pk.verify(encode_dss_signature(r_int, s_int), tx_hash.encode(), ec.ECDSA(hashes.SHA256()))
        else:
            return {"error": "Algoritmo de firma no soportado"}, 400
    except Exception:
        return {"error": "Firma criptografica invalida"}, 400

    with cerrojo_red:
        conn = conectar_db()
        try:
            if conn.execute("SELECT COUNT(*) FROM transacciones WHERE bloque_indice = -1").fetchone()[0] >= 5000:
                return {"error": "Mempool saturada temporalmente"}, 429
            if conn.execute("SELECT COUNT(*) FROM transacciones WHERE de = ? AND bloque_indice = -1", (de_dir,)).fetchone()[0] >= 10:
                return {"error": "Maximo 10 transacciones pendientes en Mempool"}, 429
            if (monto_dec + fee_dec) > obtener_saldo_dec(conn, de_dir):
                return {"error": "Saldo insuficiente"}, 400
            conn.execute("INSERT INTO transacciones (bloque_indice, de, para, dun, comision_dun, firma_pq, tx_hash) VALUES (-1, ?, ?, ?, ?, ?, ?)",
                         (de_dir, para_dir, str(monto_dec), str(fee_dec), firma_pq, tx_hash))
            conn.commit()
            difundir_tx_a_pares(datos_tx)
        except sqlite3.IntegrityError:
            return {"error": "Transaccion duplicada (Replay bloqueado)"}, 409
        finally:
            conn.close()
    return {"ok": True}

@app.route("/api/nuevo_bloque", methods=["POST"])
def api_nuevo_bloque():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=1800):
        return {"error": "Rate limit"}, 429
    b = request.get_json(silent=True) or {}
    required = ("indice", "timestamp", "minero", "carril", "recompensa", "comisiones_dun", "dificultad", "hash_anterior", "nonce", "hash")
    if not all(k in b for k in required):
        return {"error": "Bloque incompleto"}, 400
    tx_hashes = b.get("tx_hashes", [])
    if not isinstance(tx_hashes, list) or len(tx_hashes) > 500:
        return {"error": "Lista tx_hashes invalida"}, 400
    with cerrojo_red:
        conn = conectar_db()
        try:
            bloques_act = [dict(r) for r in conn.execute("SELECT * FROM bloques ORDER BY indice ASC").fetchall()]
            if not bloques_act:
                return {"error": "Sin genesis"}, 400
            ult = bloques_act[-1]
            if int(b["indice"]) == int(ult["indice"]) and str(b["hash"]) == str(ult["hash"]):
                return {"ok": True, "msg": "Bloque ya registrado"}
            if int(b["indice"]) != int(ult["indice"]) + 1 or str(b["hash_anterior"]) != str(ult["hash"]):
                return {"error": "Altura o hash_anterior no coincide"}, 409
            rec_b = verificar_bloque_sobre_anterior(ult, b)
            if rec_b is None or (suministro_total_dec(conn) + rec_b) > MAX_SUMINISTRO_DUN:
                return {"error": "Bloque invalido por consenso"}, 400
            fees_calc = Decimal("0")
            for txh in tx_hashes:
                row_tx = conn.execute("SELECT comision_dun FROM transacciones WHERE tx_hash = ? AND bloque_indice = -1", (str(txh),)).fetchone()
                if not row_tx:
                    return {"error": "Transaccion desconocida o ya confirmada"}, 409
                fees_calc += Decimal(row_tx["comision_dun"])
            if fees_calc != Decimal(str(b["comisiones_dun"])):
                return {"error": "Comisiones del bloque no coinciden"}, 400
            if fees_calc > 0:
                acreditar_comision_al_pool_o1(conn, fees_calc)
            conn.execute(
                "INSERT INTO bloques (indice, timestamp, minero, carril, recompensa, comisiones_dun, dificultad, hash_anterior, nonce, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (int(b["indice"]), float(b["timestamp"]), str(b["minero"]), str(b["carril"]), str(b["recompensa"]),
                 str(b["comisiones_dun"]), int(b["dificultad"]), str(b["hash_anterior"]), str(b["nonce"]), str(b["hash"]))
            )
            for txh in tx_hashes:
                conn.execute("UPDATE transacciones SET bloque_indice = ? WHERE tx_hash = ?", (int(b["indice"]), str(txh)))
            conn.commit()
        finally:
            conn.close()
    registrar_y_limpiar_nodos(request.remote_addr)
    return {"ok": True}

@app.route("/api/staking_movil", methods=["POST"])
def api_staking_movil():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=60): return {"error": "Rate limit"}, 429
    d = request.get_json(silent=True) or {}
    mb_chk = validar_decimal_seguro(d.get("monto_bloqueado", "0"))
    if mb_chk is None or mb_chk < 0: return {"error": "Monto invalido"}, 400
    conn_chk = conectar_db()
    try:
        dir_chk = str(d.get("direccion","")).strip()
        stk_prev = Decimal(str((conn_chk.execute("SELECT monto_bloqueado FROM staking_usuarios WHERE direccion=?",(dir_chk,)).fetchone() or {"monto_bloqueado":"0"})["monto_bloqueado"]))
        max_real = obtener_saldo_dec(conn_chk, dir_chk) + stk_prev
        if mb_chk > max_real: return {"error": "Monto supera fondos reales en cadena"}, 400
    finally:
        conn_chk.close()
    if not permitir_peticion_api(request.remote_addr, limite_por_min=120):
        return {"error": "Rate limit"}, 429
    datos = request.get_json(silent=True) or {}
    accion = str(datos.get("accion", "")).strip()
    direccion = str(datos.get("direccion", "")).strip()
    monto_str = str(datos.get("monto", "0")).strip()
    tx_nonce = str(datos.get("tx_nonce", "")).strip()
    firma_pq = str(datos.get("firma_pq", "")).strip()
    if accion not in ("bloquear", "retirar") or not es_direccion_valida(direccion) or len(tx_nonce) != 32 or ":" not in firma_pq:
        return {"error": "Parametros de staking invalidos"}, 400
    pub_hex, sig_hex = firma_pq.split(":", 1)
    msg = f"STAKING:{accion}:{direccion}:{monto_str}:{tx_nonce}".encode()
    try:
        pub_b = bytes.fromhex(pub_hex)
        sig_b = bytes.fromhex(sig_hex)
        if derivar_direccion_desde_pub(pub_b) != direccion:
            return {"error": "Llave publica no corresponde"}, 403
        if len(sig_b) >= 2000:
            if not verificar_ml_dsa_65(pub_b, msg, sig_b):
                return {"error": "Firma ML-DSA-65 invalida"}, 400
        elif len(pub_hex) == 130 and pub_hex.startswith("04") and len(sig_hex) == 128:
            pk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_b)
            pk.verify(encode_dss_signature(int(sig_hex[:64], 16), int(sig_hex[64:], 16)), msg, ec.ECDSA(hashes.SHA256()))
        else:
            return {"error": "Firma no soportada"}, 400
    except Exception:
        return {"error": "Firma invalida"}, 400
    with cerrojo_red:
        conn = conectar_db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS nonces_staking_usados (tx_nonce TEXT PRIMARY KEY, ts REAL)")
            if conn.execute("SELECT 1 FROM nonces_staking_usados WHERE tx_nonce = ?", (tx_nonce,)).fetchone() or conn.execute("SELECT 1 FROM transacciones WHERE tx_hash = ?", (f"STK_{tx_nonce}",)).fetchone():
                return {"error": "Nonce de staking ya usado (Replay bloqueado)"}, 409
            conn.execute("INSERT INTO nonces_staking_usados (tx_nonce, ts) VALUES (?, ?)", (tx_nonce, time.time()))
            conn.execute("INSERT OR IGNORE INTO estado_staking_global VALUES (1, '0', '0', '0')")
            conn.execute("INSERT OR IGNORE INTO alias_directorio VALUES (?, ?, '')", (ALIAS_FUNDADOR_GENESIS, CEDULA_FUNDADOR_GENESIS))
            g = conn.execute("SELECT indice_recompensa_acumulada, total_staked FROM estado_staking_global WHERE id = 1").fetchone()
            if accion == "bloquear":
                monto = validar_decimal_seguro(monto_str)
                if not monto or monto < MINIMO_STAKING_DUN:
                    return {"error": f"Minimo {fmt_dun(MINIMO_STAKING_DUN)} DUN"}, 400
                if monto > obtener_saldo_dec(conn, direccion):
                    return {"error": "Saldo disponible insuficiente"}, 400
                if conn.execute("SELECT 1 FROM staking_usuarios WHERE direccion = ?", (direccion,)).fetchone():
                    bloq_act, _ = sincronizar_premio_usuario_o1(conn, direccion)
                    conn.execute("UPDATE staking_usuarios SET monto_bloqueado = ? WHERE direccion = ?", (str(bloq_act + monto), direccion))
                else:
                    conn.execute("INSERT INTO staking_usuarios VALUES (?, ?, ?, '0')", (direccion, str(monto), g["indice_recompensa_acumulada"]))
                conn.execute("UPDATE estado_staking_global SET total_staked = ? WHERE id = 1", (str(Decimal(g["total_staked"]) + monto),))
                conn.commit()
                return {"ok": True, "msg": f"{fmt_dun(monto)} DUN bloqueados en Staking O(1)"}
            else:
                if not conn.execute("SELECT 1 FROM staking_usuarios WHERE direccion = ?", (direccion,)).fetchone():
                    return {"error": "No tienes fondos en Staking"}, 400
                bloq_act, prem_act = sincronizar_premio_usuario_o1(conn, direccion)
                total_ret = bloq_act + prem_act
                if total_ret <= 0:
                    return {"error": "Nada para retirar"}, 400
                conn.execute("DELETE FROM staking_usuarios WHERE direccion = ?", (direccion,))
                nuevo_tot = max(Decimal("0"), Decimal(g["total_staked"]) - bloq_act)
                conn.execute("UPDATE estado_staking_global SET total_staked = ? WHERE id = 1", (str(nuevo_tot),))
                if prem_act > 0:
                    conn.execute("INSERT INTO transacciones (bloque_indice, de, para, dun, comision_dun, firma_pq, tx_hash) VALUES (-1, 'CAJA_COMISIONES_RED', ?, ?, '0', 'REAL_YIELD_FEE_PAYOUT', ?)", (direccion, str(prem_act), f"STK_{tx_nonce}"))
                conn.commit()
                return {"ok": True, "msg": f"Retirados {fmt_dun(total_ret)} DUN (capital + recompensas)"}
        finally:
            conn.close()

INTENTOS_REC_ALIAS = {}
@app.route("/api/recuperar_alias")
def api_recuperar_alias():
    al_q = str(request.args.get("alias", "")).strip().lower()
    if al_q and not al_q.startswith("@"): al_q = "@" + al_q
    clave_rl = (obtener_ip_real(), al_q)
    ahora_r = time.time()
    with cerrojo_memoria:
        hist_a = [t for t in INTENTOS_REC_ALIAS.get(clave_rl, []) if ahora_r - t < 600]
        if len(hist_a) >= 5:
            INTENTOS_REC_ALIAS[clave_rl] = hist_a
            return {"error": "Alias protegido temporalmente (max 5 consultas / 10 min)"}, 429
        hist_a.append(ahora_r)
        INTENTOS_REC_ALIAS[clave_rl] = hist_a
        if len(INTENTOS_REC_ALIAS) > 5000:
            INTENTOS_REC_ALIAS.clear()
    time.sleep(0.35)
    if not permitir_peticion_api(request.remote_addr, limite_por_min=15):
        return {"error": "Demasiados intentos, espera 1 minuto"}, 429
    al = str(request.args.get("alias", "")).strip().lower()
    if al and not al.startswith("@"):
        al = "@" + al
    conn = conectar_db()
    try:
        fila = conn.execute("SELECT alias, direccion, boveda_cifrada FROM alias_directorio WHERE alias = ?", (al,)).fetchone()
        if not fila:
            return {"error": "Alias no encontrado en la red"}, 404
        return {"ok": True, "alias": fila["alias"], "direccion": fila["direccion"], "boveda_cifrada": fila["boveda_cifrada"] or ""}
    finally:
        conn.close()

@app.route("/api/registrar_alias", methods=["POST"])
def api_registrar_alias():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=60):
        return {"error": "Rate limit"}, 429
    datos = request.get_json(silent=True) or {}
    al = str(datos.get("alias", "")).strip().lower()
    bov_cif = str(datos.get("boveda_cifrada", "")).strip()[:65536]
    direccion = str(datos.get("direccion", "")).strip()
    firma_pq = str(datos.get("firma_pq", ""))
    if not al.startswith("@"):
        al = "@" + al
    nombre_limpio = al[1:]
    if len(nombre_limpio) < 3 or len(nombre_limpio) > 20 or not nombre_limpio.replace("_", "").isalnum():
        return {"error": "Alias invalido"}, 400
    if not es_direccion_valida(direccion) or ":" not in firma_pq:
        return {"error": "Direccion o firma invalida"}, 400
    pub_hex, sig_hex = firma_pq.split(":", 1)
    if bov_cif:
        bov_hash = hashlib.sha256(bov_cif.encode()).hexdigest()
        mensaje_alias = f"ALIAS:{al}:{direccion}:{bov_hash}".encode()
    else:
        mensaje_alias = f"ALIAS:{al}:{direccion}".encode()
    try:
        pub_bytes = bytes.fromhex(pub_hex)
        sig_bytes = bytes.fromhex(sig_hex)
        if len(sig_bytes) >= 2000:
            if derivar_direccion_desde_pub(pub_bytes) != direccion:
                return {"error": "La llave publica no corresponde a la direccion"}, 403
            if not verificar_ml_dsa_65(pub_bytes, mensaje_alias, sig_bytes):
                return {"error": "Firma ML-DSA-65 invalida"}, 400
        elif len(pub_hex) == 130 and pub_hex.startswith("04") and len(sig_hex) == 128:
            pk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_bytes)
            r_int = int(sig_hex[:64], 16)
            s_int = int(sig_hex[64:], 16)
            pk.verify(encode_dss_signature(r_int, s_int), mensaje_alias, ec.ECDSA(hashes.SHA256()))
        else:
            return {"error": "Firma no soportada"}, 400
    except Exception:
        return {"error": "Error verificando firma de alias"}, 400

    with cerrojo_red:
        conn = conectar_db()
        try:
            ex_al = conn.execute("SELECT alias, direccion FROM alias_directorio WHERE alias = ? OR (direccion = ? AND alias NOT LIKE '@s_%' AND ? NOT LIKE '@s_%')", (al, direccion, al)).fetchone()
            if ex_al:
                if ex_al["alias"] == al and ex_al["direccion"] == direccion:
                    if bov_cif:
                        conn.execute("UPDATE alias_directorio SET boveda_cifrada = ? WHERE alias = ? AND direccion = ?", (bov_cif, al, direccion))
                        conn.commit()
                    return {"ok": True, "alias": al, "msg": "Identidad y respaldo cifrado vinculados"}
                return {"error": "Alias ocupado o esta wallet ya tiene una identidad unica permanente"}, 409
            if not al.startswith("@s_") and obtener_saldo_dec(conn, direccion) <= Decimal("0") and not conn.execute("SELECT 1 FROM staking_usuarios WHERE direccion = ? AND CAST(monto_bloqueado AS REAL) > 0", (direccion,)).fetchone():
                return {"error": "Necesitas saldo > 0 DUN para registrar un @alias publico (Anti-Bot)"}, 403
            conn.execute("INSERT INTO alias_directorio (alias, direccion, boveda_cifrada) VALUES (?, ?, ?)", (al, direccion, bov_cif))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}

@app.route("/api/htlc/<htlc_id>")
def api_htlc_estado(htlc_id):
    if not permitir_peticion_api(request.remote_addr): return {"error": "Rate limit"}, 429
    conn = conectar_db()
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS htlc_contratos (id TEXT PRIMARY KEY, de TEXT NOT NULL, para TEXT NOT NULL, dun TEXT NOT NULL, hashlock TEXT NOT NULL, bloque_expiracion INTEGER NOT NULL, estado TEXT NOT NULL, firma_pq TEXT NOT NULL)")
        r = conn.execute("SELECT * FROM htlc_contratos WHERE id = ?", (str(htlc_id)[:64],)).fetchone()
    finally: conn.close()
    if not r: return {"error": "HTLC no encontrado"}, 404
    return {"ok": True, "htlc": dict(r)}

@app.route("/api/htlc/crear", methods=["POST"])
def api_htlc_crear():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=60): return {"error": "Rate limit"}, 429
    d = request.get_json(silent=True) or {}
    de_d, pa_d = str(d.get("de","")).strip(), str(d.get("para","")).strip()
    hlock = str(d.get("hashlock","")).strip().lower()
    nonce = str(d.get("tx_nonce","")).strip()
    fpq = str(d.get("firma_pq","")).strip()
    dun_d = validar_decimal_seguro(d.get("dun","0"))
    try: bexp = int(d.get("bloque_expiracion", 0))
    except Exception: bexp = 0
    if not es_direccion_valida(de_d) or not es_direccion_valida(pa_d) or not dun_d or dun_d <= 0 or len(hlock) != 128 or len(nonce) != 32 or ":" not in fpq: return {"error": "Parametros HTLC invalidos"}, 400
    pub_h, sig_h = fpq.split(":", 1)
    msg = f"HTLC_CREAR:{de_d}:{pa_d}:{fmt_dun(dun_d)}:{hlock}:{bexp}:{nonce}".encode()
    try:
        pb, sb = bytes.fromhex(pub_h), bytes.fromhex(sig_h)
        if derivar_direccion_desde_pub(pb) != de_d or not verificar_ml_dsa_65(pb, msg, sb): return {"error": "Firma ML-DSA-65 invalida"}, 403
    except Exception: return {"error": "Firma invalida"}, 400
    hid = hashlib.sha256(msg).hexdigest()[:32]
    with cerrojo_red:
        conn = conectar_db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS htlc_contratos (id TEXT PRIMARY KEY, de TEXT NOT NULL, para TEXT NOT NULL, dun TEXT NOT NULL, hashlock TEXT NOT NULL, bloque_expiracion INTEGER NOT NULL, estado TEXT NOT NULL, firma_pq TEXT NOT NULL)")
            alt = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
            if bexp <= alt: return {"error": "bloque_expiracion debe ser mayor a altura actual"}, 400
            if conn.execute("SELECT 1 FROM htlc_contratos WHERE id = ?", (hid,)).fetchone(): return {"error": "HTLC duplicado"}, 409
            if obtener_saldo_dec(conn, de_d) < dun_d: return {"error": "Saldo insuficiente para HTLC"}, 400
            conn.execute("INSERT INTO htlc_contratos VALUES (?,?,?,?,?,?,?,?)", (hid, de_d, pa_d, fmt_dun(dun_d), hlock, bexp, "RETENIDO", fpq))
            conn.commit()
        finally: conn.close()
    return {"ok": True, "htlc_id": hid, "estado": "RETENIDO"}

@app.route("/api/htlc/cobrar", methods=["POST"])
def api_htlc_cobrar():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=60): return {"error": "Rate limit"}, 429
    d = request.get_json(silent=True) or {}
    hid = str(d.get("htlc_id","")).strip()[:64]
    pre = str(d.get("preimagen",""))
    if not hid or not pre or len(pre) > 256: return {"error": "Datos invalidos"}, 400
    with cerrojo_red:
        conn = conectar_db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS htlc_contratos (id TEXT PRIMARY KEY, de TEXT NOT NULL, para TEXT NOT NULL, dun TEXT NOT NULL, hashlock TEXT NOT NULL, bloque_expiracion INTEGER NOT NULL, estado TEXT NOT NULL, firma_pq TEXT NOT NULL)")
            r = conn.execute("SELECT * FROM htlc_contratos WHERE id = ? AND estado = 'RETENIDO'", (hid,)).fetchone()
            if not r: return {"error": "HTLC no disponible"}, 404
            if hashlib.sha3_512(pre.encode()).hexdigest() != r["hashlock"]: return {"error": "Preimagen SHA3-512 incorrecta"}, 403
            txh = hashlib.sha256(f"HTLC_SETTLE:{hid}:{pre}".encode()).hexdigest()
            conn.execute("UPDATE htlc_contratos SET estado = 'LIBERADO' WHERE id = ?", (hid,))
            conn.execute("INSERT INTO transacciones (bloque_indice, de, para, dun, comision_dun, firma_pq, tx_hash) VALUES (-1, ?, ?, ?, '0', ?, ?)", (r["de"], r["para"], r["dun"], r["firma_pq"], txh))
            conn.commit()
        finally: conn.close()
    return {"ok": True, "htlc_id": hid, "estado": "LIBERADO"}

@app.route("/api/htlc/reembolsar", methods=["POST"])
def api_htlc_reembolsar():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=60): return {"error": "Rate limit"}, 429
    d = request.get_json(silent=True) or {}
    hid = str(d.get("htlc_id","")).strip()[:64]
    with cerrojo_red:
        conn = conectar_db()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS htlc_contratos (id TEXT PRIMARY KEY, de TEXT NOT NULL, para TEXT NOT NULL, dun TEXT NOT NULL, hashlock TEXT NOT NULL, bloque_expiracion INTEGER NOT NULL, estado TEXT NOT NULL, firma_pq TEXT NOT NULL)")
            alt = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
            r = conn.execute("SELECT * FROM htlc_contratos WHERE id = ? AND estado = 'RETENIDO'", (hid,)).fetchone()
            if not r: return {"error": "HTLC no disponible"}, 404
            if alt < int(r["bloque_expiracion"]): return {"error": "Aun no vence bloque_expiracion"}, 400
            conn.execute("UPDATE htlc_contratos SET estado = 'REEMBOLSADO' WHERE id = ?", (hid,))
            conn.commit()
        finally: conn.close()
    return {"ok": True, "htlc_id": hid, "estado": "REEMBOLSADO"}

@app.route("/api/pares")
def api_pares():
    if not permitir_peticion_api(request.remote_addr): return {"error": "Rate limit"}, 429
    return {"ok": True, "pares": cargar_pares()}

@app.route("/api/bloques_desde")
def api_bloques_desde():
    if not permitir_peticion_api(request.remote_addr): return {"error": "Rate limit"}, 429
    desde = max(0, int(request.args.get("indice", 0)))
    conn = conectar_db()
    try:
        blks = [dict(r) for r in conn.execute("SELECT * FROM bloques WHERE indice >= ? ORDER BY indice ASC LIMIT 500", (desde,)).fetchall()]
        alt = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
    finally: conn.close()
    return {"ok": True, "altura": alt, "bloques": blks, "pares": cargar_pares()}

@app.route("/api/cadena_completa")
def api_cadena_completa():
    if not permitir_peticion_api(request.remote_addr):
        return {"error": "Rate limit"}, 429
    registrar_y_limpiar_nodos(request.remote_addr)
    guardar_par(request.headers.get("X-Nodo-Origen", ""))
    conn = conectar_db()
    try:
        bloques = [dict(r) for r in conn.execute("SELECT * FROM bloques ORDER BY indice ASC").fetchall()]
        txs = [dict(r) for r in conn.execute("SELECT * FROM transacciones WHERE bloque_indice >= 0 ORDER BY id ASC").fetchall()]
        alias = [dict(r) for r in conn.execute("SELECT * FROM alias_directorio").fetchall()]
        mempool = [dict(r) for r in conn.execute("SELECT * FROM transacciones WHERE bloque_indice = -1 ORDER BY id ASC LIMIT 201600").fetchall()]
        staking = [dict(r) for r in conn.execute("SELECT * FROM staking_usuarios").fetchall()]
        stk_g = dict(conn.execute("SELECT * FROM estado_staking_global WHERE id = 1").fetchone() or {})
    finally:
        conn.close()
    return {"bloques": bloques, "transacciones": txs, "mempool": mempool, "alias": alias, "staking": staking, "staking_global": stk_g, "pares": cargar_pares()}

@app.route("/")
def inicio():
    registrar_y_limpiar_nodos(request.remote_addr)
    if not os.path.exists(ARCHIVO_BOVEDA):
        if not es_localhost():
            return "<h2>Nodo DUN Activo. Visita <a href='/portal'>/portal</a> para descargar el software oficial.</h2>", 403
        form = f"""
        <div class="app">
            <div class="top-bar"><div class="marca"><span class="punto"></span> DUN Node v3.0</div><a href="/portal" class="pill">Portal ↗</a> <form method="post" action="/apagar_nodo" style="display:inline;margin:0;"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><button type="submit" class="pill" style="background:#dc2626;color:#fff;border:none;cursor:pointer;">Apagar Nodo</button></form></div>
            <div class="card" id="box-inicio">
                <h2 style="margin-top:0;text-align:center;">Bienvenido a Dinero Universal</h2>
                <p style="color:#94a3b8;font-size:13px;text-align:center;margin-bottom:18px;">Elige como deseas iniciar tu nodo poscuantico:</p>
                <button type="button" class="btn" style="background:#2563eb;margin-bottom:12px;font-size:15px;" onclick="document.getElementById('box-inicio').style.display='none';document.getElementById('box-restaurar').style.display='block';">RESTAURAR BOVEDA</button>
                <button type="button" class="btn" style="background:#059669;font-size:15px;" onclick="document.getElementById('box-inicio').style.display='none';document.getElementById('box-nueva').style.display='block';">ABRIR UNA NUEVA</button>
            </div>
            <div class="card" id="box-restaurar" style="display:none;">
                <button type="button" class="pill" style="margin-bottom:12px;cursor:pointer;" onclick="document.getElementById('box-restaurar').style.display='none';document.getElementById('box-inicio').style.display='block';">← Volver</button>
                <h2 style="margin-top:0;color:#38bdf8;">1. Restaurar con @Alias + Contrasena</h2>
                <form action="/restaurar_alias" method="post">
                    <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                    <input name="alias" type="text" maxlength="32" placeholder="Tu @Alias (ej: @dinerouniversal)" required>
                    <input name="password" type="password" maxlength="128" placeholder="Contrasena maestra" required>
                    <button type="submit" class="btn" style="background:#2563eb;">RESTAURAR CON @ALIAS</button>
                </form>
                <hr style="border-color:#1e293b;margin:14px 0;">
                <h3 style="color:#fbbf24;margin:6px 0;">2. Restaurar con 24 Palabras Semilla</h3>
                <form action="/restaurar_semilla" method="post">
                    <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                    <input name="semilla" type="text" maxlength="512" placeholder="Pega tus 24 palabras separadas por espacio" required>
                    <input name="password" type="password" maxlength="128" placeholder="Contrasena maestra" required>
                    <button type="submit" class="btn ambar">RESTAURAR CON 24 PALABRAS</button>
                </form>
                <hr style="border-color:#1e293b;margin:14px 0;">
                <h3 style="color:#10b981;margin:6px 0;">3. Restaurar con Archivo (.ENC)</h3>
                <form action="/subir_boveda" method="post" enctype="multipart/form-data">
                    <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                    <input name="archivo_enc" type="file" accept=".enc,.json" required>
                    <button type="submit" class="btn" style="background:#059669;">CARGAR ARCHIVO .ENC</button>
                </form>
            </div>
            <div class="card" id="box-nueva" style="display:none;">
                <button type="button" class="pill" style="margin-bottom:12px;cursor:pointer;" onclick="document.getElementById('box-nueva').style.display='none';document.getElementById('box-inicio').style.display='block';">← Volver</button>
                <h2 style="margin-top:0;color:#10b981;">Crear Boveda Poscuantica Nueva</h2>
                <form action="/crear_boveda" method="post">
                    <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                    <input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Crea una contrasena segura (max 128)" required>
                    <button type="submit" class="btn">CREAR WALLET NUEVA</button>
                </form>
            </div>
        </div>"""
        return HTML_BASE.replace("__CONTENIDO__", form)

    with open(ARCHIVO_BOVEDA, "r") as f:
        meta = json.load(f)
    mi_dir = meta["direccion_publica"]

    conn = conectar_db()
    try:
        altura = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
        circulante = fmt_dun(suministro_total_dec(conn))
        dificultad = calcular_dificultad(conn)
        mi_dun = fmt_dun(obtener_saldo_dec(conn, mi_dir))
        row_al = conn.execute("SELECT alias FROM alias_directorio WHERE direccion = ? AND alias NOT LIKE '@s_%'", (mi_dir,)).fetchone()
        mi_alias = html.escape(row_al["alias"]) if row_al else None

        mi_staked_dec, mis_premios_dec = (Decimal("0"), Decimal("0"))
        if conn.execute("SELECT 1 FROM staking_usuarios WHERE direccion = ? AND CAST(monto_bloqueado AS REAL) > 0", (mi_dir,)).fetchone():
            mi_staked_dec, mis_premios_dec = sincronizar_premio_usuario_o1(conn, mi_dir)
            conn.commit()
        g_stk = conn.execute("SELECT total_staked FROM estado_staking_global WHERE id = 1").fetchone()
        total_red_staked = fmt_dun(g_stk["total_staked"]) if g_stk else "0"

        retenidos = conn.execute("SELECT * FROM pagos_protegidos WHERE (de = ? OR para = ?) AND estado = 'RETENIDO'", (mi_dir, mi_dir)).fetchall()
        ultimos = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 8").fetchall()
    finally:
        conn.close()

    movs = "".join([
        f"<div class='fila'><div><b>Bloque #{b['indice']}</b><br><span style='font-size:11px;color:#64748b;'>Carril {html.escape(str(b['carril']))} • Dif {b['dificultad']}</span></div><div style='color:#10b981;font-weight:700;'>+{fmt_dun(b['recompensa'])} DUN</div></div>"
        for b in ultimos
    ])

    escrow_html = ""
    if es_localhost() and retenidos:
        items_escrow = ""
        for p in retenidos:
            if p["de"] == mi_dir:
                items_escrow += f"""
                <div class="fila">
                    <div><b style="color:#fbbf24;">Enviado con PIN: {fmt_dun(p['dun'])} DUN</b><br><span style="font-size:11px;color:#94a3b8;">Para: {html.escape(p['para'][:14])}... (Caduca 24h)</span></div>
                    <form action="/cancelar_pin" method="post" style="margin:0;">
                        <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                        <input type="hidden" name="id_pago" value="{html.escape(p['id'])}">
                        <button type="submit" class="rojo">Cancelar</button>
                    </form>
                </div>"""
            elif p["para"] == mi_dir:
                intentos_rest = max(0, 3 - p["intentos_fallidos"])
                items_escrow += f"""
                <div class="fila">
                    <div><b style="color:#10b981;">Por Cobrar: +{fmt_dun(p['dun'])} DUN</b><br><span style="font-size:11px;color:#94a3b8;">Intentos PIN restantes: {intentos_rest}</span></div>
                    <form action="/reclamar_pin" method="post" style="margin:0;display:flex;gap:5px;">
                        <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                        <input type="hidden" name="id_pago" value="{html.escape(p['id'])}">
                        <input name="pin_ingresado" placeholder="PIN" maxlength="4" required style="width:65px;padding:6px;margin:0;">
                        <button type="submit" class="rojo" style="background:#10b981;">Cobrar</button>
                    </form>
                </div>"""
        escrow_html = f"<div class='card' style='border-color:#f59e0b;'><div class='titulo' style='color:#fbbf24;'>Pagos Protegidos con PIN</div>{items_escrow}</div>"

    local_html = ""
    if es_localhost():
        retiro_html = ""
        if mi_staked_dec > 0 or mis_premios_dec > 0:
            total_retirable = fmt_dun(mi_staked_dec + mis_premios_dec)
            retiro_html = f"""
            <hr style="border-color:#1e293b;margin:14px 0;">
            <div class="titulo" style="color:#10b981;">Retiro Libre Cuando Quieras (Parcial o Total)</div>
            <form action="/retirar_staking" method="post">
                <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                <input id="input-ret" name="monto_retiro" type="number" step="0.00000001" placeholder="Monto a retirar (Max: {fmt_dun(mi_staked_dec)} DUN)">
                <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:10px;"><button type="button" onclick="setPctRet(0.25)" style="background:#1e293b;color:#10b981;border:1px solid #065f46;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">25%</button><button type="button" onclick="setPctRet(0.50)" style="background:#1e293b;color:#10b981;border:1px solid #065f46;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">50%</button><button type="button" onclick="setPctRet(0.75)" style="background:#1e293b;color:#10b981;border:1px solid #065f46;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">75%</button><button type="button" onclick="setPctRet(1.00)" style="background:#1e293b;color:#10b981;border:1px solid #065f46;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">100%</button></div>
                <input name="password" type="password" placeholder="Contrasena de Boveda (Firma ML-DSA-65)" required>
                <button type="submit" name="modo" value="parcial" class="btn verde" style="margin-bottom:8px;">RETIRAR MONTO + COBRAR GANANCIAS</button>
                <button type="submit" name="modo" value="todo" class="btn" style="background:#334155;">RETIRAR TODO ({total_retirable} DUN)</button>
            </form>"""

        alias_bloque_html = ""
        if not mi_alias:
            alias_bloque_html = f"""
            <div class="titulo">Registrar @Alias Unico e Irrepetible</div>
            <form action="/alias" method="post">
                <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                <input name="alias" maxlength="21" placeholder="Ej: @dinerouniversal" required>
                <input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Tu contrasena de boveda (para firmar)" required>
                <button type="submit" class="btn">FIRMAR Y RECLAMAR USUARIO UNICO</button>
            </form>
            <hr style="border-color:#1e293b;margin:14px 0;">"""
        else:
            alias_bloque_html = f"""
            <div style="background:#0b0e14;padding:10px;border-radius:12px;margin-bottom:14px;text-align:center;border:1px solid #1e293b;">
                <span style="font-size:11px;color:#94a3b8;">Usuario Unico Verificado:</span><br>
                <b style="color:#38bdf8;font-size:15px;">{mi_alias}</b>
            </div>"""

        local_html = f"""
        <div id="p-enviar" class="panel">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                <span class="titulo" style="margin:0;">Enviar DUN</span>
                <span style="font-size:12px;color:#10b981;font-weight:700;">Disponible: <span id="disp-enviar">{mi_dun}</span> DUN</span>
            </div>
            <form action="/enviar" method="post">
                <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                <input name="destino" placeholder="@alias o direccion DUN1_..." required>
                <div style="display:flex;gap:8px;margin-bottom:10px;">
                    <input id="input-monto" name="monto" type="number" step="0.00000001" placeholder="Cantidad DUN" required style="margin:0;flex:1;">
                    <button type="button" onclick="ponerMax()" style="background:#1e293b;color:#38bdf8;border:1px solid #38bdf8;border-radius:14px;padding:0 14px;font-weight:800;font-size:12px;cursor:pointer;">MAX</button>
                </div>
                <div id="preview-fee" style="font-size:11px;color:#94a3b8;margin-bottom:10px;">Comision de red: 0.01% (min 0.00001 DUN)</div>
                <input name="pin" maxlength="4" placeholder="PIN 4 digitos (Opcional)">
                <input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Contrasena maestra" required>
                <button type="submit" class="btn verde">ENVIAR PAGO INSTANTANEO</button>
            </form>
        </div>

        <div id="p-staking" class="panel">
            <div class="titulo" style="color:#a78bfa;">Staking Libre Cero-Inflacion</div>
            <p style="font-size:12px;color:#94a3b8;margin-top:0;">Gana el <b>100% de las comisiones reales (0.01%)</b> de cada transaccion. Sin candados de tiempo: <b>retira parcial o totalmente cuando desees</b>.</p>
            <div class="stat-grid">
                <div class="stat-box">
                    <div style="font-size:11px;color:#94a3b8;">Tu Staking Activo</div>
                    <div style="font-size:18px;font-weight:800;color:#a78bfa;">{fmt_dun(mi_staked_dec)} DUN</div>
                </div>
                <div class="stat-box">
                    <div style="font-size:11px;color:#94a3b8;">Ganado por Fees</div>
                    <div style="font-size:18px;font-weight:800;color:#10b981;">+{fmt_dun(mis_premios_dec)} DUN</div>
                </div>
            </div>
            <form action="/hacer_staking" method="post">
                <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                <input id="input-stk" name="monto_stk" type="number" step="0.00000001" placeholder="Cantidad a depositar (Minimo 1 DUN)" required>
                <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:10px;">
                    <button type="button" onclick="setPctStk(0.25)" style="background:#1e293b;color:#a78bfa;border:1px solid #4c1d95;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">25%</button>
                    <button type="button" onclick="setPctStk(0.50)" style="background:#1e293b;color:#a78bfa;border:1px solid #4c1d95;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">50%</button>
                    <button type="button" onclick="setPctStk(0.75)" style="background:#1e293b;color:#a78bfa;border:1px solid #4c1d95;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">75%</button>
                    <button type="button" onclick="setPctStk(1.00)" style="background:#1e293b;color:#a78bfa;border:1px solid #4c1d95;border-radius:10px;padding:7px 0;font-weight:800;font-size:12px;cursor:pointer;">100%</button>
                </div>
                <input name="password" type="password" placeholder="Contrasena de Boveda (Firma ML-DSA-65)" required>
                <button type="submit" class="btn morado">DEPOSITAR EN STAKING</button>
            </form>
            {retiro_html}
            <div style="font-size:11px;color:#64748b;text-align:center;margin-top:10px;">Pool Global Activo: {total_red_staked} DUN</div>
        </div>

        <div id="p-llaves" class="panel">
<div style="background:linear-gradient(135deg,#0f172a,#1e1b4b);border:1px solid #4c1d95;border-radius:14px;padding:12px;margin-bottom:14px;"><div style="font-size:11px;font-weight:800;color:#fbbf24;letter-spacing:.5px;">CEDULA CRIPTOGRAFICA FUNDADORA GENESIS #0 (ML-DSA-65)</div><div style="font-size:11px;color:#cbd5e1;margin-top:4px;">1. Direccion: <b>{mi_dir[:16]}...</b> &bull; 2. Alias: <b style="color:#38bdf8">{mi_alias or "Sin registrar"}</b><br>3. Semilla 24 Palabras + 4. Archivo .enc + Contrasena ligados criptograficamente.</div></div>
            {alias_bloque_html}
            <div class="titulo" style="color:#fbbf24;">Ver 24 Palabras Secretas</div>
            <form action="/semilla" method="post">
                <input type="hidden" name="csrf_token" value="{TOKEN_CSRF}">
                <input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Contrasena maestra" required>
                <button type="submit" class="btn ambar">REVELAR 24 PALABRAS</button>
            </form>
            <hr style="border-color:#1e293b;margin:14px 0;">
            <h3 style="color:#f43f5e;margin:6px 0;">🔑 Cambiar Contrasena Maestra</h3><form action="/cambiar_password" method="post"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><input name="pwd_actual" type="password" maxlength="128" placeholder="Contrasena actual" required><input name="pwd_nueva" type="password" autocomplete="new-password" maxlength="128" placeholder="Nueva contrasena maestra (min 6)" required><button type="submit" class="btn" style="background:#e11d48;">ACTUALIZAR CONTRASENA MAESTRA</button></form><hr style="border-color:#1e293b;margin:14px 0;"><a href="/respaldar_boveda"><button type="button" class="btn" style="background:#334155;">⬇ DESCARGAR COPIA BOVEDA (.ENC)</button></a><hr style="border-color:#1e293b;margin:14px 0;"><h3 style="color:#38bdf8;margin:6px 0;">1. Restaurar con @Alias + Contrasena</h3><form action="/restaurar_alias" method="post"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><input name="alias" type="text" maxlength="32" placeholder="Tu @Alias (ej: @juan)" required><input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Contrasena maestra" required><button type="submit" class="btn" style="background:#2563eb;">RESTAURAR DESDE LA RED</button></form><hr style="border-color:#1e293b;margin:14px 0;"><h3 style="color:#10b981;margin:6px 0;">2. Subir Copia de Boveda (.ENC)</h3><form action="/subir_boveda" method="post" enctype="multipart/form-data"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><input name="archivo_enc" type="file" accept=".enc,.json" required><button type="submit" class="btn" style="background:#059669;">CARGAR ARCHIVO .ENC</button></form><hr style="border-color:#1e293b;margin:14px 0;"><h3 style="color:#fbbf24;margin:6px 0;">3. Restaurar con 24 Palabras Secretas</h3><form action="/restaurar_semilla" method="post"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><input name="semilla" type="text" maxlength="512" placeholder="Pega tus 24 palabras separadas por espacio" required><input name="password" type="password" autocomplete="new-password" maxlength="128" placeholder="Nueva contrasena maestra" required><button type="submit" class="btn ambar">RESTAURAR CON 24 PALABRAS</button></form>
        </div>"""

    alias_display = mi_alias if mi_alias else "Sin @alias registrado"

    cuerpo = f"""
    <div class="app">
        <div class="top-bar">
            <div class="marca"><span class="punto"></span> DUN Wallet</div>
            <a href="/portal" class="pill">Portal Oficial ↗</a> <a href="/mempool" target="dun_mempool" class="pill" style="background:#78350f;color:#fbbf24;">Mempool ↗</a> <form method="post" action="/apagar_nodo" style="display:inline;margin:0;"><input type="hidden" name="csrf_token" value="{TOKEN_CSRF}"><button type="submit" class="pill" style="background:#dc2626;color:#fff;border:none;cursor:pointer;">Apagar Nodo</button></form>
        </div>
        <div class="hero">
            <div class="saldo" id="dun">{mi_dun} DUN</div>
            <div class="sub">$0.00 DolarDUN • Staking: {fmt_dun(mi_staked_dec)} DUN</div>
            <div class="alias">{alias_display}</div>
        </div>
        <div class="acciones">
            {"<div class='act' onclick=\"ver('p-enviar')\"><div class='btn-c'>↑</div><span>Enviar</span></div>" if es_localhost() else ""}
            <div class="act" onclick="ver('p-recibir')"><div class='btn-c'>↓</div><span>Recibir</span></div>
            <div class="act" onclick="ver('p-minar')"><div class='btn-c'>⚡</div><span>Minar</span></div>
            {"<div class='act' onclick=\"ver('p-staking')\"><div class='btn-c'>💎</div><span>Staking</span></div>" if es_localhost() else ""}
            {"<div class='act' onclick=\"ver('p-llaves')\"><div class='btn-c'>🛡️</div><span>Llaves</span></div>" if es_localhost() else ""}
        </div>
        {local_html}
        {escrow_html}
        <div id="p-recibir" class="panel" style="text-align:center;">
            <div class="titulo">Tu Direccion Publica</div>
            <div style="background:#fff;padding:12px;border-radius:16px;display:inline-block;margin:10px 0;"><img width="170" height="170" src="/qr?texto={html.escape(mi_dir)}"></div>
            <div class="dir-box">{html.escape(mi_dir)}</div>
            <button class="btn" onclick="navigator.clipboard.writeText('{html.escape(mi_dir)}');alert('Copiado')">COPIAR DIRECCION</button>
        </div>
        <div id="p-minar" class="panel" style="display:block;">
            <div class="titulo">Mineria Activa ({contar_nodos()} Nodos)</div>
            <select id="carril">
                <option value="PC">Nodo Completo PC (100% = 50 DUN)</option>
            </select>
            <div style="display:flex;justify-content:space-between;font-size:12px;color:#64748b;margin-bottom:8px;">
                <span id="blk">Bloque #{altura} (Dif {dificultad})</span>
                <span id="circ">{circulante} / 21M DUN</span>
            </div>
            <div class="status" id="estado">Listo para minar...</div>
        </div>
        <div class="card">
            <div class="titulo">Ultimos Bloques Sellados</div>
            <div id="movs">{movs}</div>
        </div>
    </div>
    <script>
        var saldoActualNum = parseFloat("{mi_dun}") || 0;
function setPctRet(p){{var el=document.getElementById("input-ret");if(el)el.value=(parseFloat("{fmt_dun(mi_staked_dec)}")*p).toFixed(8);}}setInterval(function(){{fetch("/api/estado_red?t="+Date.now(),{{cache:"no-store"}}).then(r=>r.json()).then(d=>{{var b=document.getElementById("mp-live-box");if(b)b.innerText=(d.tx_pendientes||0)+" TXs en mempool | Bloque #"+d.altura+" | Suministro: "+d.suministro_circulante+" DUN";}}).catch(()=>{{}});}},5000);
        function setPctStk(pct) {{
            if (saldoActualNum <= 0) {{
                document.getElementById('input-stk').value = "0";
                return;
            }}
            var val = (saldoActualNum * pct).toFixed(8).replace(/\\.?0+$/, "");
            document.getElementById('input-stk').value = val;
        }}
        function ponerMax() {{
            if (saldoActualNum <= 0.00001) {{
                document.getElementById('input-monto').value = "0";
                return;
            }}
            var fee = Math.max(saldoActualNum * 0.0001, 0.00001);
            var maxEnvio = Math.max(0, saldoActualNum - fee);
            document.getElementById('input-monto').value = maxEnvio.toFixed(8).replace(/\\.?0+$/, "");
            document.getElementById('preview-fee').innerText = "Comision exacta incluida: " + fee.toFixed(8).replace(/\\.?0+$/, "") + " DUN";
        }}
        function ver(id) {{
            ['p-enviar','p-recibir','p-minar','p-staking','p-llaves'].forEach(x => {{
                var el = document.getElementById(x);
                if (el) el.style.display = (x === id && el.style.display !== 'block') ? 'block' : 'none';
            }});
        }}
        var minandoAhora = false;
        async function cicloMinado() {{
            if (minandoAhora) return;
            minandoAhora = true;
            var carril = document.getElementById('carril').value;
            try {{
                var res = await fetch('/minar_auto?carril=' + carril);
                var data = await res.json();
                if (data.ok) {{
                    document.getElementById('dun').innerText = data.dun + ' DUN';
                    saldoActualNum = parseFloat(data.dun) || 0;
                    var de = document.getElementById('disp-enviar');
                    if (de) de.innerText = data.dun;
                    document.getElementById('blk').innerText = 'Bloque #' + data.altura + ' (Dif ' + data.dif + ')';
                    document.getElementById('circ').innerText = data.circ + ' / 21M DUN';
                    document.getElementById('estado').innerText = 'Bloque #' + (data.altura - 1) + ' minado (+' + data.ganado + ' DUN)!';
                    document.getElementById('movs').innerHTML = data.html_movs;
                }} else {{
                    document.getElementById('estado').innerText = data.msg;
                }}
            }} catch (e) {{
                document.getElementById('estado').innerText = 'Sincronizando...';
            }} finally {{
                minandoAhora = false;
            }}
        }}
        setTimeout(cicloMinado, 2000);
        setInterval(cicloMinado, 6000);
    function calcUsdPc(v){{const t=parseFloat(document.getElementById("pc-tasa-usd").innerText||"0");const inp=document.getElementById("pc-dun-in");if(inp&&t>0&&parseFloat(v)>0)inp.value=(parseFloat(v)/t).toFixed(4);}}fetch("/api/precio_dun").then(r=>r.json()).then(d=>{{const el=document.getElementById("pc-tasa-usd");if(el&&d.precio_usd)el.innerText=d.precio_usd;}}).catch(()=>{{}});
</script>"""
    return HTML_BASE.replace("__CONTENIDO__", cuerpo)

@app.route("/cancelar_pin", methods=["POST"])
def cancelar_pin():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    id_pago = request.form.get("id_pago", "")
    with cerrojo_red:
        conn = conectar_db()
        try:
            conn.execute("UPDATE pagos_protegidos SET estado = 'CANCELADO' WHERE id = ? AND estado = 'RETENIDO'", (id_pago,))
            conn.commit()
        finally:
            conn.close()
    return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h2 style='color:#38bdf8;'>Fondos y Comision Recuperados!</h2><a href='/'><button class='btn'>LISTO</button></a></div></div>")

@app.route("/hacer_staking", methods=["POST"])
def hacer_staking():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    monto = validar_decimal_seguro(request.form.get("monto_stk", ""))
    if not monto or monto < MINIMO_STAKING_DUN:
        return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h3>El deposito minimo en Staking es {fmt_dun(MINIMO_STAKING_DUN)} DUN</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
    pwd_stk = request.form.get("password", "")
    with open(ARCHIVO_BOVEDA, "r") as f:
        bov_s = json.load(f)
    mi_dir = bov_s["direccion_publica"]
    sec_s = descifrar_boveda_compat(pwd_stk, bov_s)
    if not sec_s:
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Contrasena incorrecta para firmar Staking</h3><a href='/' ><button class='btn'>VOLVER</button></a></div></div>"), 403
    with cerrojo_red:
        conn = conectar_db()
        try:
            if monto > obtener_saldo_dec(conn, mi_dir):
                return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Saldo disponible insuficiente</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>")
            g = conn.execute("SELECT indice_recompensa_acumulada, total_staked FROM estado_staking_global WHERE id = 1").fetchone()
            if conn.execute("SELECT 1 FROM staking_usuarios WHERE direccion = ?", (mi_dir,)).fetchone():
                bloq_actual, _ = sincronizar_premio_usuario_o1(conn, mi_dir)
                conn.execute("UPDATE staking_usuarios SET monto_bloqueado = ? WHERE direccion = ?", (str(bloq_actual + monto), mi_dir))
            else:
                conn.execute("INSERT INTO staking_usuarios VALUES (?, ?, ?, '0')", (mi_dir, str(monto), g["indice_recompensa_acumulada"]))
            conn.execute("UPDATE estado_staking_global SET total_staked = ? WHERE id = 1", (str(Decimal(g["total_staked"]) + monto),))
            row_s = conn.execute("SELECT monto_bloqueado FROM staking_usuarios WHERE direccion=?", (mi_dir,)).fetchone()
            mb_nuevo = row_s["monto_bloqueado"] if row_s else "0"
            conn.commit()
            tx_n_s=secrets.token_hex(16); m_s=fmt_dun(monto); msg_s=f"STAKING:bloquear:{mi_dir}:{m_s}:{tx_n_s}".encode(); sig_s=sign(bytes.fromhex(sec_s["priv"]),msg_s).hex(); pay_s={"accion":"bloquear","direccion":mi_dir,"monto":m_s,"monto_bloqueado":mb_nuevo,"tx_nonce":tx_n_s,"firma_pq":sec_s["pub"]+":"+sig_s};
            threading.Thread(target=lambda: [requests.post(u+"/api/staking_movil", json=pay_s, timeout=8, headers={"Origin":"https://dinerouniversal.org"}) for u in list(dict.fromkeys(["https://dun-protocol.onrender.com"]+cargar_pares()))], daemon=True).start()
        finally:
            conn.close()
    return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h2 style='color:#a78bfa;'>{fmt_dun(monto)} DUN en Staking!</h2><p style='color:#94a3b8;font-size:13px;'>Retiro libre parcial o total en cualquier segundo.</p><a href='/'><button class='btn'>LISTO</button></a></div></div>")

@app.route("/retirar_staking", methods=["POST"])
def retirar_staking():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    modo = request.form.get("modo", "todo")
    monto_parcial = validar_decimal_seguro(request.form.get("monto_retiro", ""))
    pwd_stk = request.form.get("password", "")
    with open(ARCHIVO_BOVEDA, "r") as f:
        bov_s = json.load(f)
    mi_dir = bov_s["direccion_publica"]
    sec_s = descifrar_boveda_compat(pwd_stk, bov_s)
    if not sec_s:
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Contrasena incorrecta para firmar Staking</h3><a href='/' ><button class='btn'>VOLVER</button></a></div></div>"), 403
    with cerrojo_red:
        conn = conectar_db()
        try:
            bloqueado, ganancia = sincronizar_premio_usuario_o1(conn, mi_dir)
            conn.execute("INSERT OR IGNORE INTO estado_staking_global VALUES (1, '0', '0', '0')")
            g = conn.execute("SELECT total_staked FROM estado_staking_global WHERE id = 1").fetchone()
            total_global = Decimal(g["total_staked"])
            if modo == "parcial":
                if not monto_parcial or monto_parcial > bloqueado:
                    return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Monto de retiro invalido</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
                capital_retirado = monto_parcial
                capital_restante = bloqueado - capital_retirado
            else:
                capital_retirado = bloqueado
                capital_restante = Decimal("0")
            if ganancia > 0:
                tx_h = hashlib.sha256(f"{HASH_GENESIS_OFICIAL}:{secrets.token_hex(16)}:STAKE_PAYOUT".encode()).hexdigest()
                conn.execute("INSERT INTO transacciones (bloque_indice, de, para, dun, comision_dun, firma_pq, tx_hash) VALUES (-1, 'CAJA_COMISIONES_RED', ?, ?, '0', 'REAL_YIELD_FEE_PAYOUT', ?)",
                             (mi_dir, str(ganancia), tx_h))
                difundir_tx_a_pares({"de": "CAJA_COMISIONES_RED", "para": mi_dir, "dun": str(ganancia), "comision_dun": "0", "firma_pq": "REAL_YIELD_FEE_PAYOUT", "tx_hash": tx_h})
            conn.execute("UPDATE estado_staking_global SET total_staked = ? WHERE id = 1", (str(max(Decimal("0"), total_global - capital_retirado)),))
            if capital_restante <= 0:
                conn.execute("DELETE FROM staking_usuarios WHERE direccion = ?", (mi_dir,))
            else:
                conn.execute("UPDATE staking_usuarios SET monto_bloqueado = ?, recompensas_pendientes = '0' WHERE direccion = ?", (str(capital_restante), mi_dir))
            conn.commit()
            if capital_restante <= 0:
                tx_nr=secrets.token_hex(16); mr_s=fmt_dun(capital_retirado); msg_r=f"STAKING:retirar:{mi_dir}:{mr_s}:{tx_nr}".encode(); sig_r=sign(bytes.fromhex(sec_s["priv"]),msg_r).hex(); pay_r={"accion":"retirar","direccion":mi_dir,"monto":mr_s,"tx_nonce":tx_nr,"firma_pq":sec_s["pub"]+":"+sig_r}
                threading.Thread(target=lambda: [requests.post(u+"/api/staking_movil", json=pay_r, timeout=8, headers={"Origin":"https://dinerouniversal.org"}) for u in list(dict.fromkeys(["https://onrender.com"]+cargar_pares()))], daemon=True).start()
        finally:
            conn.close()
    return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h2 style='color:#10b981;'>Retiro Exitoso (+{fmt_dun(capital_retirado + ganancia)} DUN)!</h2><a href='/'><button class='btn'>LISTO</button></a></div></div>")

@app.route("/minar_auto")
def minar_auto():
    global RETO_ACTUAL
    if not es_localhost():
        return {"ok": False, "msg": "Mineria remota solo via Stratum o Nodo P2P"}, 403
    ip = request.remote_addr
    registrar_y_limpiar_nodos(ip)
    if not os.path.exists(ARCHIVO_BOVEDA):
        return {"ok": False, "msg": "Crea tu wallet primero"}
    conn = conectar_db()
    try:
        ultimo = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 1").fetchone()
        ahora = time.time()
        if (ahora - float(ultimo["timestamp"])) < INTERVALO_MINIMO_BLOQUE_SEG:
            espera = int(INTERVALO_MINIMO_BLOQUE_SEG - (ahora - float(ultimo["timestamp"])))
            return {"ok": False, "msg": f"Sincronizando bloque global ({espera}s)..."}
        carril = request.args.get("carril", "PC")
        if carril not in CARRILES:
            carril = "PC"
        if carril == "MOVIL":
            ult = ultimo_minado_movil.get(ip, 0)
            if ahora - ult < COOLDOWN_MOVIL_SEG:
                return {"ok": False, "msg": f"Cooldown Movil: espera {int(COOLDOWN_MOVIL_SEG - (ahora - ult))}s"}
        with open(ARCHIVO_BOVEDA, "r") as f:
            mi_dir = json.load(f)["direccion_publica"]
        dif = calcular_dificultad(conn, carril)
        objetivo = "0" * min(dif, 64)
        indice = int(ultimo["indice"]) + 1
        recompensa = (calcular_recompensa_base(indice) * CARRILES[carril]).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        circ = suministro_total_dec(conn)
        if circ + recompensa > MAX_SUMINISTRO_DUN:
            recompensa = max(Decimal("0"), MAX_SUMINISTRO_DUN - circ)
        rec_str = fmt_dun(recompensa)
        hash_ant = ultimo["hash"]
    finally:
        conn.close()

    encontrado = False
    hash_b = ""
    nonce = 0
    inicio_n = secrets.randbelow(10**12)
    for n in range(inicio_n, inicio_n + 6000):
        h = calcular_hash_bloque_pq(indice, mi_dir, carril, rec_str, hash_ant, n)
        if h.startswith(objetivo):
            nonce = n
            hash_b = h
            encontrado = True
            break
    if not encontrado:
        return {"ok": False, "msg": "Minando bloque, siguiente ronda..."}

    with cerrojo_red:
        conn = conectar_db()
        try:
            res, err = sellar_bloque_consenso(conn, mi_dir, carril, str(nonce), hash_cliente=hash_b, audit_hash=hash_ant)
            if err:
                return {"ok": False, "msg": err}
            if carril == "MOVIL":
                ultimo_minado_movil[ip] = time.time()
            conn.commit()
            RETO_ACTUAL = secrets.token_hex(16)
            saldo = fmt_dun(obtener_saldo_dec(conn, mi_dir))
            nuevo_circ = fmt_dun(suministro_total_dec(conn))
            ultimos = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 8").fetchall()
        finally:
            conn.close()
    difundir_bloque_a_pares(res["bloque"])
    html_movs = "".join([
        f"<div class='fila'><div><b>Bloque #{b['indice']}</b><br><span style='font-size:11px;color:#64748b;'>Carril {html.escape(str(b['carril']))} &bull; Dif {b['dificultad']}</span></div><div style='color:#10b981;font-weight:700;'>+{fmt_dun(b['recompensa'])} DUN</div></div>"
        for b in ultimos
    ])
    return {"ok": True, "dun": saldo, "ganado": res["recompensa"], "altura": res["indice"] + 1, "dif": res["dif"], "circ": nuevo_circ, "html_movs": html_movs}

@app.route("/api/anunciar_nodo", methods=["POST", "OPTIONS"])
def api_anunciar_nodo():
    if request.method == "OPTIONS":
        return "", 204
    if not permitir_peticion_api(request.remote_addr, limite_por_min=180):
        return {"error": "Rate limit"}, 429
    datos = request.get_json(silent=True) or {}
    url_nodo = str(datos.get("url", "")).strip().rstrip("/")
    if not es_par_seguro(url_nodo):
        return {"error": "URL de nodo no valida o privada"}, 400
    try:
        r = requests.get(f"{url_nodo}/api/estado_red", timeout=12, headers={"User-Agent":"Mozilla/5.0","Origin":"https://dinerouniversal.org"}, allow_redirects=False)
        if r.status_code == 200 and r.json().get("protocolo") == "DUN_v1_POST_QUANTUM":
            guardar_par(url_nodo)
            return {"ok": True, "pares": cargar_pares()[:20]}
    except Exception:
        pass
    return {"error": "Nodo no responde al protocolo DUN"}, 400

@app.route("/movil")
def app_movil_nodo():
    ruta_w = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wallet.html")
    if not os.path.exists(ruta_w):
        ruta_w = r"C:\Users\drorl\DUN_Android\wallet.html"
    if os.path.exists(ruta_w):
        with open(ruta_w, "r", encoding="utf-8") as fw:
            return fw.read()
    return "wallet.html no encontrado", 404

@app.route("/portal")
def portal():
    q = request.args.get("q", "").strip().lower()
    res_busqueda = ""
    if q:
        conn_b = conectar_db()
        try:
            dir_b = q if not q.startswith("@") else ""
            al_b = q if q.startswith("@") else "Sin alias"
            if q.startswith("@"):
                r = conn_b.execute("SELECT direccion FROM alias_directorio WHERE alias = ?", (q,)).fetchone()
                dir_b = r["direccion"] if r else ""
            else:
                dir_b = request.args.get("q", "").strip()
                r = conn_b.execute("SELECT alias FROM alias_directorio WHERE direccion = ? AND alias NOT LIKE '@s_%'", (dir_b,)).fetchone()
                if r:
                    al_b = r["alias"]
            if es_direccion_valida(dir_b):
                s_b = fmt_dun(obtener_saldo_dec(conn_b, dir_b))
                stk_r = conn_b.execute("SELECT monto_bloqueado FROM staking_usuarios WHERE direccion = ?", (dir_b,)).fetchone()
                stk_b = fmt_dun(stk_r["monto_bloqueado"]) if stk_r else "0"
                res_busqueda = f"<div style='background:#0b0e14;padding:12px;border-radius:12px;margin-bottom:14px;border:1px solid #38bdf8;'><b>{html.escape(al_b)}</b><br><span style='font-size:11px;color:#94a3b8;'>{html.escape(dir_b)}</span><br><b style='color:#10b981;'>Disponible: {s_b} DUN</b> • <b style='color:#a78bfa;'>Staking: {stk_b} DUN</b></div>"
            else:
                res_busqueda = "<div style='color:#ef4444;font-size:12px;margin-bottom:12px;'>Cuenta no encontrada.</div>"
        finally:
            conn_b.close()
    conn = conectar_db()
    try:
        altura = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
        circ = fmt_dun(suministro_total_dec(conn))
        g_stk = conn.execute("SELECT total_staked FROM estado_staking_global WHERE id = 1").fetchone()
        total_stk = fmt_dun(g_stk["total_staked"]) if g_stk else "0"
        ultimos = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 8").fetchall()
    finally:
        conn.close()
    filas = "".join([f"<div class='fila'><span><b>#{b['indice']}</b> ({html.escape(str(b['carril']))})</span><span style='color:#10b981;'>+{fmt_dun(b['recompensa'])} DUN</span></div>" for b in ultimos])
    cuerpo = f"<div class='app'><div class='top-bar'><div class='marca'><span class='punto'></span> Portal DUN</div><a href='/' class='pill'>← Wallet</a></div><div class='card'><h2 style='margin-top:0;'>Dinero Universal (DUN)</h2><p style='font-size:13px;color:#94a3b8;'>21,000,000 DUN maximos • Poscuantico ML-DSA-65 • Red P2P Autonoma.</p><a href='/descargar'><button class='btn'>⬇ DESCARGAR NODO OFICIAL (.ZIP)</button></a></div><div class='card'><div class='titulo'>Buscador (@Alias o Direccion)</div><form method='get' action='/portal' style='display:flex;gap:6px;margin-bottom:14px;'><input name='q' placeholder='Buscar @usuario o DUN1_...' style='margin:0;'><button type='submit' class='btn' style='width:auto;padding:0 16px;'>Buscar</button></form>{res_busqueda}<div class='titulo'>Red en Vivo ({altura} Bloques | {circ} DUN | {total_stk} DUN Staking)</div>{filas}</div></div>"
    return HTML_BASE.replace("__CONTENIDO__", cuerpo)

@app.route("/qr")
def generar_qr():
    texto = request.args.get("texto", "").strip()[:256]
    if not texto or not TIENE_QR:
        return "", 404
    img = qrcode.make(texto)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png")

@app.route("/descargar")
def descargar():
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as zf:
        with open(__file__, "r", encoding="utf-8") as f:
            zf.writestr("DUN_Final.py", f.read())
        zf.writestr("iniciar_dun.bat", "@echo off\npip install flask mnemonic pqcrypto cryptography waitress requests qrcode pillow\npython DUN_Final.py\npause\n")
    mem.seek(0)
    return send_file(mem, mimetype="application/zip", as_attachment=True, download_name="DUN_Node_Official.zip")

@app.route("/crear_boveda", methods=["POST"])
def crear_boveda():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    pwd = request.form.get("password", "")
    try:
        derivar_clave_pbkdf2(pwd, b"test_len")
    except ValueError:
        return "Contraseña invalida", 400
    sem = Mnemonic("english").generate(strength=256)
    salt = os.urandom(16)
    pub, priv = keygen()
    dir_pub = "DUN1_" + hashlib.sha256(bytes(pub)).hexdigest()[:32]
    sec = json.dumps({"semilla": sem, "pub": bytes(pub).hex(), "priv": bytes(priv).hex()}).encode()
    cif = Fernet(derivar_clave_pbkdf2(pwd, salt)).encrypt(sec).decode()
    with open(ARCHIVO_BOVEDA, "w") as f:
        json.dump({"direccion_publica": dir_pub, "salt_hex": salt.hex(), "datos_cifrados": cif}, f, indent=4)
    return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h2>Wallet Creada</h2><a href='/'><button class='btn'>ENTRAR</button></a></div></div>")

@app.route("/alias", methods=["POST"])
def reg_alias():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    if boveda_bloqueada():
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Boveda bloqueada 15 min</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 429
    al = request.form.get("alias", "").strip().lower()
    pwd = request.form.get("password", "")
    if not al.startswith("@"):
        al = "@" + al
    nombre_limpio = al[1:]
    if len(nombre_limpio) < 3 or len(nombre_limpio) > 20 or not nombre_limpio.replace("_", "").isalnum():
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Alias invalido (3-20 letras o numeros)</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
    with open(ARCHIVO_BOVEDA, "r") as f:
        meta = json.load(f)
    mi_dir = meta["direccion_publica"]
    try:
        datos = descifrar_boveda_compat(pwd, meta)
        fallos_boveda["intentos"] = 0
    except Exception:
        registrar_fallo_boveda()
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Contrasena Incorrecta</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 403
    priv_h = datos.get("priv") or datos.get("priv_hex") or datos.get("llave_priv_hex")
    pub_h = datos.get("pub") or datos.get("llave_pub_hex") or ""
    bov_str = json.dumps(meta)
    bov_h = hashlib.sha256(bov_str.encode()).hexdigest()
    mensaje_alias = f"ALIAS:{al}:{mi_dir}:{bov_h}".encode()
    firma = sign(bytes.fromhex(priv_h), mensaje_alias)
    firma_y_pub = f"{pub_h}:{bytes(firma).hex()}"

    with cerrojo_red:
        conn = conectar_db()
        try:
            if conn.execute("SELECT 1 FROM alias_directorio WHERE alias = ?", (al,)).fetchone():
                return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h3 style='color:#ef4444;'>El usuario {html.escape(al)} ya existe</h3><a href='/'><button class='btn'>ELEGIR OTRO</button></a></div></div>"), 400
            if conn.execute("SELECT 1 FROM alias_directorio WHERE direccion = ?", (mi_dir,)).fetchone():
                return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Tu wallet ya tiene un @alias asignado</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
            conn.execute("INSERT INTO alias_directorio (alias, direccion, boveda_cifrada) VALUES (?, ?, ?)", (al, mi_dir, bov_str))
            conn.commit()
            difundir_alias_a_pares({"alias": al, "direccion": mi_dir, "boveda_cifrada": bov_str, "firma_pq": firma_y_pub})
        finally:
            conn.close()
    return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h2 style='color:#38bdf8;'>Usuario {html.escape(al)} Firmado y Registrado!</h2><a href='/'><button class='btn'>VOLVER</button></a></div></div>")

@app.route("/semilla", methods=["POST"])
def ver_sem():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    if boveda_bloqueada():
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Boveda bloqueada 15 min</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 429
    pwd = request.form.get("password", "")
    with open(ARCHIVO_BOVEDA, "r") as f:
        meta = json.load(f)
    try:
        datos = descifrar_boveda_compat(pwd, meta)
        fallos_boveda["intentos"] = 0
        palabras = datos.get("semilla") or datos.get("semilla_24")
        return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h3 style='color:#fbbf24;'>Tus 24 Palabras:</h3><div class='dir-box' style='color:#fde68a;font-size:13px;'>{html.escape(str(palabras))}</div><a href='/'><button class='btn'>OCULTAR</button></a></div></div>")
    except Exception:
        registrar_fallo_boveda()
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Contraseña Incorrecta</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 403

@app.route("/enviar", methods=["POST"])
def enviar():
    if not es_localhost() or not validar_csrf():
        return "Denegado", 403
    if boveda_bloqueada():
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Boveda bloqueada 15 min</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 429
    dest_raw = request.form.get("destino", "").strip().lower()
    monto = validar_decimal_seguro(request.form.get("monto", ""))
    pin = request.form.get("pin", "").strip()
    pwd = request.form.get("password", "")
    if not monto:
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Monto invalido</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
    if pin and (len(pin) != 4 or not pin.isdigit()):
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>PIN debe ser 4 digitos</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 400
    with open(ARCHIVO_BOVEDA, "r") as f:
        meta = json.load(f)
    mi_dir = meta["direccion_publica"]
    try:
        datos = descifrar_boveda_compat(pwd, meta)
        fallos_boveda["intentos"] = 0
    except Exception:
        registrar_fallo_boveda()
        return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Contraseña Incorrecta</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 403
    comision = calcular_comision_ultra_baja(monto)
    with cerrojo_red:
        conn = conectar_db()
        try:
            if dest_raw.startswith("dun1_"): dest_raw = "DUN1_" + dest_raw[5:]
            if dest_raw and not dest_raw.startswith("DUN1_") and not dest_raw.startswith("@"): dest_raw = "@" + dest_raw
            if dest_raw.startswith("@"):
                r = conn.execute("SELECT direccion FROM alias_directorio WHERE alias = ?", (dest_raw,)).fetchone()
                dest = r["direccion"] if r else ""
            else:
                dest = dest_raw
            if not es_direccion_valida(dest) or dest == mi_dir or (monto + comision) > obtener_saldo_dec(conn, mi_dir):
                return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Destino invalido o saldo insuficiente</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>")
            if conn.execute("SELECT COUNT(*) FROM transacciones WHERE de = ? AND bloque_indice = -1", (mi_dir,)).fetchone()[0] >= 10:
                return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Maximo 10 envios pendientes</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 429
            tx_nonce = secrets.token_hex(16)
            mensaje_canonico = f"{HASH_GENESIS_OFICIAL}:{tx_nonce}:{mi_dir}->{dest}:{str(monto)}:{str(comision)}"
            tx_hash = hashlib.sha256(mensaje_canonico.encode()).hexdigest()
            priv_h = datos.get("priv") or datos.get("priv_hex") or datos.get("llave_priv_hex")
            try:
                firma = sign(bytes.fromhex(priv_h), tx_hash.encode())
                firma_hex = bytes(firma).hex()
            except Exception:
                return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h3>Error firmando con ML-DSA-65</h3><a href='/'><button class='btn'>VOLVER</button></a></div></div>"), 500
            firma_y_pub = f"{(datos.get('pub') or datos.get('pub_hex') or datos.get('llave_pub_hex') or '')}:{firma_hex}"
            if pin:
                conn.execute("INSERT INTO pagos_protegidos VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'RETENIDO')",
                             (secrets.token_hex(6), mi_dir, dest, str(monto), str(comision), hashlib.sha256(pin.encode()).hexdigest(), time.time()))
            else:
                conn.execute("INSERT INTO transacciones (bloque_indice, de, para, dun, comision_dun, firma_pq, tx_hash) VALUES (-1, ?, ?, ?, ?, ?, ?)",
                             (mi_dir, dest, str(monto), str(comision), firma_y_pub, tx_hash))
                difundir_tx_a_pares({"de": mi_dir, "para": dest, "dun": str(monto), "comision_dun": str(comision), "firma_pq": firma_y_pub, "tx_hash": tx_hash, "tx_nonce": tx_nonce})
            conn.commit()
        finally:
            conn.close()
    return HTML_BASE.replace("__CONTENIDO__", f"<div class='app'><div class='card'><h2 style='color:#10b981;'>Pago de {fmt_dun(monto)} DUN Enviado!</h2><p style='font-size:12px;color:#94a3b8;'>Comision ({fmt_dun(comision)} DUN) destinada al Pool de Staking.</p><a href='/'><button class='btn'>LISTO</button></a></div></div>")

print("=== DUN FINAL MAESTRO LIMPIO EN PUERTO 5000 ===")


@app.route("/api/reemplazar_cadena_larga", methods=["POST"])
def api_reemplazar_cadena_larga():
    if not permitir_peticion_api(request.remote_addr, limite_por_min=30): return {"error":"Rate limit"}, 429
    data = request.get_json(silent=True) or {}
    blks = data.get("bloques", [])
    txs_rem = data.get("transacciones", [])
    if not isinstance(blks, list) or len(blks) == 0 or not isinstance(txs_rem, list): return {"error":"Vacio"}, 400
    if blks[0].get("hash") != HASH_GENESIS_OFICIAL or (len(blks) > 1 and blks[1].get("minero") != CEDULA_FUNDADOR_GENESIS): return {"error":"Linaje Genesis Fundador invalido"}, 400
    if not verificar_lista_bloques(blks): return {"error":"Cadena rechazada por reglas de consenso"}, 400
    if txs_rem and not validar_contabilidad_completa(blks, txs_rem): return {"error":"Contabilidad o firmas invalidas"}, 400
    with cerrojo_red:
        conn = conectar_db()
        try:
            alt_act = conn.execute("SELECT COUNT(*) FROM bloques").fetchone()[0]
            txs_rem = data.get("transacciones", [])
            als_rem = data.get("alias", [])
            stk_rem = data.get("staking", [])
            stkg_rem = data.get("staking_global", {})
            tx_act = conn.execute("SELECT COUNT(*) FROM transacciones").fetchone()[0]
            stk_act = conn.execute("SELECT COUNT(*) FROM staking_usuarios").fetchone()[0]
            mismo_estado = (len(blks) == alt_act and alt_act > 0 and blks[-1]["hash"] == conn.execute("SELECT hash FROM bloques ORDER BY indice DESC LIMIT 1").fetchone()[0] and (len(txs_rem) > tx_act or len(stk_rem) > stk_act))
            h_act_p = (conn.execute("SELECT hash FROM bloques ORDER BY indice DESC LIMIT 1").fetchone() or [""])[0]
            if not (gana_cadena_matematica(blks, alt_act, h_act_p) or mismo_estado): return {"error":"Cadena rechazada: no supera altura ni menor hash PoW"}, 409
            if alt_act > BLOQUES_FINALIDAD_INMUTABLE:
                idx_fin = alt_act - BLOQUES_FINALIDAD_INMUTABLE
                h_fin = conn.execute("SELECT hash FROM bloques WHERE indice=?", (idx_fin,)).fetchone()[0]
                if blks[idx_fin]["hash"] != h_fin: return {"error":"Finalidad inmutable (12 bloques) violada"}, 403
            conn.execute("DELETE FROM bloques")
            for b in blks:
                conn.execute("INSERT INTO bloques (indice,timestamp,minero,carril,recompensa,comisiones_dun,dificultad,hash_anterior,nonce,hash) VALUES (?,?,?,?,?,?,?,?,?,?)", (int(b["indice"]),float(b["timestamp"]),str(b["minero"]),str(b["carril"]),str(b["recompensa"]),str(b.get("comisiones_dun","0")),int(b["dificultad"]),str(b["hash_anterior"]),str(b["nonce"]),str(b["hash"])))
            if txs_rem:
                conn.execute("DELETE FROM transacciones")
                for t in txs_rem:
                    conn.execute("INSERT OR REPLACE INTO transacciones (id,bloque_indice,de,para,dun,comision_dun,firma_pq,tx_hash) VALUES (?,?,?,?,?,?,?,?)", (t.get("id"),int(t.get("bloque_indice",-1)),str(t.get("de","")),str(t.get("para","")),str(t.get("dun",t.get("monto","0"))),str(t.get("comision_dun","0")),str(t.get("firma_pq","")),str(t.get("tx_hash",""))))
            for a in als_rem:
                conn.execute("INSERT OR IGNORE INTO alias_directorio (alias,direccion,boveda_cifrada) VALUES (?,?,?)", (a.get("alias"),a.get("direccion"),a.get("boveda_cifrada","")))
                if a.get("boveda_cifrada"):
                    conn.execute("UPDATE alias_directorio SET boveda_cifrada = ? WHERE alias = ? AND direccion = ? AND (boveda_cifrada IS NULL OR boveda_cifrada = '')", (a.get("boveda_cifrada"),a.get("alias"),a.get("direccion")))
            if stk_rem:
                sal_c = {}
                for b in blks:
                    sal_c[b["minero"]] = sal_c.get(b["minero"], Decimal("0")) + Decimal(str(b["recompensa"]))
                for t in txs_rem:
                    if int(t.get("bloque_indice",-1)) >= 0:
                        sal_c[t["para"]] = sal_c.get(t["para"], Decimal("0")) + Decimal(str(t["dun"]))
                    if t["de"] not in ("CAJA_COMISIONES_RED","STAKING_POOL"):
                        sal_c[t["de"]] = sal_c.get(t["de"], Decimal("0")) - (Decimal(str(t["dun"])) + Decimal(str(t["comision_dun"])))
                tot_chk = Decimal("0")
                for su in stk_rem:
                    d_su = str(su.get("direccion",""))
                    mb_v = validar_decimal_seguro(su.get("monto_bloqueado","0"))
                    max_stk_dir = sal_c.get(d_su, Decimal("0"))
                    if mb_v is None or mb_v < 0 or not es_direccion_valida(d_su) or mb_v > max_stk_dir: return {"error": "Staking supera saldo real en cadena"}, 400
                    tot_chk += mb_v
                if stkg_rem and validar_decimal_seguro(stkg_rem.get("total_staked","0")) != tot_chk:
                    return {"error": "Total staked no cuadra con suma individual"}, 400
                conn.execute("DELETE FROM staking_usuarios")
                for su in stk_rem:
                    conn.execute("INSERT OR REPLACE INTO staking_usuarios (direccion,monto_bloqueado,indice_entrada,recompensas_pendientes) VALUES (?,?,?,?)", (su.get("direccion"),str(su.get("monto_bloqueado","0")),str(su.get("indice_entrada","0")),str(su.get("recompensas_pendientes","0"))))
            if stkg_rem:
                conn.execute("INSERT OR REPLACE INTO estado_staking_global (id,total_staked,indice_recompensa_acumulada,fondo_pendiente_reparto) VALUES (1,?,?,?)", (str(stkg_rem.get("total_staked","0")),str(stkg_rem.get("indice_recompensa_acumulada","0")),str(stkg_rem.get("fondo_pendiente_reparto","0"))))
            conn.commit()
        finally: conn.close()
    return {"ok":True, "nueva_altura":len(blks)}

@app.route("/apagar_nodo", methods=["POST"])
def apagar_nodo():
    if not es_localhost() or not validar_csrf(): return "Denegado", 403
    threading.Timer(0.4, lambda: os._exit(0)).start()
    return HTML_BASE.replace("__CONTENIDO__", "<div class='app'><div class='card'><h2>Nodo DUN Apagado Correctamente</h2><p style='color:#94a3b8;'>Ya puedes cerrar esta pestana con seguridad.</p></div></div>")

_ULTIMO_LATIDO_UI = time.time()
_CERRANDO_TS = 0.0
@app.route("/api/latido_ui", methods=["POST"])
def api_latido_ui():
    global _ULTIMO_LATIDO_UI, _CERRANDO_TS
    if es_localhost():
        _ULTIMO_LATIDO_UI = time.time()
        _CERRANDO_TS = 0.0
    return {"ok": True}

@app.route("/api/cerrar_al_salir", methods=["POST"])
def api_cerrar_al_salir():
    global _CERRANDO_TS
    if es_localhost(): _CERRANDO_TS = time.time()
    return {"ok": True}

def _vigilar_cierre_ui():
    time.sleep(15)
    while True:
        time.sleep(2)
        if not os.environ.get("PORT") and not os.environ.get("URL_NODO_PUBLICO"):
            if _CERRANDO_TS > 0 and (time.time() - _CERRANDO_TS) > 4:
                os._exit(0)

if not os.environ.get("PORT") and not os.environ.get("URL_NODO_PUBLICO"):
    threading.Thread(target=_vigilar_cierre_ui, daemon=True).start()

if __name__ == "__main__":
    import webbrowser
    serve(app, host=os.environ.get("HOST_DUN", "0.0.0.0"), port=int(os.environ.get("PUERTO_DUN", 5000)), threads=16)  # nosec B104


