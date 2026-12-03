import oracledb, os

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print("=== 1) Columnas actuales de SICM_KM_SERVICIO_RECALC en PROD ===")
cur.execute("""
    SELECT COLUMN_NAME FROM USER_TAB_COLUMNS
    WHERE TABLE_NAME='SICM_KM_SERVICIO_RECALC'
      AND COLUMN_NAME IN ('FLAG_PROGRAMADO','FECHA_PROGRAMACION_REGISTRO',
                           'LONGITUD_IDA_REGISTRO','LONGITUD_VUELTA_REGISTRO','KM_COMERCIALES_APROBADO')
""")
cols = [r[0] for r in cur.fetchall()]
for c in ['FLAG_PROGRAMADO','FECHA_PROGRAMACION_REGISTRO','LONGITUD_IDA_REGISTRO','LONGITUD_VUELTA_REGISTRO','KM_COMERCIALES_APROBADO']:
    print(f"  {c}: {'EXISTE' if c in cols else 'NO EXISTE'}")

print("\n=== 2) Bitacora SICM_KM_CARGA -- ultimos dias cargados en PROD ===")
cur.execute("""
    SELECT DIA, ESTADO, FECHA_INICIO, FECHA_FIN
    FROM SICM_KM_CARGA
    ORDER BY DIA DESC
    FETCH FIRST 10 ROWS ONLY
""")
for r in cur.fetchall():
    print(" ", r)

print("\n=== 3) FLAG_PROGRAMADO por dia, ultimos 10 dias cargados (para ver si algun _recalc YA corrio con el codigo nuevo) ===")
cur.execute("""
    SELECT FECHA_SERVICIO, NVL(FLAG_PROGRAMADO,-1) FLAG, COUNT(*)
    FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO >= TO_DATE('2026-07-08','YYYY-MM-DD')
    GROUP BY FECHA_SERVICIO, NVL(FLAG_PROGRAMADO,-1)
    ORDER BY 1,2
""")
for r in cur.fetchall():
    print(" ", r)

print("\n=== 4) KM_COMERCIALES_APROBADO / LONGITUD_IDA_REGISTRO poblados en algun dia? (si la columna existe) ===")
if 'KM_COMERCIALES_APROBADO' in cols:
    cur.execute("SELECT COUNT(*), COUNT(KM_COMERCIALES_APROBADO), COUNT(LONGITUD_IDA_REGISTRO) FROM SICM_KM_SERVICIO_RECALC")
    print(" ", cur.fetchone())
else:
    print("  Columna no existe todavia en PROD.")

cur.close(); con.close()

print("\n\n===== Ahora en DEV =====")
cs = os.environ.get('RECALC_CS_DEV')
if not cs:
    print("RECALC_CS_DEV no seteado en el entorno actual -- se omite chequeo DEV.")
else:
    parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
    user = parts['User Id']; pwd = parts['Password']
    dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
    con = oracledb.connect(user=user, password=pwd, dsn=dsn)
    cur = con.cursor()
    cur.execute("""
        SELECT COLUMN_NAME FROM USER_TAB_COLUMNS
        WHERE TABLE_NAME='SICM_KM_SERVICIO_RECALC'
          AND COLUMN_NAME IN ('FLAG_PROGRAMADO','FECHA_PROGRAMACION_REGISTRO',
                               'LONGITUD_IDA_REGISTRO','LONGITUD_VUELTA_REGISTRO','KM_COMERCIALES_APROBADO')
    """)
    cols_dev = [r[0] for r in cur.fetchall()]
    for c in ['FLAG_PROGRAMADO','FECHA_PROGRAMACION_REGISTRO','LONGITUD_IDA_REGISTRO','LONGITUD_VUELTA_REGISTRO','KM_COMERCIALES_APROBADO']:
        print(f"  {c}: {'EXISTE' if c in cols_dev else 'NO EXISTE'}")
    cur.close(); con.close()
