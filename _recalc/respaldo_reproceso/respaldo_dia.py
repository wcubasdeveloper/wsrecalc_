"""Respaldo (solo SELECT) de un dia de _RECALC a CSV: fila de SICM_KM_CARGA y filas completas de SICM_KM_SERVICIO_RECALC.
Uso: python respaldo_dia.py 2026-10-22 <carpeta>"""
import os, sys, csv, oracledb
dia, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], expire_time=1,
                       dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor(); cur.arraysize = 20000
for nombre, sql in [("CARGA", "SELECT * FROM SICM_KM_CARGA WHERE DIA = TO_DATE(:d,'YYYY-MM-DD')"),
                    ("SERVICIO_RECALC", "SELECT * FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = TO_DATE(:d,'YYYY-MM-DD') ORDER BY ID_SERVICIO")]:
    p = os.path.join(out, f"{nombre}_{dia}.csv")
    if os.path.exists(p) and os.path.getsize(p) > 0:
        print(f"{nombre}: ya existe {p}, no se sobrescribe"); continue
    cur.execute(sql, d=dia); n = 0
    with open(p + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow([c[0] for c in cur.description])
        for r in cur: w.writerow(r); n += 1
    os.replace(p + ".tmp", p)
    print(f"{nombre}: {n} filas -> {p}")
