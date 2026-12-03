import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.execute("SELECT TEXT FROM ALL_VIEWS WHERE VIEW_NAME = 'V_SICM_REPO_VIAJE'")
r = cur.fetchone()
print(r[0].read() if hasattr(r[0], 'read') else r[0])
cur.close(); con.close()
