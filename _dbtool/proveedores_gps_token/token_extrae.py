"""Extrae tokens activos SIN la columna TOKEN, y cruza con viajes del subsidio. Solo SELECT."""
import os, csv, oracledb
B = os.path.dirname(os.path.abspath(__file__))
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor(); cur.arraysize = 5000
def dump(name, sql):
    cur.execute(sql); cols = [c[0] for c in cur.description]
    with open(os.path.join(B, name), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t"); w.writerow(cols); n = 0
        for r in cur: w.writerow(["" if x is None else (x.strftime("%Y-%m-%d %H:%M:%S") if hasattr(x, "strftime") else x) for x in r]); n += 1
    print(name, n)
dump("tokens.csv", """SELECT ID_EMP_TRANSPORTE_TOKE ID, TRIM(RUC_EMPRESA) RUC, NOMBRE_EMPRESA_TRANSPORTE EMPRESA, OPERADOR_TECNOLOGICO OPERADOR,
  DIAS_VIGENCIA, ID_ESTADO, FECHA_REG, FECHA_VENCIMIENTO FROM GPS_EMP_TRANSPORTE_TOKEN ORDER BY ID_EMP_TRANSPORTE_TOKE""")
dump("token_hist_cols.csv", "SELECT column_name, data_type FROM user_tab_columns WHERE table_name='GPS_EMP_TOKEN_HISTORIAL' ORDER BY column_id")
dump("ruc_viajes.csv", """SELECT TRIM(RUC_EMPRESA) RUC, COUNT(DISTINCT UPPER(TRIM(PLACA))) VEHICULOS, COUNT(*) VIAJES, MAX(FECHA_SERVICIO) ULTIMO_VIAJE
  FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO BETWEEN DATE '2026-10-15' AND DATE '2026-11-13'
  AND NVL(TRAMAS_TOTAL,0) > 0 AND FLAG_PROGRAMADO = 1 AND ID_ESTADO = 2 GROUP BY TRIM(RUC_EMPRESA)""")
dump("ruc_ultimo.csv", """SELECT TRIM(RUC_EMPRESA) RUC, MAX(FECHA_SERVICIO) ULTIMO_SERVICIO, COUNT(DISTINCT UPPER(TRIM(PLACA))) VEH_7D
  FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO >= TRUNC(SYSDATE) - 7 GROUP BY TRIM(RUC_EMPRESA)""")
