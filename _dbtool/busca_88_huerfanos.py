import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

cur.execute('''
    SELECT o.ID_SERVICIO
    FROM SICM_KM_OBSERVACION o
    WHERE NOT EXISTS (SELECT 1 FROM SICM_KM_SERVICIO_RECALC s WHERE s.ID_SERVICIO = o.ID_SERVICIO)
''')
ids = [str(r[0]) for r in cur.fetchall()]
print(f"IDs huerfanos: {len(ids)}")
ids_sql = ",".join(ids)

for tabla, cond_extra in [
    ('SICM_KM_SERVICIO_RECALC_BKREASIG', ''),
    ('SICM_KM_SERVICIO', ''),
    ('SICM_KM_TRAZA_RECALC', ''),
]:
    cur.execute(f"SELECT COUNT(*), COUNT(DISTINCT ID_SERVICIO) FROM {tabla} WHERE ID_SERVICIO IN ({ids_sql})")
    print(f"  {tabla}: {cur.fetchone()}")

cur.close(); con.close()
