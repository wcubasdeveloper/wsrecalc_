import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print("=== Filas en PLACAS_OPERATIVAS para CMN021 04/06/2026 ===")
cur.execute("""
    SELECT RUC, RUTA, FECHA_OPERATIVA, FECHA_REGISTRO, ESTADO
    FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
    WHERE PLACA='CMN021' AND FECHA_OPERATIVA=TO_DATE('2026-06-04','YYYY-MM-DD')
""")
for r in cur.fetchall():
    print(" ", r)

print("\n=== Filas en TR_EMPRESA_RUTA para ruta 1243 (deberia ser 1) ===")
cur.execute("SELECT CODIGO_RUTA, RUC, LONGITUD_IDA, LONGITUD_VUELTA FROM TR_EMPRESA_RUTA@DBL_ORCLATU WHERE CODIGO_RUTA='1243'")
for r in cur.fetchall():
    print(" ", r)

print("\n=== Filas en TM_VEHICULO para CMN021 (deberia ser 1) ===")
cur.execute("SELECT PLACA, CARROCERIA_SUBSIDIO FROM TM_VEHICULO@DBL_ORCLATU WHERE PLACA='CMN021'")
for r in cur.fetchall():
    print(" ", r)

print("\n=== Cuantas placas+dia (rango 03-jun/02-jul) tienen MAS DE 1 fila en PLACAS_OPERATIVAS? ===")
cur.execute("""
    SELECT COUNT(*) FROM (
        SELECT PLACA, FECHA_OPERATIVA, COUNT(*) N
        FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
        WHERE FECHA_OPERATIVA BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
        GROUP BY PLACA, FECHA_OPERATIVA
        HAVING COUNT(*) > 1
    )
""")
print("  Combinaciones placa+dia con duplicado en PLACAS_OPERATIVAS:", cur.fetchone()[0])

print("\n=== De esas, cuantas son de las 4 empresas afectadas? (via join a SICM_KM_SERVICIO_RECALC) ===")
cur.execute("""
    SELECT s.RUC_EMPRESA, COUNT(DISTINCT s.PLACA||'|'||s.FECHA_SERVICIO) combos_con_dup
    FROM SICM_KM_SERVICIO_RECALC s
    WHERE s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND s.RUC_EMPRESA IN ('20612389862','20159488099','20606868503','20548632766')
      AND EXISTS (
        SELECT 1 FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU po
        WHERE po.PLACA = s.PLACA AND po.FECHA_OPERATIVA = s.FECHA_SERVICIO
        GROUP BY po.PLACA, po.FECHA_OPERATIVA
        HAVING COUNT(*) > 1
      )
    GROUP BY s.RUC_EMPRESA
""")
for r in cur.fetchall():
    print(" ", r)

cur.close(); con.close()
