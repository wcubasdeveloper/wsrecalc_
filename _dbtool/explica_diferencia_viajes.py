"""
Explica por que el total de viajes marcados en la BD (572,938 filas afectadas por
el UPDATE de FLAG_PROGRAMADO) no coincide exacto con el total de filas del Excel
(574,011). Compara, por combinacion (RUC, PLACA, FECHA), cuantos "viajes" tiene el
Excel vs cuantas filas (servicios) tiene SICM_KM_SERVICIO_RECALC para ese mismo
placa+dia, y desglosa donde esta la diferencia.
"""
import openpyxl
import oracledb
import os
from collections import defaultdict
from datetime import datetime, date


def parse_fecha(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    if not s:
        return None
    for fmt in ('%d/%m/%Y', '%d/%m/%Y %H:%M', '%d/%m/%Y %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']
excel_viajes = defaultdict(int)
excel_empresa = {}
total_rows = 0
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    placa, ruc, empresa, f_inicio = row[1], row[3], row[4], row[6]
    if ruc is None or placa is None or f_inicio is None:
        continue
    ruc = str(ruc).strip()
    p = str(placa).strip().upper().replace('-', '')
    fkey = parse_fecha(f_inicio)
    if fkey is None:
        continue
    key = (ruc, p, fkey)
    excel_viajes[key] += 1
    excel_empresa[ruc] = empresa
    total_rows += 1

print(f"Total filas Excel (con RUC+PLACA+FECHA validos): {total_rows}")
print(f"Combinaciones distintas (RUC,PLACA,FECHA): {len(excel_viajes)}")

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Contar filas de SICM_KM_SERVICIO_RECALC ahora marcadas (FLAG_PROGRAMADO=1), agrupado por RUC+PLACA+FECHA
cur.execute("""
    SELECT RUC_EMPRESA, PLACA, FECHA_SERVICIO, COUNT(*)
    FROM SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
      AND FLAG_PROGRAMADO = 1
    GROUP BY RUC_EMPRESA, PLACA, FECHA_SERVICIO
""")
db_viajes = {}
total_db = 0
for ruc, placa, fecha, n in cur.fetchall():
    p = str(placa).strip().upper().replace('-', '')
    fkey = fecha.date() if hasattr(fecha, 'date') else fecha
    db_viajes[(str(ruc).strip(), p, fkey)] = n
    total_db += n

print(f"Total filas BD marcadas (FLAG_PROGRAMADO=1): {total_db}")
print(f"Diferencia total (Excel - BD): {total_rows - total_db}\n")

# Desglose por empresa: suma de diferencias (excel_viajes - db_viajes) por combo, agrupado por RUC
por_ruc = defaultdict(lambda: {'excel': 0, 'bd': 0, 'combos_excel_mayor': 0, 'combos_bd_mayor': 0, 'combos_bd_cero': 0})
for key, ev in excel_viajes.items():
    ruc = key[0]
    dv = db_viajes.get(key, 0)
    por_ruc[ruc]['excel'] += ev
    por_ruc[ruc]['bd'] += dv
    if dv == 0:
        por_ruc[ruc]['combos_bd_cero'] += 1
    elif ev > dv:
        por_ruc[ruc]['combos_excel_mayor'] += 1
    elif dv > ev:
        por_ruc[ruc]['combos_bd_mayor'] += 1

rows = []
for ruc, v in por_ruc.items():
    diff = v['excel'] - v['bd']
    if diff != 0:
        rows.append((ruc, excel_empresa.get(ruc, ''), v['excel'], v['bd'], diff, v['combos_excel_mayor'], v['combos_bd_mayor'], v['combos_bd_cero']))

rows.sort(key=lambda r: abs(r[4]), reverse=True)
print(f"Empresas con diferencia de viajes (Excel vs filas BD marcadas): {len(rows)} de {len(por_ruc)}\n")
print(f"{'RUC':12s} {'Empresa':40s} {'ExcelV':>8s} {'BDmarc':>8s} {'Dif':>6s} {'#comboExcel>BD':>15s} {'#comboBD>Excel':>15s} {'#comboBDsinFila':>16s}")
for r in rows:
    ruc, emp, ev, dv, dif, ce, cb, c0 = r
    print(f"{ruc:12s} {(emp or '')[:40]:40s} {ev:8d} {dv:8d} {dif:6d} {ce:15d} {cb:15d} {c0:16d}")

cur.close(); con.close()
