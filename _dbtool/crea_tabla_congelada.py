"""
Opcion 1 (congelar con snapshot): crea SICM_KM_SERVICIO_CONGELADO para el rango
03-jun al 02-jul-2026, reproduciendo EXACTO lo que ya se envio en el Excel oficial
(incluido el error de duplicacion en RAPIDO TRANSURBANO, PALMARI, LIMA URBAN
COMPANY y CKF por filas repetidas en PLACAS_OPERATIVAS).

Paso 1: base = 1 copia de cada fila con FLAG_PROGRAMADO=1 (viajes reales, con
programacion confirmada segun el Excel ya enviado).
Paso 2: duplicado = 1 copia adicional (NRO_COPIA=2) SOLO para las combinaciones
placa+dia de esas 4 empresas que tenian >1 fila en PLACAS_OPERATIVAS -- reproduce
el bug tal cual quedo reflejado en el Excel.

No modifica SICM_KM_SERVICIO_RECALC ni ninguna tabla existente. Tabla nueva,
aditiva, sin riesgo para el resto del sistema.
"""
import oracledb, os, time

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

FECHA_INI = "TO_DATE('2026-06-03','YYYY-MM-DD')"
FECHA_FIN = "TO_DATE('2026-07-02','YYYY-MM-DD')"
RUCS_DUPLICADOS = "('20612389862','20159488099','20606868503','20548632766')"

# ---- 0) Verificar si ya existe ----
cur.execute("SELECT COUNT(*) FROM USER_TABLES WHERE TABLE_NAME = 'SICM_KM_SERVICIO_CONGELADO'")
existe = cur.fetchone()[0]
if existe:
    print("La tabla SICM_KM_SERVICIO_CONGELADO YA EXISTE. Abortando para no pisarla.")
    cur.close(); con.close()
    raise SystemExit(1)

COLS_SELECT = """
    s.ID_SERVICIO, s.PLACA, s.IMEI, s.CODIGO_RUTA, s.SENTIDO, s.SENTIDO_ORIGINAL, s.SENTIDO_CORREGIDO,
    s.RUC_EMPRESA, s.DNI_CONDUCTOR, s.TSINITIALTRIP, s.FECHA_SERVICIO, s.HORA_INICIO, s.HORA_FIN,
    s.LARGO_RUTA_KM, s.KM_COMERCIALES, s.KM_TOTALES_HAVERSINE, s.FRACCION_INICIO, s.FRACCION_FIN,
    s.RESULTADO_SERVICIO, s.TRAMAS_TOTAL, s.TRAMAS_EN_RUTA, s.TRAMAS_FUERA_RUTA, s.TRAMAS_DESCARTADAS,
    s.PORCENTAJE_EN_RUTA, s.ID_ESTADO, s.MOTIVO_CIERRE, s.FECHA_REGISTRO, s.FLAG_ESTADO, s.KM_ADICIONAL_APROBADO,
    CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END AS KM_RUTA_SENTIDO,
    CASE
        WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
        THEN ROUND(NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2, 2)
        ELSE s.KM_COMERCIALES
    END AS KM_COMERCIALES_APROBADO,
    tv.CARROCERIA_SUBSIDIO,
    NVL(s.FLAG_VIAJE_REPUESTO,0) AS ES_VIAJE_REPUESTO
"""

print("=== Paso 1: CREATE TABLE (base, 1 copia por viaje real con FLAG_PROGRAMADO=1) ===")
t0 = time.time()
cur.execute(f"""
    CREATE TABLE SICM_KM_SERVICIO_CONGELADO AS
    SELECT {COLS_SELECT}, 1 AS NRO_COPIA
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    JOIN TM_VEHICULO@DBL_ORCLATU tv ON tv.PLACA = s.PLACA
    WHERE s.FLAG_PROGRAMADO = 1
      AND s.FECHA_SERVICIO BETWEEN {FECHA_INI} AND {FECHA_FIN}
""")
con.commit()
print(f"  OK ({time.time()-t0:.1f}s)")

cur.execute("SELECT COUNT(*) FROM SICM_KM_SERVICIO_CONGELADO")
print("  Filas base insertadas:", cur.fetchone()[0])

print("\n=== Paso 2: INSERT duplicado (NRO_COPIA=2) para los 205 combos con PLACAS_OPERATIVAS duplicado ===")
t0 = time.time()
cur.execute(f"""
    INSERT INTO SICM_KM_SERVICIO_CONGELADO
    SELECT {COLS_SELECT}, 2 AS NRO_COPIA
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    JOIN TM_VEHICULO@DBL_ORCLATU tv ON tv.PLACA = s.PLACA
    WHERE s.FLAG_PROGRAMADO = 1
      AND s.FECHA_SERVICIO BETWEEN {FECHA_INI} AND {FECHA_FIN}
      AND s.RUC_EMPRESA IN {RUCS_DUPLICADOS}
      AND EXISTS (
          SELECT 1 FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU po
          WHERE po.PLACA = s.PLACA AND po.FECHA_OPERATIVA = s.FECHA_SERVICIO
          GROUP BY po.PLACA, po.FECHA_OPERATIVA
          HAVING COUNT(*) > 1
      )
""")
n_dup = cur.rowcount
con.commit()
print(f"  OK ({time.time()-t0:.1f}s) - {n_dup} filas duplicadas insertadas")

print("\n=== Paso 3: columnas de auditoria + PK ===")
cur.execute("ALTER TABLE SICM_KM_SERVICIO_CONGELADO ADD ID_CONGELADO NUMBER GENERATED ALWAYS AS IDENTITY")
cur.execute("ALTER TABLE SICM_KM_SERVICIO_CONGELADO ADD FECHA_CONGELACION DATE DEFAULT SYSDATE NOT NULL")
cur.execute("ALTER TABLE SICM_KM_SERVICIO_CONGELADO ADD CONSTRAINT PK_KM_SERV_CONGELADO PRIMARY KEY (ID_CONGELADO)")
cur.execute("CREATE INDEX IDX_KM_CONGEL_RUC_PLACA_FEC ON SICM_KM_SERVICIO_CONGELADO (RUC_EMPRESA, PLACA, FECHA_SERVICIO)")
con.commit()
print("  OK")

cur.execute("SELECT COUNT(*), COUNT(DISTINCT RUC_EMPRESA) FROM SICM_KM_SERVICIO_CONGELADO")
print("\nTotal filas en tabla congelada:", cur.fetchone())

cur.close(); con.close()
