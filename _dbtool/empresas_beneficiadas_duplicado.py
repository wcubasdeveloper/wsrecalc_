"""
Cuantifica cuanto KM de mas le toco a cada empresa por el error de duplicacion en
PLACAS_OPERATIVAS (join sin dedup en V_SICM_KM_SERVICIO_RECALC), comparando el
Excel oficial ya enviado vs el KM real (deduplicado) segun FLAG_PROGRAMADO.
"""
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

# KM real (deduplicado) segun FLAG_PROGRAMADO=1, mismo tope de largo de ruta + 2km
cur.execute("""
    SELECT s.RUC_EMPRESA,
           COUNT(*) VIAJES,
           SUM(CASE
                 WHEN s.KM_COMERCIALES > NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                 THEN NVL((CASE s.SENTIDO WHEN 'I' THEN ter.LONGITUD_IDA WHEN 'V' THEN ter.LONGITUD_VUELTA ELSE 0 END),0) + 2
                 ELSE s.KM_COMERCIALES
               END) KM_REAL
    FROM SICM_KM_SERVICIO_RECALC s
    JOIN TR_EMPRESA_RUTA@DBL_ORCLATU ter ON ter.CODIGO_RUTA = s.CODIGO_RUTA
    WHERE s.FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND s.FLAG_PROGRAMADO = 1
    GROUP BY s.RUC_EMPRESA
""")
db_real = {}
for ruc, viajes, km in cur.fetchall():
    db_real[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0}

print(f"{'RUC':13s} {'Empresa':45s} {'KM Excel (pagado)':>18s} {'KM real':>14s} {'KM de mas':>12s} {'% exceso':>9s}")
total_excel = total_real = total_extra = 0
rows = []
for ruc, e in excel_agg.items():
    d = db_real.get(ruc, {'viajes': 0, 'km': 0.0})
    extra = round(e['km'] - d['km'], 2)
    rows.append((ruc, e['empresa'], e['km'], d['km'], extra))

rows.sort(key=lambda r: r[4], reverse=True)
for ruc, emp, ek, dk, extra in rows:
    if extra > 0.5:
        pct = (extra / dk * 100) if dk else 0
        print(f"{ruc:13s} {(emp or '')[:45]:45s} {ek:18,.2f} {dk:14,.2f} {extra:12,.2f} {pct:8.2f}%")
        total_excel += ek; total_real += dk; total_extra += extra

print(f"\nTOTAL KM de mas (pagado de mas segun Excel vs real): {total_extra:,.2f} km")

cur.close(); con.close()
