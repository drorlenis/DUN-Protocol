import html
import json
import os
import sqlite3
import time
from decimal import Decimal
from flask import Flask, request
from waitress import serve

app = Flask(__name__)
DB_PATH = "cadena_dun.db"

_CACHE={"t":0,"d":None}
def consultar_db():
    if _CACHE["d"] and time.time()-_CACHE["t"]<5: return _CACHE["d"]
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute("PRAGMA query_only=ON;")
    try:
        bloques = conn.execute("SELECT * FROM bloques ORDER BY indice DESC LIMIT 10").fetchall()
        pendientes = conn.execute("SELECT * FROM transacciones WHERE bloque_indice = -1 ORDER BY id ASC").fetchall()
        confirmadas = conn.execute("SELECT * FROM transacciones WHERE bloque_indice >= 0 ORDER BY id DESC LIMIT 15").fetchall()
        tot_circ = sum((Decimal(str(r[0])) for r in conn.execute("SELECT recompensa FROM bloques").fetchall()), Decimal("0"))
        tot_fees_hist = sum((Decimal(str(r[0])) for r in conn.execute("SELECT comision_dun FROM transacciones").fetchall()), Decimal("0"))
        grupos = {}
        for r in conn.execute("SELECT carril, recompensa FROM bloques").fetchall():
            c = str(r["carril"])
            if c not in grupos:
                grupos[c] = {"carril": c, "cnt": 0, "total": Decimal("0")}
            grupos[c]["cnt"] += 1
            grupos[c]["total"] += Decimal(str(r["recompensa"]))
        carriles = list(grupos.values())
        try:
            stakers_raw = [
                {"direccion": r["direccion"], "stk": Decimal(str(r["monto_bloqueado"]))}
                for r in conn.execute("SELECT direccion, monto_bloqueado FROM staking_usuarios").fetchall()
                if Decimal(str(r["monto_bloqueado"])) > 0
            ]
            stakers = sorted(stakers_raw, key=lambda x: x["stk"], reverse=True)[:10]
            tot_staking = sum((x["stk"] for x in stakers_raw), Decimal("0"))
        except Exception:
            stakers, tot_staking = [], Decimal("0")
        try:
            aliases = dict(conn.execute("SELECT direccion, alias FROM alias_directorio").fetchall())
        except Exception:
            aliases = {}
    finally:
        conn.close()
    pares = []
    if os.path.exists("pares_dun.json"):
        try:
            with open("pares_dun.json", "r", encoding="utf-8") as f:
                pares = json.load(f)
        except Exception:
            pares = []
    res=(bloques, pendientes, confirmadas, tot_circ, tot_fees_hist, carriles, stakers, tot_staking, aliases, pares)
    _CACHE["t"]=time.time(); _CACHE["d"]=res
    return res

