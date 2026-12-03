"""
SOLO LECTURA. Intenta encontrar el ID_SERVICIO actual (post-recarga) de las 88
observaciones huerfanas, usando SICM_KM_TRAZA_CORREGIDA (que guarda TIMESTAMP+LAT+LON
por ID_OBSERVACION) matcheado contra SICM_KM_TRAZA_RECALC (que tiene esos mismos
campos + ID_SERVICIO actual). No hace ningun UPDATE.
"""
import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# 1) Las 88 observaciones huerfanas, con su ID_OBSERVACION
cur.execute('''
    SELECT o.ID_OBSERVACION, o.ID_SERVICIO, o.FECHA_OBSERVACION, o.USUARIO_CREACION_OBS
    FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
''')
huerfanas = cur.fetchall()
print(f"Observaciones huerfanas: {len(huerfanas)}")

resultados = []
for id_obs, id_serv_viejo, fecha_obs, empresa in huerfanas:
    # 2) Trazas corregidas asociadas a esta observacion
    cur.execute('''
        SELECT TIMESTAMP, LATITUD, LONGITUD, VELOCIDAD, SENTIDO
        FROM SICM_KM_TRAZA_CORREGIDA
        WHERE ID_OBSERVACION = :ido
        ORDER BY TIMESTAMP
    ''', ido=id_obs)
    trazas_corr = cur.fetchall()
    if not trazas_corr:
        resultados.append((id_obs, id_serv_viejo, empresa, 0, None, "SIN_TRAZA_CORREGIDA"))
        continue

    # 3) Matchear cada punto contra SICM_KM_TRAZA_RECALC por TIMESTAMP+LAT+LON exactos
    ids_encontrados = set()
    matches = 0
    for ts, lat, lon, vel, sent in trazas_corr:
        cur.execute('''
            SELECT DISTINCT ID_SERVICIO FROM SICM_KM_TRAZA_RECALC
            WHERE FECHA_HORA = :ts AND LATITUD = :lat AND LONGITUD = :lon
        ''', ts=ts, lat=lat, lon=lon)
        for (idserv,) in cur.fetchall():
            ids_encontrados.add(idserv)
            matches += 1

    if len(ids_encontrados) == 1:
        motivo = "MATCH_UNICO"
    elif len(ids_encontrados) > 1:
        motivo = "MATCH_AMBIGUO"
    else:
        motivo = "SIN_MATCH"
    resultados.append((id_obs, id_serv_viejo, empresa, len(trazas_corr), ids_encontrados, motivo))

print(f"\n{'ID_OBS':10s} {'ID_SERV_viejo':14s} {'Empresa':40s} {'#TrazaCorr':10s} {'IDs nuevos encontrados':30s} {'Resultado'}")
resumen = {}
for id_obs, id_serv_viejo, empresa, n_trz, ids_enc, motivo in resultados:
    resumen[motivo] = resumen.get(motivo, 0) + 1
    ids_str = str(sorted(ids_enc)) if ids_enc else '-'
    print(f"{id_obs:<10d} {id_serv_viejo:<14d} {(empresa or '')[:40]:40s} {n_trz:<10d} {ids_str[:30]:30s} {motivo}")

print(f"\nResumen: {resumen}")

cur.close(); con.close()
