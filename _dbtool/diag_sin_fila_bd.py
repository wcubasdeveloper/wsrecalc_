"""
Diagnostico de casos SIN_FILA_BD: para un set de placa+fecha que el Excel dice que
tuvieron viajes pero SICM_KM_SERVICIO_RECALC no tiene ninguna fila (bajo el RUC del
Excel), verificar:
  1) Si existe esa placa+fecha en SICM_KM_SERVICIO_RECALC bajo OTRO RUC/ruta.
  2) Si no existe en absoluto, si existe alguna transmision cruda para esa placa+fecha
     en SICM_VEHICULO_TRANSMISIONES (para saber si el dato de GPS llego o no).
"""
import oracledb
import os

# Muestras representativas tomadas de la salida anterior (placa, fecha, ruc_excel)
CASOS = [
    ('CMN021', '2026-06-04', '20612389862', 'RAPIDO TRANSURBANO'),
    ('CTR536', '2026-06-09', '20612389862', 'RAPIDO TRANSURBANO'),
    ('B4G956', '2026-06-19', '20143236197', 'SN JUAN BAUTISTA'),
    ('A9W760', '2026-06-17', '20135037967', 'AMANCAES'),
    ('APS945', '2026-06-09', '20159488099', 'PALMARI'),
    ('B3G729', '2026-06-15', '20536007785', 'CHABAQUITO'),
    ('D7L895', '2026-06-17', '20606868503', 'LIMA URBAN COMPANY'),
    ('CMH568', '2026-06-03', '20548632766', 'CKF'),
]

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

for placa, fecha, ruc, nombre in CASOS:
    print(f"=== {placa} | {fecha} | Excel RUC={ruc} ({nombre}) ===")

    # 1) Existe en SICM_KM_SERVICIO_RECALC bajo cualquier RUC/ruta?
    cur.execute("""
        SELECT RUC_EMPRESA, CODIGO_RUTA, SENTIDO, NVL(TRAMAS_TOTAL,0), KM_COMERCIALES
        FROM SICM_KM_SERVICIO_RECALC
        WHERE PLACA = :p AND FECHA_SERVICIO = TO_DATE(:f,'YYYY-MM-DD')
    """, p=placa, f=fecha)
    filas = cur.fetchall()
    if filas:
        for r in filas:
            print(f"    SICM_KM_SERVICIO_RECALC: RUC={r[0]} RUTA={r[1]} SENTIDO={r[2]} TRAMAS={r[3]} KM={r[4]}")
    else:
        print("    SICM_KM_SERVICIO_RECALC: NINGUNA fila para esa placa+fecha (bajo ningun RUC).")

    # 2) Hay transmisiones crudas para esa placa+fecha? (rango de fecha, sin TRUNC, para poder usar indice)
    cur.execute("""
        SELECT COUNT(*), MIN(FECHA_HORA_TRACK), MAX(FECHA_HORA_TRACK)
        FROM SICM_VEHICULO_TRANSMISIONES
        WHERE PLACA = :p
          AND FECHA_HORA_TRACK >= TO_DATE(:f,'YYYY-MM-DD')
          AND FECHA_HORA_TRACK < TO_DATE(:f,'YYYY-MM-DD') + 1
    """, p=placa, f=fecha)
    n, mn, mx = cur.fetchone()
    print(f"    SICM_VEHICULO_TRANSMISIONES: {n} tramas crudas ese dia (rango {mn} a {mx})")

    # 3) Placa registrada en PLACAS_OPERATIVAS para ese dia, bajo que RUC?
    cur.execute("""
        SELECT RUC, RUTA, FECHA_OPERATIVA, FECHA_REGISTRO, ESTADO
        FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU
        WHERE PLACA = :p AND FECHA_OPERATIVA = TO_DATE(:f,'YYYY-MM-DD')
    """, p=placa, f=fecha)
    prog = cur.fetchall()
    if prog:
        for r in prog:
            print(f"    PLACAS_OPERATIVAS: RUC={r[0]} RUTA={r[1]} FECHA_OP={r[2]} FECHA_REG={r[3]} ESTADO={r[4]}")
    else:
        print("    PLACAS_OPERATIVAS: sin registro para esa placa+fecha.")
    print()

cur.close(); con.close()
