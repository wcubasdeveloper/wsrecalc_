import openpyxl
import oracledb
import os
from collections import defaultdict
import openpyxl as oxl
from openpyxl.styles import Font, PatternFill, Alignment

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'

# ---- 1) Leer Excel y agrupar por RUC ----
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']

excel_agg = defaultdict(lambda: {'empresa': None, 'viajes': 0, 'km': 0.0, 'placas': set()})
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc = row[3]
    if ruc is None:
        continue
    ruc = str(ruc).strip()
    # KM.SUBSIDIO (indice 14) es el KM con tope de largo de ruta + 2km -- comparable a
    # KM_COMERCIALES_APROBADO de la vista. KM.RECORRIDO (indice 12) es el crudo sin tope, NO comparable.
    placa, empresa, km_subsidio = row[1], row[4], row[14]
    a = excel_agg[ruc]
    a['empresa'] = empresa
    a['viajes'] += 1
    a['km'] += float(km_subsidio) if km_subsidio is not None else 0.0
    a['placas'].add(str(placa).strip().upper().replace('-', '') if placa else None)

print(f"Excel: {len(excel_agg)} RUC distintos, {sum(v['viajes'] for v in excel_agg.values())} filas")

# ---- 2) Consultar BD agrupado por RUC ----
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']
pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]

con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
cur.execute("""
    SELECT RUC_EMPRESA, COUNT(*) VIAJES, SUM(KM_COMERCIALES_APROBADO) KM, COUNT(DISTINCT PLACA) PLACAS
    FROM V_SICM_KM_SERVICIO_RECALC
    WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-03','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
    GROUP BY RUC_EMPRESA
""")
db_agg = {}
for ruc, viajes, km, placas in cur.fetchall():
    db_agg[str(ruc).strip()] = {'viajes': viajes, 'km': float(km) if km else 0.0, 'placas': placas}

print(f"BD: {len(db_agg)} RUC distintos")

cur.close()
con.close()

# ---- 3) Combinar y calcular diferencias ----
# Solo RUC que SI aparecen en el Excel (el Excel es una muestra/revision, no el universo completo de la BD;
# comparar contra RUC que la BD tiene pero el Excel nunca menciono no es una "diferencia", es fuera de alcance).
all_rucs = set(excel_agg.keys())
rows = []
for ruc in all_rucs:
    e = excel_agg.get(ruc, {'empresa': None, 'viajes': 0, 'km': 0.0, 'placas': set()})
    d = db_agg.get(ruc, {'viajes': 0, 'km': 0.0, 'placas': 0})
    diff_viajes = e['viajes'] - d['viajes']
    diff_km = round(e['km'] - d['km'], 2)
    rows.append({
        'ruc': ruc,
        'empresa': e['empresa'] or '(no aparece en Excel)',
        'viajes_excel': e['viajes'],
        'viajes_bd': d['viajes'],
        'diff_viajes': diff_viajes,
        'km_excel': round(e['km'], 2),
        'km_bd': round(d['km'], 2),
        'diff_km': diff_km,
        'placas_excel': len(e['placas']),
        'placas_bd': d['placas'],
    })

# Ordenar por diferencia absoluta de KM descendente
rows.sort(key=lambda r: abs(r['diff_km']), reverse=True)

con_diferencia = [r for r in rows if abs(r['diff_km']) > 0.01 or r['diff_viajes'] != 0]
print(f"\nEmpresas CON diferencia (viajes o KM): {len(con_diferencia)} de {len(rows)}")
print(f"Empresas SIN diferencia: {len(rows) - len(con_diferencia)}")

# ---- 4) Generar Excel ----
out = oxl.Workbook()
wsr = out.active
wsr.title = "Comparacion RUC"
headers = ["RUC", "EMPRESA", "VIAJES_EXCEL", "VIAJES_BD", "DIF_VIAJES", "KM_EXCEL", "KM_BD", "DIF_KM", "PLACAS_EXCEL", "PLACAS_BD"]
wsr.append(headers)
for c in range(1, len(headers) + 1):
    cell = wsr.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="305496", end_color="305496", fill_type="solid")
    cell.alignment = Alignment(horizontal="center", vertical="center")

green = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
red = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")

for i, r in enumerate(rows, start=2):
    wsr.cell(row=i, column=1, value=r['ruc'])
    wsr.cell(row=i, column=2, value=r['empresa'])
    wsr.cell(row=i, column=3, value=r['viajes_excel'])
    wsr.cell(row=i, column=4, value=r['viajes_bd'])
    dcell = wsr.cell(row=i, column=5, value=r['diff_viajes'])
    wsr.cell(row=i, column=6, value=r['km_excel'])
    wsr.cell(row=i, column=7, value=r['km_bd'])
    kcell = wsr.cell(row=i, column=8, value=r['diff_km'])
    wsr.cell(row=i, column=9, value=r['placas_excel'])
    wsr.cell(row=i, column=10, value=r['placas_bd'])
    if r['diff_viajes'] != 0:
        dcell.fill = red
    else:
        dcell.fill = green
    if abs(r['diff_km']) > 0.01:
        kcell.fill = red
    else:
        kcell.fill = green

for col, w in zip("ABCDEFGHIJ", [16, 55, 13, 11, 11, 13, 13, 13, 13, 11]):
    wsr.column_dimensions[col].width = w
wsr.freeze_panes = "A2"

out_path = r"D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\COMPARACION_EXCEL_VS_BD_POR_RUC.xlsx"
out.save(out_path)
print(f"\nOK: {out_path}")

print("\nTop 15 diferencias de KM:")
for r in rows[:15]:
    print(f"  {r['ruc']} | {r['empresa'][:45]:45s} | viajes E={r['viajes_excel']:5d} BD={r['viajes_bd']:5d} dif={r['diff_viajes']:4d} | km E={r['km_excel']:10.2f} BD={r['km_bd']:10.2f} dif={r['diff_km']:10.2f}")
