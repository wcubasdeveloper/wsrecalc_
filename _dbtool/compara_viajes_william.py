import openpyxl
import oracledb
import os
from datetime import datetime

RUC = '20126076101'
EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'

# ---- 1) Leer Excel ----
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']

excel_rows = []
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None or str(ruc).strip() != RUC:
        continue
    placa, f_ini, h_ini, f_fin, h_fin = row[1], row[6], row[7], row[8], row[9]
    excel_rows.append({
        'placa': str(placa).strip().upper().replace('-', ''),
        'f_ini': f_ini, 'h_ini': h_ini, 'f_fin': f_fin, 'h_fin': h_fin,
        'raw': row
    })

print(f"Excel: {len(excel_rows)} filas para RUC {RUC}")

def parse_dt(fecha_str, hora_str):
    # fecha 'dd/mm/yyyy', hora 'HH:MM:SS'
    try:
        d = datetime.strptime(str(fecha_str).strip(), '%d/%m/%Y')
        h, m, s = [int(x) for x in str(hora_str).strip().split(':')]
        return d.replace(hour=h, minute=m, second=s)
    except Exception:
        return None

for r in excel_rows:
    r['dt_ini'] = parse_dt(r['f_ini'], r['h_ini'])

# ---- 2) Leer BD ----
cs = os.environ['RECALC_CS_PROD']
# parse "User Id=...;Password=...;Data Source=(...)" into oracledb connect params
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']
pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]

con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.execute("""
    SELECT PLACA, HORA_INICIO, HORA_FIN, TSINITIALTRIP, KM_COMERCIALES_APROBADO
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE RUC_EMPRESA = :ruc
      AND FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
""", ruc=RUC)
db_rows = cur.fetchall()
print(f"BD: {len(db_rows)} filas para RUC {RUC}")

db_set = set()
db_list = []
for placa, hora_ini, hora_fin, tsinit, km in db_rows:
    p = str(placa).strip().upper().replace('-', '')
    db_set.add((p, hora_ini))
    db_list.append((p, hora_ini, hora_fin, tsinit, km))

# ---- 3) Comparar: para cada fila del Excel, buscar match por placa + hora_ini exacta ----
faltantes = []
for r in excel_rows:
    if r['dt_ini'] is None:
        faltantes.append(r)
        continue
    key = (r['placa'], r['dt_ini'])
    if key not in db_set:
        # intentar match con tolerancia de +/- 2 min por si hay diferencia de redondeo
        match = False
        for (p2, h2) in db_set:
            if p2 == r['placa'] and h2 is not None:
                delta = abs((h2 - r['dt_ini']).total_seconds())
                if delta <= 120:
                    match = True
                    break
        if not match:
            faltantes.append(r)

print(f"\nFaltantes (en Excel, sin match en BD): {len(faltantes)}")
for f in faltantes:
    print(f"  PLACA={f['placa']} F.INICIO={f['f_ini']} H.INICIO={f['h_ini']} F.FIN={f['f_fin']} H.FIN={f['h_fin']} KM.RECORRIDO={f['raw'][12]}")

cur.close()
con.close()
