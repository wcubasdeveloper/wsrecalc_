"""Verifica (solo SELECT) que un dia quedo bien: SICM_KM_CARGA en OK/PENDIENTE, CUADRA='S', servicios>0. Exit 0 = bien."""
import os, sys, oracledb
dia = sys.argv[1]
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor()
cur.execute("SELECT ESTADO, SERVICIOS, TRAZAS, KM_TOTAL, CUADRA, FLAG_PRESUPUESTO_ALCANZA FROM SICM_KM_CARGA WHERE DIA=TO_DATE(:d,'YYYY-MM-DD')", d=dia)
c = cur.fetchone()
cur.execute("SELECT COUNT(*), MIN(ID_SERVICIO), MAX(ID_SERVICIO) FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO=TO_DATE(:d,'YYYY-MM-DD')", d=dia)
s = cur.fetchone()
ok = bool(c) and c[0] in ("OK", "PENDIENTE") and c[4] == "S" and (s[0] or 0) > 0 and s[0] == c[1]
print(f"VERIFICA {dia}: carga={c} servicios_tabla={s} -> {'BIEN' if ok else 'MAL'}")
sys.exit(0 if ok else 1)
