import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.execute("""
    SELECT s.SID, s.SERIAL#, s.STATUS, s.LAST_CALL_ET, s.EVENT, s.SQL_ID, s.BLOCKING_SESSION
    FROM V$SESSION s
    WHERE s.USERNAME = :u
    ORDER BY s.LAST_CALL_ET DESC
""", u=user)
for r in cur.fetchall():
    print(r)
cur.close(); con.close()
