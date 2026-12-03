import openpyxl
import oracledb
import os
from collections import defaultdict

RUC = '20143236197'
EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'

wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_placas_fechas = defaultdict(int)
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None or str(ruc).strip() != RUC:
        continue
    placa = str(row[1]).strip().upper().replace('-', '')
    fecha = str(row[6]).strip()  # F.INICIO dd/mm/yyyy
    excel_placas_fechas[(placa, fecha)] += 1

print(f"Excel filas por (placa,fecha): {len(excel_placas_fechas)} combinaciones, {sum(excel_placas_fechas.values())} filas")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.execute("""
    SELECT PLACA, FECHA_SERVICIO, COUNT(*) VIAJES
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE RUC_EMPRESA = :ruc
      AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY PLACA, FECHA_SERVICIO
""", ruc=RUC)
db_placas_fechas = {}
for placa, fecha, viajes in cur.fetchall():
    p = str(placa).strip().upper().replace('-', '')
    f = fecha.strftime('%d/%m/%Y')
    db_placas_fechas[(p, f)] = viajes

print(f"BD filas por (placa,fecha): {len(db_placas_fechas)} combinaciones, {sum(db_placas_fechas.values())} viajes")

# Combos que estan en BD pero no en Excel, o con distinto conteo
solo_bd = []
for k, v in db_placas_fechas.items():
    ev = excel_placas_fechas.get(k, 0)
    if v != ev:
        solo_bd.append((k[0], k[1], ev, v, v - ev))

solo_bd.sort(key=lambda x: -x[4])
print(f"\nCombinaciones placa+fecha con diferencia: {len(solo_bd)}")
for x in solo_bd[:20]:
    print(f"  PLACA={x[0]} FECHA={x[1]} excel={x[2]} bd={x[3]} dif={x[4]}")

# Contar cuantas fechas distintas tienen diferencia, y ver si hay un patron de fecha
fechas_con_dif = defaultdict(int)
for x in solo_bd:
    fechas_con_dif[x[1]] += x[4]
print("\nDiferencia de viajes por fecha (top 10):")
for f, d in sorted(fechas_con_dif.items(), key=lambda x: -x[1])[:10]:
    print(f"  {f}: {d}")

cur.close(); con.close()