@app.route("/")
def explorer_completo():
    tab = request.args.get("tab", "explorador")
    q = request.args.get("q", "").strip()
    bloques, pendientes, confirmadas, tot_circ, tot_fees_hist, carriles, stakers, tot_staking, aliases, pares = consultar_db()

    altura = bloques[0]["indice"] if bloques else 0
    dif = bloques[0]["dificultad"] if bloques else 3
    halving_cada = 210000
    bloques_faltan = halving_cada - (altura % halving_cada)
    pct_halving = round(((altura % halving_cada) / halving_cada) * 100, 2)

    # Cubos superiores (siempre visibles como en mempool.space)
    tot_pend_dun = sum((Decimal(str(t["dun"])) for t in pendientes), Decimal("0"))
    tot_fees_pend = sum((Decimal(str(t["comision_dun"])) for t in pendientes), Decimal("0"))
    cubo_pend = f"""
    <div class="cubo cubo-pend">
        <div class="c-head"><span>Próximo #{altura + 1}</span><span>MEMPOOL</span></div>
        <div class="c-big">{len(pendientes)} TXs</div>
        <div class="c-mid">{tot_pend_dun:.4f} DUN</div>
        <div class="c-foot">Fees: {tot_fees_pend:.5f} DUN</div>
    </div>"""

    cubos_conf = ""
    for b in bloques:
        c_tag = str(b["carril"])
        grad = "linear-gradient(145deg,#2563eb,#1e1b4b)" if c_tag == "PC" else (
               "linear-gradient(145deg,#7c3aed,#2e1065)" if c_tag == "MOVIL" else
               "linear-gradient(145deg,#059669,#064e3b)")
        hace = max(1, int(time.time() - float(b["timestamp"])))
        t_txt = f"hace {hace}s" if hace < 60 else (f"hace {hace//60}m" if hace < 3600 else f"hace {hace//3600}h")
        cubos_conf += f"""
        <div class="cubo" style="background:{grad};">
            <div class="c-head"><span>#{b['indice']}</span><span>{html.escape(c_tag)}</span></div>
            <div class="c-big">+{html.escape(str(b['recompensa']))} DUN</div>
            <div class="c-mid">Dif {int(b['dificultad'])}</div>
            <div class="c-foot">{t_txt} • {html.escape(str(b['hash'])[:8])}</div>
        </div>"""

    # Buscador universal
    res_busqueda = ""
    if q:
        q=q[:64]
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
        if q.isdigit():
            b_enc = conn.execute("SELECT * FROM bloques WHERE indice = ?", (int(q),)).fetchone()
            if b_enc:
                res_busqueda = f"<div class='search-res'><b>Bloque #{b_enc['indice']}</b> ({html.escape(str(b_enc['carril']))}) • Recompensa: <b>{html.escape(str(b_enc['recompensa']))} DUN</b> • Minero: <code>{html.escape(str(b_enc['minero']))}</code> • Hash: <code>{html.escape(str(b_enc['hash']))}</code></div>"
        else:
            tx_enc = conn.execute("SELECT * FROM transacciones WHERE tx_hash LIKE ? OR de LIKE ? OR para LIKE ? LIMIT 1", (f"{q}%", f"{q}%", f"{q}%")).fetchone()
            if tx_enc:
                res_busqueda = f"<div class='search-res'><b>TX {html.escape(str(tx_enc['tx_hash']))}</b> • De: <code>{html.escape(str(tx_enc['de']))}</code> → Para: <code>{html.escape(str(tx_enc['para']))}</code> • Monto: <b>{html.escape(str(tx_enc['dun']))} DUN</b> • Bloque: <b>{tx_enc['bloque_indice']}</b></div>"
        conn.close()
        if not res_busqueda:
            res_busqueda = "<div class='search-res' style='border-color:#ef4444;color:#fca5a5;'>Sin resultados para esa búsqueda.</div>"

    # Contenido según pestaña activa
    if tab == "minado":
        total_b = sum(r["cnt"] for r in carriles) or 1
        colores = {"MOVIL": "#8b5cf6", "PC": "#3b82f6", "ASIC": "#10b981", "GENESIS": "#f59e0b"}
        barras = ""
        for r in carriles:
            nom = str(r["carril"])
            pct = round((r["cnt"] / total_b) * 100, 1)
            barras += f"""
            <div style="margin-bottom:14px;">
                <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:5px;">
                    <b>Carril {html.escape(nom)}</b>
                    <span>{r['cnt']} bloques ({pct}%) • <b>{r['total']:.2f} DUN</b></span>
                </div>
                <div style="background:#1e293b;height:12px;border-radius:6px;overflow:hidden;">
                    <div style="background:{colores.get(nom, '#64748b')};width:{pct}%;height:100%;"></div>
                </div>
            </div>"""
        contenido_tab = f"""
        <div class="grid-2">
            <div class="card"><h3>Distribución de Minería por Carril</h3>{barras}</div>
            <div class="card">
                <h3>Reloj hacia el Próximo Halving (Cada 4 Años)</h3>
                <div class="kpi-grid">
                    <div class="kpi"><div class="kpi-lbl">Bloques Restantes</div><div class="kpi-val" style="color:#fbbf24;">{bloques_faltan:,}</div></div>
                    <div class="kpi"><div class="kpi-lbl">Dificultad Actual</div><div class="kpi-val">{dif}</div></div>
                    <div class="kpi"><div class="kpi-lbl">Recompensa Ciclo</div><div class="kpi-val" style="color:#10b981;">50 DUN</div></div>
                    <div class="kpi"><div class="kpi-lbl">Progreso Ciclo</div><div class="kpi-val">{pct_halving}%</div></div>
                </div>
                <div style="background:#1e293b;height:12px;border-radius:6px;overflow:hidden;margin-top:16px;">
                    <div style="background:#f59e0b;width:{max(2, pct_halving)}%;height:100%;"></div>
                </div>
            </div>
        </div>"""
    elif tab == "staking":
        filas_stk = ""
        for idx, s in enumerate(stakers, 1):
            dir_s = s["direccion"]
            etiqueta = f"<b>{html.escape(aliases[dir_s])}</b> ({html.escape(dir_s[:10])}...)" if dir_s in aliases else f"<code>{html.escape(dir_s[:18])}...</code>"
            pct_s = round((s["stk"] / tot_staking) * 100, 2) if tot_staking > 0 else 0
            filas_stk += f"<tr><td>#{idx}</td><td>{etiqueta}</td><td><b>{s['stk']:.4f} DUN</b></td><td style='color:#10b981;'>{pct_s}% del Pool</td></tr>"
        if not filas_stk:
            filas_stk = "<tr><td colspan='4' style='text-align:center;color:#64748b;padding:20px;'>Aún no hay fondos en Staking.</td></tr>"
        contenido_tab = f"""
        <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(220px,1fr));margin-bottom:20px;">
            <div class="kpi"><div class="kpi-lbl">Capacidad Total en Staking</div><div class="kpi-val" style="color:#a78bfa;">{tot_staking:.4f} DUN</div></div>
            <div class="kpi"><div class="kpi-lbl">Comisiones Repartidas (0.01%)</div><div class="kpi-val" style="color:#10b981;">{tot_fees_hist:.5f} DUN</div></div>
            <div class="kpi"><div class="kpi-lbl">Nodos P2P Registrados</div><div class="kpi-val" style="color:#38bdf8;">{len(pares) + 1}</div></div>
        </div>
        <div class="card">
            <h3>Ranking de Liquidez en Staking Cero-Inflación</h3>
            <table><thead><tr><th>Posición</th><th>Validador / @Alias</th><th>Liquidez Bloqueada</th><th>Participación</th></tr></thead><tbody>{filas_stk}</tbody></table>
        </div>"""
    elif tab == "aprende":
        contenido_tab = """
        <div class="grid-2">
            <div class="card">
                <h3>¿Qué es la Mempool de DUN?</h3>
                <p style="color:#94a3b8;font-size:14px;">Es la sala de espera descentralizada donde llegan todas las transacciones firmadas con criptografía poscuántica <b>ML-DSA-65</b> antes de ser selladas dentro de un bloque minado. Cada transacción paga una comisión fija del <b>0.01%</b> que va íntegramente al Pool de Staking.</p>
            </div>
            <div class="card">
                <h3>Consenso de 3 Carriles Independientes</h3>
                <p style="color:#94a3b8;font-size:14px;">Para evitar que las grandes granjas expulsen a los usuarios comunes, cada bloque reparte la emisión en 3 carriles aislados: <b>50% Equipos ASIC/Rig (25 DUN)</b>, <b>35% Computadoras PC (17.5 DUN)</b> y <b>15% Teléfonos Móviles (7.5 DUN)</b>.</p>
            </div>
        </div>"""
    else:
        filas_tx = ""
        for t in list(pendientes) + list(confirmadas):
            est = "<span class='tag-pend'>EN MEMPOOL</span>" if t["bloque_indice"] == -1 else f"<span class='tag-ok'>BLOQUE #{t['bloque_indice']}</span>"
            filas_tx += f"<tr><td style='font-family:monospace;color:#38bdf8;'>{html.escape(str(t['tx_hash'])[:16])}...</td><td>{html.escape(str(t['de'])[:10])}... → {html.escape(str(t['para'])[:10])}...</td><td><b>{html.escape(str(t['dun']))} DUN</b></td><td style='color:#10b981;'>{html.escape(str(t['comision_dun']))}</td><td>{est}</td></tr>"
        if not filas_tx:
            filas_tx = "<tr><td colspan='5' style='text-align:center;color:#64748b;padding:22px;'>Aún no hay transacciones en la red. Envía un pago desde tu Wallet para verlo aparecer en vivo en el cubo naranja.</td></tr>"
        contenido_tab = f"""
        <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr));margin:20px 0;">
            <div class="kpi"><div class="kpi-lbl">Altura de Bloque</div><div class="kpi-val" style="color:#38bdf8;">#{altura}</div></div>
            <div class="kpi"><div class="kpi-lbl">Suministro Circulante</div><div class="kpi-val" style="color:#10b981;">{tot_circ:.2f} / 21M</div></div>
            <div class="kpi"><div class="kpi-lbl">Liquidez Staking</div><div class="kpi-val" style="color:#a78bfa;">{tot_staking:.2f} DUN</div></div>
            <div class="kpi"><div class="kpi-lbl">TXs en Mempool</div><div class="kpi-val" style="color:#fbbf24;">{len(pendientes)}</div></div>
        </div>
        <div class="card">
            <h3>Transacciones en Vivo (Mempool y Confirmadas)</h3>
            <table><thead><tr><th>Hash TX</th><th>De → Para</th><th>Monto</th><th>Comisión (0.01%)</th><th>Estado</th></tr></thead><tbody>{filas_tx}</tbody></table>
        </div>"""

    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="refresh" content="10">
    <title>DUN Explorer — Mempool, Minado y Red</title>
    <style>
        * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
        body {{ margin: 0; background: #0a0d14; color: #f8fafc; }}
        .nav {{ background: #111622; padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #1e293b; flex-wrap: wrap; gap: 12px; }}
        .brand {{ font-weight: 900; font-size: 18px; display: flex; align-items: center; gap: 10px; color: #fff; text-decoration: none; }}
        .dot {{ width: 10px; height: 10px; background: #10b981; border-radius: 50%; box-shadow: 0 0 10px #10b981; }}
        .tabs {{ display: flex; gap: 8px; flex-wrap: wrap; }}
        .tab {{ padding: 8px 14px; border-radius: 10px; text-decoration: none; font-size: 13px; font-weight: 700; color: #94a3b8; background: #0a0d14; border: 1px solid #1e293b; }}
        .tab.act {{ background: #2563eb; color: #fff; border-color: #3b82f6; }}
        .search-form {{ display: flex; gap: 6px; }}
        .search-form input {{ background: #0a0d14; border: 1px solid #334155; color: #fff; padding: 8px 12px; border-radius: 10px; width: 210px; }}
        .search-form button {{ background: #2563eb; color: #fff; border: none; padding: 8px 14px; border-radius: 10px; font-weight: 700; cursor: pointer; }}
        .container {{ max-width: 1200px; margin: 22px auto; padding: 0 16px; }}
        .search-res {{ background: #162033; border: 1px solid #38bdf8; padding: 14px; border-radius: 12px; margin-bottom: 16px; font-size: 13px; word-break: break-all; }}
        .chain-wrap {{ background: #111622; border: 1px solid #1e293b; border-radius: 18px; padding: 16px; }}
        .chain-bar {{ display: flex; align-items: center; gap: 14px; overflow-x: auto; padding: 8px 4px; }}
        .divider {{ width: 3px; height: 135px; background: repeating-linear-gradient(to bottom, #f59e0b 0, #f59e0b 8px, transparent 8px, transparent 16px); flex-shrink: 0; }}
        .cubo {{ min-width: 150px; height: 150px; border-radius: 16px; padding: 14px; display: flex; flex-direction: column; justify-content: space-between; border: 1px solid rgba(255,255,255,0.18); box-shadow: 0 8px 20px rgba(0,0,0,0.4); flex-shrink: 0; }}
        .cubo-pend {{ background: linear-gradient(145deg, #d97706, #78350f); border-color: #fbbf24; }}
        .c-head {{ display: flex; justify-content: space-between; font-size: 11px; font-weight: 800; opacity: 0.9; }}
        .c-big {{ font-size: 18px; font-weight: 900; }}
        .c-mid {{ font-size: 13px; font-weight: 700; color: #a7f3d0; }}
        .c-foot {{ font-size: 11px; opacity: 0.75; font-family: monospace; }}
        .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 18px; margin-top: 20px; }}
        .card {{ background: #111622; border: 1px solid #1e293b; border-radius: 16px; padding: 20px; margin-top: 18px; }}
        .card h3 {{ margin-top: 0; font-size: 16px; color: #38bdf8; }}
        .kpi-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
        .kpi {{ background: #111622; padding: 14px; border-radius: 14px; border: 1px solid #1e293b; }}
        .kpi-lbl {{ font-size: 11px; color: #94a3b8; }}
        .kpi-val {{ font-size: 18px; font-weight: 900; margin-top: 4px; }}
        table {{ width: 100%; border-collapse: collapse; overflow: hidden; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #1e293b; font-size: 13px; }}
        th {{ color: #94a3b8; font-weight: 700; }}
        .tag-pend {{ background: rgba(245,158,11,0.2); color: #fbbf24; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 800; }}
        .tag-ok {{ background: rgba(16,185,129,0.2); color: #10b981; padding: 3px 8px; border-radius: 6px; font-size: 11px; font-weight: 800; }}
        footer {{ text-align: center; padding: 30px 16px; color: #64748b; font-size: 12px; margin-top: 40px; border-top: 1px solid #1e293b; }}
    </style></head><body>
    <div class="nav">
        <a href="/?tab=explorador" class="brand"><span class="dot"></span> DUN EXPLORER</a>
        <div class="tabs">
            <a href="/?tab=explorador" class="tab {'act' if tab=='explorador' else ''}">Explorador</a>
            <a href="/?tab=minado" class="tab {'act' if tab=='minado' else ''}">Panel de Minado</a>
            <a href="/?tab=staking" class="tab {'act' if tab=='staking' else ''}">Staking & Red</a>
            <a href="/?tab=aprende" class="tab {'act' if tab=='aprende' else ''}">Aprende</a>
        </div>
        <form class="search-form" method="get">
            <input type="hidden" name="tab" value="{html.escape(tab)}">
            <input name="q" placeholder="Bloque o hash TX..." value="{html.escape(q)}">
            <button type="submit">Buscar</button>
        </form>
        <a href="https://dinerouniversal.org" style="color:#38bdf8;text-decoration:none;font-size:13px;font-weight:700;">← Wallet</a>
    </div>
    <div class="container">
        {res_busqueda}
        <div class="chain-wrap">
            <div style="display:flex;justify-content:space-between;font-size:11px;color:#94a3b8;margin-bottom:8px;font-weight:700;">
                <span>◀ MEMPOOL (SIN CONFIRMAR)</span>
                <span>BLOQUES CONFIRMADOS ▶</span>
            </div>
            <div class="chain-bar">
                {cubo_pend}
                <div class="divider"></div>
                {cubos_conf}
            </div>
        </div>
        {contenido_tab}
    </div>
    <footer>
        DUN Explorer v1.0 • Criptografía Poscuántica ML-DSA-65 • Suministro Fijo 21,000,000 DUN • <a href="https://dinerouniversal.org" target="_blank" style="color:#38bdf8;text-decoration:none;">Sitio Oficial</a>
    </footer>
    </body></html>"""

if __name__ == "__main__":
    print("=== EXPLORADOR COMPLETO DUN ACTIVO EN http://127.0.0.1:5001 ===")
    serve(app, host=os.environ.get("HOST_MEMPOOL", "0.0.0.0"), port=5001, threads=16)  # nosec B104
