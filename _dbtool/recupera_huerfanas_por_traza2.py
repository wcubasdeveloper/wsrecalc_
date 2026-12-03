"""
SOLO LECTURA. Version eficiente: un solo JOIN en SQL (no un loop de queries).
Primero descubre el rango de fechas de las trazas corregidas de las 88 observaciones
huerfanas, para poder acotar el JOIN contra SICM_KM_TRAZA_RECALC por FECHA_HORA y
que el motor no tenga que escanear toda la tabla completa.
"""
import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

cur.execute('''
    SELECT o.ID_OBSERVACION FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
''')
id_obs_list = [str(r[0]) for r in cur.fetchall()]
print(f"Observaciones huerfanas: {len(id_obs_list)}")
ids_sql = ",".join(id_obs_list)

cur.execute(f'''
    SELECT MIN(TIMESTAMP), MAX(TIMESTAMP), COUNT(*)
    FROM SICM_KM_TRAZA_CORREGIDA
    WHERE ID_OBSERVACION IN ({ids_sql})
''')
tmin, tmax, n = cur.fetchone()
print(f"Trazas corregidas de esas 88: {n} filas, rango {tmin} - {tmax}")

if n == 0:
    print("No hay trazas corregidas para ninguna de las 88. Nada que hacer.")
    cur.close(); con.close()
    raise SystemExit(0)

# JOIN acotado por fecha (con margen de 1 dia a cada lado) para que use el rango de particion/indice de fecha
print("\nEjecutando JOIN acotado por fecha...")
cur.execute(f'''
    SELECT tc.ID_OBSERVACION, COUNT(*) TOTAL_PUNTOS_CORREGIDOS,
           COUNT(DISTINCT tr.ID_SERVICIO) IDS_DISTINTOS,
           MIN(tr.ID_SERVICIO) MIN_ID, MAX(tr.ID_SERVICIO) MAX_ID
    FROM SICM_KM_TRAZA_CORREGIDA tc
    LEFT JOIN SICM_KM_TRAZA_RECALC tr
      ON tr.FECHA_HORA = tc.TIMESTAMP
     AND tr.LATITUD = tc.LATITUD
     AND tr.LONGITUD = tc.LONGITUD
     AND tr.FECHA_HORA BETWEEN :tmin - 1 AND :tmax + 1
    WHERE tc.ID_OBSERVACION IN ({ids_sql})
    GROUP BY tc.ID_OBSERVACION
    ORDER BY tc.ID_OBSERVACION
''', tmin=tmin, tmax=tmax)
rows = cur.fetchall()
print(f"\n{'ID_OBS':10s} {'PtosCorreg':10s} {'IDsDistintos':13s} {'MinID':12s} {'MaxID':12s}")
resumen = {'match_unico': 0, 'ambiguo': 0, 'sin_match': 0}
for id_obs, n_ptos, n_ids, minid, maxid in rows:
    if n_ids == 0:
        cat = 'sin_match'
    elif n_ids == 1:
        cat = 'match_unico'
    else:
        cat = 'ambiguo'
    resumen[cat] += 1
    print(f"{id_obs:<10d} {n_ptos:<10d} {n_ids:<13d} {str(minid):<12s} {str(maxid):<12s} [{cat}]")

print(f"\nResumen: {resumen}")

cur.close(); con.close()
