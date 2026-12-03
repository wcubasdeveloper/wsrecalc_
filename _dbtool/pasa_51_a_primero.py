"""
Inserta en SICM_KM_SERVICIO_PRIMERO (antes CONGELADA) los viajes OFICIALES
(ES_VIAJE_REPUESTO=0, es decir NO reemplazados por reposicion) de las 51 empresas
de RESUMEN_51_EMPRESAS.xlsx, leidos de la VISTA V_SICM_KM_SERVICIO_RECALC (estado
actual), para el rango 03-jun al 02-jul-2026. Cierra ese periodo solo con la parte
oficial -- la reposicion de estas empresas se maneja aparte (ver casos LIMA SUR /
JOSE OLAYA, reposicion aun en revision).

Evita duplicar empresas que ya estuvieran cargadas en SICM_KM_SERVICIO_PRIMERO
(las 109 de DATA PARA REVISION WILLIAM.xlsx).
"""
import openpyxl
import oracledb
import os

wb = openpyxl.load_workbook(r'_recalcreposicion\RESUMEN_51_EMPRESAS.xlsx', read_only=True, data_only=True)
ws = wb['Resumen Reposicion']
rucs_51 = []
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None or row[2] is None:
        continue
    rucs_51.append(str(row[2]).strip())
print(f"RUC en RESUMEN_51_EMPRESAS: {len(rucs_51)}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# RUC ya presentes en SICM_KM_SERVICIO_PRIMERO (las 109 anteriores)
cur.execute("SELECT DISTINCT RUC_EMPRESA FROM SICM_KM_SERVICIO_PRIMERO")
ya_cargados = {str(r[0]).strip() for r in cur.fetchall()}

overlap = [r for r in rucs_51 if r in ya_cargados]
nuevos = [r for r in rucs_51 if r not in ya_cargados]
print(f"RUC de las 51 que YA estaban en SICM_KM_SERVICIO_PRIMERO (se omiten para no duplicar): {len(overlap)}")
for r in overlap:
    print("  ", r)
print(f"RUC de las 51 a insertar ahora: {len(nuevos)}")

if not nuevos:
    print("Nada que insertar.")
    cur.close(); con.close()
    raise SystemExit(0)

placeholders = ",".join(f"'{r}'" for r in nuevos)

COLS = """
    ID_SERVICIO, PLACA, IMEI, CODIGO_RUTA, SENTIDO, SENTIDO_ORIGINAL, SENTIDO_CORREGIDO,
    RUC_EMPRESA, DNI_CONDUCTOR, TSINITIALTRIP, FECHA_SERVICIO, HORA_INICIO, HORA_FIN,
    LARGO_RUTA_KM, KM_COMERCIALES, KM_TOTALES_HAVERSINE, FRACCION_INICIO, FRACCION_FIN,
    RESULTADO_SERVICIO, TRAMAS_TOTAL, TRAMAS_EN_RUTA, TRAMAS_FUERA_RUTA, TRAMAS_DESCARTADAS,
    PORCENTAJE_EN_RUTA, ID_ESTADO, MOTIVO_CIERRE, FECHA_REGISTRO, FLAG_ESTADO,
    KM_ADICIONAL_APROBADO, KM_RUTA_SENTIDO, KM_COMERCIALES_APROBADO, CARROCERIA_SUBSIDIO,
    ES_VIAJE_REPUESTO
"""

print("\n=== INSERT desde V_SICM_KM_SERVICIO_RECALC (ES_VIAJE_REPUESTO=0) ===")
cur.execute(f"""
    INSERT INTO SICM_KM_SERVICIO_PRIMERO ({COLS}, NRO_COPIA)
    SELECT {COLS}, 1
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE RUC_EMPRESA IN ({placeholders})
      AND ES_VIAJE_REPUESTO = 0
      AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
""")
n = cur.rowcount
con.commit()
print(f"Filas insertadas: {n}")

cur.execute(f"""
    SELECT RUC_EMPRESA, COUNT(*), SUM(KM_COMERCIALES_APROBADO) + SUM(NVL(KM_ADICIONAL_APROBADO,0))
    FROM SICM_KM_SERVICIO_PRIMERO
    WHERE RUC_EMPRESA IN ({placeholders})
    GROUP BY RUC_EMPRESA
""")
print(f"\n{'RUC':13s} {'Viajes':>8s} {'KM (aprobado+ajustado)':>24s}")
for ruc, viajes, km in cur.fetchall():
    print(f"{ruc:13s} {viajes:8d} {float(km) if km else 0:24,.2f}")

cur.close(); con.close()
