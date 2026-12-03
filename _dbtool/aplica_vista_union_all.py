import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

with open(r'_dbtool\nueva_vista_union_all.sql', 'r', encoding='utf-8') as f:
    sql = f.read()

print("Aplicando CREATE OR REPLACE VIEW ...")
cur.execute(sql)
con.commit()

cur.execute("SELECT STATUS FROM USER_OBJECTS WHERE OBJECT_NAME = 'V_SICM_KM_SERVICIO_RECALC' AND OBJECT_TYPE = 'VIEW'")
print("Estado de la vista:", cur.fetchone())

cur.close(); con.close()
