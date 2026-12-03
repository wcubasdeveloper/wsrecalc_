"""Ejecuta actualiza_imeis_20194541008.sql en PROD en una sola transaccion (aprobado por el usuario 29/11/2026)."""
import os, re, sys, oracledb
B = os.path.dirname(os.path.abspath(__file__))
sql = open(os.path.join(B, "actualiza_imeis_20194541008.sql"), encoding="utf-8").read()
stmts = [s.strip() for s in re.sub(r"(?m)^--.*$", "", sql).split(";") if s.strip()]
nuevos = sorted(set(re.findall(r"'(996\d{12})'", sql)))
assert len(stmts) == 36 and len(nuevos) == 18, (len(stmts), len(nuevos))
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
                   WHERE vm.PLACA IN ('D5Y793','AYV707','A8R749','AKS790','AVH939','F6T485','AKT708','F6U139','AWG946',
                   'AMJ930','AMZ721','ANR781','APC843','APJ782','AYU764','AYV883','B7Y781','F8L947') ORDER BY 1""")
    rows = cur.fetchall()
    ok = (len(rows) == 18 and all(r[1] == "20194541008" and r[2] == r[3] and r[2] in nuevos and r[4] == 1 and r[5] == 1 for r in rows)
          and len({r[2] for r in rows}) == 18)
    for r in rows: print(r)
    cur.execute(f"SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE IMEI IN ({IN}) GROUP BY IMEI HAVING COUNT(*) > 1)")
    dup = cur.fetchone()[0]
    if not ok or dup:
        raise RuntimeError(f"verificacion fallida: filas={len(rows)} dup={dup}")
    con.commit(); print("COMMIT OK:", len(stmts), "sentencias")
except Exception as e:
    con.rollback(); print("ROLLBACK:", e); sys.exit(1)
