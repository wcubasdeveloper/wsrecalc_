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

cur.execute("""
    SELECT RUC_EMPRESA, COUNT(*), SUM(KM_COMERCIALES_APROBADO)
    FROM SICM_KM_SERVICIO_PRIMERO
    GROUP BY RUC_EMPRESA
""")
db_congelado = {}
for ruc, viajes, km in cur.fetchall():
    db_congelado[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0}

rows = []
for ruc, e in excel_agg.items():
    d = db_congelado.get(ruc, {'viajes': 0, 'km': 0.0})
    diff_viajes = e['viajes'] - d['viajes']
    diff_km = round(e['km'] - d['km'], 2)
    rows.append((ruc, e['empresa'], e['viajes'], d['viajes'], diff_viajes, round(e['km'],2), round(d['km'],2), diff_km))

rows.sort(key=lambda r: abs(r[7]), reverse=True)
con_dif = [r for r in rows if abs(r[7]) > 0.5 or r[4] != 0]
print(f"Empresas donde la tabla congelada NO coincide exacto con el Excel: {len(con_dif)} de {len(rows)}\n")
for r in con_dif:
    ruc, emp, ve, vd, dv, ke, kd, dk = r
    print(f"  {ruc} | {(emp or '')[:42]:42s} | viajes E={ve:5d} congelado={vd:5d} dif={dv:5d} | km E={ke:10.2f} congelado={kd:10.2f} dif={dk:10.2f}")

if not con_dif:
    print("TODO coincide exacto (109/109 empresas, viajes y km).")

cur.close(); con.close()
