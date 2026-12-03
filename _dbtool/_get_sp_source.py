import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Buscar en que schema esta el paquete (puede no ser el nuestro)
cur.execute("""
    SELECT OWNER, OBJECT_NAME, OBJECT_TYPE, STATUS
    FROM ALL_OBJECTS
    WHERE OBJECT_NAME = 'PKG_SICM_METRICAS_VIAJES'
""")
rows = cur.fetchall()
print("Objeto encontrado en:")
for r in rows:
    print(" ", r)

if not rows:
    print("No se encontro el paquete en ALL_OBJECTS (puede requerir permisos o estar en otro schema via dblink).")
else:
    owner = rows[0][0]
    cur.execute("""
        SELECT TEXT FROM ALL_SOURCE
        WHERE OWNER = :o AND NAME = 'PKG_SICM_METRICAS_VIAJES' AND TYPE = 'PACKAGE BODY'
        ORDER BY LINE
    """, o=owner)
    lines = cur.fetchall()
    print(f"\n--- PACKAGE BODY ({len(lines)} lineas) ---")
    full = "".join(l[0] for l in lines)
    print(full)

cur.close(); con.close()
