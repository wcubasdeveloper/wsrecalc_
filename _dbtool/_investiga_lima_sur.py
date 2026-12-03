import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
RUC = '20504326617'

print("=== SICM_REPO_CARGA (bitacora de cargas de reposicion) para este RUC ===")
cur.execute("""
    SELECT ID_CARGA, RUC_EMPRESA, ARCHIVO, ESTADO, SERVICIOS_TOTAL, KM_TOTAL_APROBADO,
           FECHA_CARGA, FECHA_SERVICIO_MIN, FECHA_SERVICIO_MAX
    FROM SICM_REPO_CARGA
    WHERE RUC_EMPRESA = :r
    ORDER BY FECHA_CARGA
""", r=RUC)
for row in cur.fetchall():
    print(" ", row)

print("\n=== Resumen V_SICM_REPO_VIAJE (repo) por dia ===")
cur.execute("""
    SELECT FECHA_SERVICIO, COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM V_SICM_REPO_VIAJE
    WHERE RUC_EMPRESA = :r
    GROUP BY FECHA_SERVICIO
    ORDER BY FECHA_SERVICIO
""", r=RUC)
for row in cur.fetchall():
    print(" ", row)

print("\n=== Resumen V_SICM_KM_SERVICIO_RECALC (oficial, sin repuestos) por semana, 03-jun/02-jul ===")
cur.execute("""
    SELECT TRUNC(FECHA_SERVICIO,'IW') SEMANA, COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE RUC_EMPRESA = :r
      AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND ES_VIAJE_REPUESTO <> 1
    GROUP BY TRUNC(FECHA_SERVICIO,'IW')
    ORDER BY 1
""", r=RUC)
for row in cur.fetchall():
    print(" ", row)

print("\n=== Cuantos viajes oficiales tienen FLAG_VIAJE_REPUESTO=1 (deberian excluirse) para este RUC ===")
cur.execute("""
    SELECT COUNT(*), SUM(
        CASE WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             ELSE s.KM_COMERCIALES END)
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    WHERE s.RUC_EMPRESA = :r
      AND s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND s.FLAG_VIAJE_REPUESTO = 1
""", r=RUC)
print(" ", cur.fetchone())

print("\n=== Suma solo oficial (SIN excluir repuestos, sin filtro programacion, base directa) ===")
cur.execute("""
    SELECT COUNT(*), SUM(
        CASE WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             ELSE s.KM_COMERCIALES END)
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    WHERE s.RUC_EMPRESA = :r
      AND s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND NVL(s.TRAMAS_TOTAL,0) > 0
""", r=RUC)
print(" ", cur.fetchone())

cur.close(); con.close()
