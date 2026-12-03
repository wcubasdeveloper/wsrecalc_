import os, oracledb, csv
c = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL")).cursor()
B = os.path.dirname(os.path.abspath(__file__))
c.execute("SELECT ID_EMPRESA_RUTA, RUC, CODIGO_RUTA, ID_ESTADO, LONGITUD_IDA, LONGITUD_VUELTA FROM TR_EMPRESA_RUTA@DBL_ORCLATU WHERE CODIGO_RUTA LIKE '%SX%' OR CODIGO_RUTA LIKE '1219%'")
print("rutas SX / 1219*:", c.fetchall())
c.execute("""SELECT rec.SSENTIDO, MAX(rec.SNOMRUTA), MAX(rec.SNOMSENTIDO), COUNT(*), MAX(rec.NRO_VERSION_RUTA) FROM TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec WHERE rec.ID_EMPRESA_RUTA=939 GROUP BY rec.SSENTIDO"""); print(c.fetchall())
c.execute("""SELECT rec.SSENTIDO, rec.NORDEN, rec.NLATITUD, rec.NLONGITUD FROM TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec WHERE rec.ID_EMPRESA_RUTA=939 ORDER BY 1,2""")
rows = c.fetchall(); w = csv.writer(open(os.path.join(B, "geoSX.csv"), "w", newline="")); w.writerow(["SENTIDO","ORDEN","LAT","LON"]); w.writerows(rows)
for s in sorted({r[0] for r in rows}):
    rr = [r for r in rows if r[0] == s]; print(s, "inicio", rr[0][2:], "fin", rr[-1][2:])
c.execute("SELECT DISTINCT CODIGO_RUTA FROM TM_DESVIO_RUTA@DBL_ORCLATU WHERE CODIGO_RUTA LIKE '1219%'"); print("desvios:", c.fetchall())
c.execute("SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE TRIM(CODIGO_RUTA) LIKE '1219-SX%' AND FECHA_SERVICIO >= DATE '2026-08-16'"); print("viajes SICM con 1219-SX:", c.fetchone())
