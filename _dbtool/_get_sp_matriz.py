import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

for pkg in ('PKG_SICM_MATRIZ_SERVICIOS', 'PKG_SICM_MATRIZ_REPOSICION'):
    cur.execute("SELECT OWNER FROM ALL_OBJECTS WHERE OBJECT_NAME = :n AND OBJECT_TYPE='PACKAGE BODY'", n=pkg)
    r = cur.fetchone()
    print(f"=== {pkg} (owner={r[0] if r else None}) ===")
    if r:
        owner = r[0]
        cur.execute("""
            SELECT TEXT FROM ALL_SOURCE
            WHERE OWNER = :o AND NAME = :n AND TYPE = 'PACKAGE BODY'
            ORDER BY LINE
        """, o=owner, n=pkg)
        lines = cur.fetchall()
        print("".join(l[0] for l in lines))
    print()

cur.close(); con.close()
