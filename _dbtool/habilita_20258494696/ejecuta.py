"""Ejecuta actualiza_imeis_20258494696.sql en PROD en una sola transaccion (pedido por el usuario 30/11/2026)."""
import os, re, sys, oracledb
B = os.path.dirname(os.path.abspath(__file__))
sql = open(os.path.join(B, "actualiza_imeis_20258494696.sql"), encoding="utf-8").read()
stmts = [s.strip() for s in re.sub(r"(?m)^--.*$", "", sql).split(";") if s.strip()]
nuevos = sorted(set(re.findall(r"'(996\d{12})'", sql)))
N = 13
assert len(stmts) == 2 * N and len(nuevos) == N, (len(stmts), len(nuevos))
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
con.autocommit = False
cur = con.cursor()
IN = ",".join(f"'{n}'" for n in nuevos)
cur.execute(f"SELECT (SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO WHERE IMEI IN ({IN})) + (SELECT COUNT(*) FROM SICM_UNIDAD_GPS WHERE IMEI IN ({IN})) FROM DUAL")
assert cur.fetchone()[0] == 0, "algun IMEI nuevo ya aparecio en la BD; se aborta"
try:
    for s in stmts:
        cur.execute(s)
        if cur.rowcount != 1:
            raise RuntimeError(f"rowcount={cur.rowcount} en: {s[:120]}")
    cur.execute("""SELECT vm.PLACA, vm.RUC, vm.IMEI, g.IMEI, vm.ID_ESTADO, g.ID_ESTADO FROM SICM_VEHICULO_MONITOREO vm
                   JOIN SICM_UNIDAD_GPS g ON g.ID_VEHICULO_MONITOREO = vm.ID_VEHICULO_MONITOREO
                   WHERE vm.PLACA IN ('A3D736','F3U746','F0N478','AVI734','BSP523','AWG769','A6G739','BSQ231','BSO662',
                   'C6L195','F3M815','F3U745','F9K754') ORDER BY 1""")
    rows = cur.fetchall()
    ok = (len(rows) == N and all(r[1] == "20258494696" and r[2] == r[3] and r[2] in nuevos and r[4] == 1 and r[5] == 1 for r in rows)
          and len({r[2] for r in rows}) == N)
    for r in rows: print(r)
    cur.execute(f"SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE IMEI IN ({IN}) GROUP BY IMEI HAVING COUNT(*) > 1)")
    dup = cur.fetchone()[0]
    if not ok or dup:
        raise RuntimeError(f"verificacion fallida: filas={len(rows)} dup={dup}")
    con.commit(); print("COMMIT OK:", len(stmts), "sentencias")
except Exception as e:
    con.rollback(); print("ROLLBACK:", e); sys.exit(1)
