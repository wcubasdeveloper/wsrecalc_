"""Extrae de PROD el agregado por placa para el detalle de pago (mismo universo que el
libro de seguimiento: 574 placas, ID_ESTADO=2, TRAMAS_TOTAL>0, FLAG_PROGRAMADO=1)."""
import csv, os, sys, oracledb
B = os.path.dirname(os.path.abspath(__file__))
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor(); cur.arraysize = 5000
placas = sorted({r["PLACA"] for r in csv.DictReader(open(os.path.join(B, "lista.csv"), encoding="utf-8"), delimiter="\t")})
IN = ",".join(f"'{p}'" for p in placas)

# periodo -> (desde, hasta)
ETAPAS = {"2": ("2026-09-15", "2026-10-14"), "3E1": ("2026-10-15", "2026-10-20"), "3E2": ("2026-10-21", "2026-11-13")}
modo = sys.argv[1] if len(sys.argv) > 1 else "todo"

if modo == "info":
    cur.execute("SELECT MIN(DIA), MAX(DIA), COUNT(DISTINCT DIA) FROM SICM_KM_CARGA WHERE DIA >= DATE '2026-10-15'"); print("SICM_KM_CARGA P3:", cur.fetchone())
    cur.execute("""SELECT TRUNC(FECHA_SERVICIO), COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO >= DATE '2026-10-15'
                   GROUP BY TRUNC(FECHA_SERVICIO) ORDER BY 1"""); print("RECALC por dia:", [(str(r[0])[:10], r[1]) for r in cur])
    cur.execute("SELECT text FROM user_views WHERE view_name='V_SICM_KM_SERVICIO_RECALC'"); r = cur.fetchone(); print("VISTA:", r[0] if r else None)
    sys.exit()

w = csv.writer(open(os.path.join(B, "agregado.csv"), "w", newline="", encoding="utf-8"), delimiter="\t")
w.writerow(["PLACA", "RUC", "RUTA", "PERIODO", "DIAS", "VIAJES", "KM_CALCULADO", "KM_PAGADO", "KM_ADICIONAL", "MONTO", "MONTO_ADICIONAL", "CARROCERIA"])
d = csv.writer(open(os.path.join(B, "dias.csv"), "w", newline="", encoding="utf-8"), delimiter="\t")
d.writerow(["PERIODO", "DIAS", "DESDE", "HASTA"])
for per, (de, ha) in ETAPAS.items():
    cur.execute(f"""SELECT UPPER(TRIM(s.PLACA)), TRIM(s.RUC_EMPRESA), TRIM(s.CODIGO_RUTA), COUNT(DISTINCT TRUNC(s.FECHA_SERVICIO)), COUNT(*),
        ROUND(SUM(s.KM_COMERCIALES),2), ROUND(SUM(s.KM_COMERCIALES_APROBADO),2), ROUND(SUM(NVL(s.KM_ADICIONAL_APROBADO,0)),2),
        ROUND(SUM(s.MONTO_COMERCIAL_APROBADO),2), ROUND(SUM(NVL(s.MONTO_ADICIONAL_APROBADO,0)),2), MAX(s.CARROCERIA_SUBSIDIO_REGISTRO)
      FROM SICM_KM_SERVICIO_RECALC s
      WHERE s.FECHA_SERVICIO >= DATE '{de}' AND s.FECHA_SERVICIO < DATE '{ha}' + 1
        AND s.ID_ESTADO = 2 AND s.TRAMAS_TOTAL > 0 AND s.FLAG_PROGRAMADO = 1
        AND UPPER(TRIM(s.PLACA)) IN ({IN})
      GROUP BY UPPER(TRIM(s.PLACA)), TRIM(s.RUC_EMPRESA), TRIM(s.CODIGO_RUTA)""")
    n = 0
    for r in cur:
        w.writerow([r[0], r[1], r[2], per] + ["" if x is None else x for x in r[3:]]); n += 1
    cur.execute(f"SELECT COUNT(DISTINCT DIA) FROM SICM_KM_CARGA WHERE DIA BETWEEN DATE '{de}' AND DATE '{ha}'")
    d.writerow([per, cur.fetchone()[0], de, ha])
    print(per, de, ha, "filas", n)
