import oracledb, os

AMBIGUOS = [5854, 7441, 10442, 10481, 18525, 20881, 20964, 21041, 21161, 30408, 30629]

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

for id_obs in AMBIGUOS:
    cur.execute('''
        SELECT MIN(TIMESTAMP), MAX(TIMESTAMP), COUNT(*) FROM SICM_KM_TRAZA_CORREGIDA WHERE ID_OBSERVACION = :i
    ''', i=id_obs)
    tmin, tmax, n = cur.fetchone()
    cur.execute('''
        SELECT tr.ID_SERVICIO, COUNT(*) puntos
        FROM SICM_KM_TRAZA_CORREGIDA tc
        JOIN SICM_KM_TRAZA_RECALC tr
          ON tr.FECHA_HORA = tc.TIMESTAMP AND tr.LATITUD = tc.LATITUD AND tr.LONGITUD = tc.LONGITUD
         AND tr.FECHA_HORA BETWEEN :tmin - 1 AND :tmax + 1
        WHERE tc.ID_OBSERVACION = :i
        GROUP BY tr.ID_SERVICIO
        ORDER BY puntos DESC
    ''', i=id_obs, tmin=tmin, tmax=tmax)
    cands = cur.fetchall()
    print(f"ID_OBS={id_obs} | total puntos corregidos={n} | candidatos: {cands}")

cur.close(); con.close()
