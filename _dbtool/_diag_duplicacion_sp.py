import oracledb, os
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print("=== Definicion de V_SICM_KM_SERVICIO_RECALC ===")
cur.execute("""
    SELECT TEXT FROM ALL_VIEWS WHERE VIEW_NAME = 'V_SICM_KM_SERVICIO_RECALC'
""")
r = cur.fetchone()
print(r[0].read() if hasattr(r[0], 'read') else r[0])

print("\n=== Filas en TM_EMPRESA@DBL_ORCLATU por RUC (empresas afectadas vs no afectadas) ===")
rucs = ['20612389862', '20159488099', '20606868503', '20548632766', '20126076101', '20135037967']
for ruc in rucs:
    cur.execute("SELECT RUC, RAZON_SOCIAL, ID_ESTADO FROM TM_EMPRESA@DBL_ORCLATU WHERE RUC = :r", r=ruc)
    filas = cur.fetchall()
    print(f"  RUC {ruc}: {len(filas)} filas -> {filas}")

print("\n=== Reproduciendo el SP para CMN021 04/06/2026 (contando filas resultantes) ===")
cur.execute("""
    SELECT COUNT(*)
    FROM V_SICM_KM_SERVICIO_RECALC s
    INNER JOIN TM_EMPRESA@DBL_ORCLATU TE ON TE.RUC = S.RUC_EMPRESA
    WHERE s.FECHA_SERVICIO = TO_DATE('2026-06-04','YYYY-MM-DD')
      AND s.PLACA = 'CMN021'
      AND s.ES_VIAJE_REPUESTO <> 1
""")
print("  Filas que devolveria el SP:", cur.fetchone()[0])

cur.execute("""
    SELECT COUNT(*)
    FROM V_SICM_KM_SERVICIO_RECALC s
    WHERE s.FECHA_SERVICIO = TO_DATE('2026-06-04','YYYY-MM-DD')
      AND s.PLACA = 'CMN021'
""")
print("  Filas en la VISTA sola (sin join a TM_EMPRESA):", cur.fetchone()[0])

cur.close(); con.close()
