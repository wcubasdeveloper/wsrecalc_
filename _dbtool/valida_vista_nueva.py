import openpyxl
import oracledb
import os
from collections import defaultdict

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_agg = defaultdict(lambda: {'empresa': None, 'viajes': 0, 'km': 0.0})
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None:
        continue
    ruc = str(ruc).strip()
    empresa, km_subsidio = row[4], row[14]
    a = excel_agg[ruc]
    a['empresa'] = empresa
    a['viajes'] += 1
    a['km'] += float(km_subsidio) if km_subsidio is not None else 0.0

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print("=== 1) Periodo 1 via VISTA (V_SICM_KM_SERVICIO_RECALC) vs Excel (109 empresas) ===")
cur.execute("""
    SELECT RUC_EMPRESA, COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY RUC_EMPRESA
""")
db_vista = {}
for ruc, viajes, km in cur.fetchall():
    db_vista[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0}

difs = []
for ruc, e in excel_agg.items():
    d = db_vista.get(ruc, {'viajes': 0, 'km': 0.0})
    dk = round(e['km'] - d['km'], 2)
    if abs(dk) > 0.5 or e['viajes'] != d['viajes']:
        difs.append((ruc, e['empresa'], e['viajes'], d['viajes'], e['km'], d['km'], dk))
print(f"Empresas con diferencia: {len(difs)} de {len(excel_agg)}")
for r in difs:
    print(" ", r)

print("\n=== 2) Periodo 2 (10-jul, ya cargado por _recalc) via VISTA: total antes vs ahora ===")
cur.execute("""
    SELECT COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO = TO_DATE('2026-07-10','YYYY-MM-DD')
""")
print("  Via vista (rama 2, nueva):", cur.fetchone())

cur.execute("""
    SELECT COUNT(*), SUM(
        CASE WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
             ELSE s.KM_COMERCIALES END)
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    WHERE s.FECHA_SERVICIO = TO_DATE('2026-07-10','YYYY-MM-DD')
      AND NVL(s.TRAMAS_TOTAL,0) > 0
      AND EXISTS (
        SELECT 1 FROM VEHICULOS.PLACAS_OPERATIVAS@DBL_ORCLATU po
        WHERE po.PLACA = s.PLACA AND po.FECHA_OPERATIVA = s.FECHA_SERVICIO
      )
""")
print("  Recalculado manual (misma logica de la rama 2, referencia independiente):", cur.fetchone())

print("\n=== 3) Total filas en la vista para todo el rango cargado ===")
cur.execute("SELECT MIN(FECHA_SERVICIO), MAX(FECHA_SERVICIO), COUNT(*) FROM V_SICM_KM_SERVICIO_RECALC")
print(" ", cur.fetchone())

cur.close(); con.close()
