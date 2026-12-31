import sqlite3, urllib.request, json
d = chr(46)
u = 'https://dun-protocol' + d + 'onrender' + d + 'com/api/cadena_completa'
h = {'User-Agent': 'Mozilla/5.0', 'Origin': 'https://dinerouniversal' + d + 'org'}
blks = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=15).read().decode()).get('bloques', [])
assert len(blks) >= 1, 'Cadena insuficiente'
c = sqlite3.connect('cadena_semilla.db')
cols = 'indice,hash_anterior,hash,timestamp,carril,dificultad,nonce,recompensa,comisiones_dun,minero'
c.execute('DELETE FROM bloques')
for b in blks:
    c.execute(f'INSERT OR REPLACE INTO bloques ({cols}) VALUES (?,?,?,?,?,?,?,?,?,?)', (b['indice'], b['hash_anterior'], b['hash'], b['timestamp'], b['carril'], b['dificultad'], b['nonce'], b['recompensa'], b['comisiones_dun'], b['minero']))
for st in d.get("staking",[]): c.execute("INSERT OR REPLACE INTO staking_usuarios (direccion,monto_bloqueado,indice_entrada,recompensas_pendientes) VALUES (?,?,?,?)", (st.get("direccion"),st.get("monto_bloqueado","0"),st.get("indice_entrada","0"),st.get("recompensas_pendientes","0")))
c.commit()
print('SEUILLA_ACTUALIZADA_OK:', len(blks), 'bloques')
c.close()
