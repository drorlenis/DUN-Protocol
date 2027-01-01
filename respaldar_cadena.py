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
c.commit()
print('SEMILLA_ACTUALIZADA_OK:', len(blks), 'bloques')
c.close()
