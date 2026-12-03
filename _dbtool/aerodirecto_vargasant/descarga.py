import os, oracledb, csv
c = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL")).cursor()
B = os.path.dirname(os.path.abspath(__file__))
c.execute("""SELECT rec.SSENTIDO, rec.NORDEN, rec.NLATITUD, rec.NLONGITUD FROM TR_EMPRESA_RUTA@DBL_ORCLATU er
  JOIN TR_EMPRESA_RUTA_RECORRIDO@DBL_ORCLATU rec ON rec.ID_EMPRESA_RUTA = er.ID_EMPRESA_RUTA WHERE er.ID_ESTADO=1 AND er.CODIGO_RUTA='1219' ORDER BY 1,2""")
w = csv.writer(open(os.path.join(B, "geo1219.csv"), "w", newline="")); w.writerow(["SENTIDO","ORDEN","LAT","LON"]); n=0
for r in c: w.writerow(r); n+=1
print("geom", n)
c.execute("""SELECT DISTINCT DR.ID_DESVIO_RUTA, C.CODIGO_SENTIDO, C.LATITUD, C.LONGITUD FROM TM_DESVIO_RUTA@DBL_ORCLATU DR
  JOIN TM_DESVIO_RUTA_COORDENADA@DBL_ORCLATU C ON C.ID_DESVIO_RUTA = DR.ID_DESVIO_RUTA AND C.ESTADO_VERSION='A'
  WHERE DR.CODIGO_RUTA='1219' AND DR.ESTADO_REGISTRO='1' AND TRUNC(DR.FECHA_INICIO) <= DATE '2026-10-14' AND (DR.FECHA_FIN IS NULL OR TRUNC(DR.FECHA_FIN) >= DATE '2026-08-16')""")
w = csv.writer(open(os.path.join(B, "desvio1219.csv"), "w", newline="")); w.writerow(["ID","SENTIDO","LAT","LON"]); n=0
for r in c: w.writerow(r); n+=1
print("desvio", n)
P = ["CWX625","CWZ090","CXA208","CXH243","CWZ092","CXC048","CWY069","CXG147","CXG607","CTX485","CTX307","CVH546","CVH019","CWZ123"]
IN = ",".join(f"'{p}'" for p in P)
c.execute(f"""SELECT ID_SERVICIO, UPPER(REPLACE(PLACA,'-','')), TRUNC(FECHA_SERVICIO), CAST(HORA_INICIO AS DATE), CAST(HORA_FIN AS DATE), SENTIDO, ID_ESTADO, NVL(FLAG_PROGRAMADO,0),
   ROUND(KM_COMERCIALES,3), ROUND(NVL(KM_COMERCIALES_APROBADO,0),3), ROUND(NVL(MONTO_COMERCIAL_APROBADO,0),2), TRAMAS_TOTAL, PORCENTAJE_EN_RUTA, RESULTADO_SERVICIO, CARROCERIA_SUBSIDIO_REGISTRO
 FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO BETWEEN DATE '2026-08-16' AND DATE '2026-10-14' AND UPPER(REPLACE(PLACA,'-','')) IN ({IN}) ORDER BY 2,4""")
w = csv.writer(open(os.path.join(B, "oficial.csv"), "w", newline="", encoding="utf-8")); w.writerow([d[0] for d in c.description]); n=0
for r in c: w.writerow(r); n+=1
print("oficial", n)
