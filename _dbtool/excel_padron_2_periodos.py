"""
Genera un Excel con 2 pestanas, listando combinaciones distintas de
RUC EMPRESA + RAZON SOCIAL + RUTA + PLACA que aparecen en V_SICM_KM_SERVICIO_RECALC
(la vista ya con el UNION ALL de los 2 periodos):
  - Pestana 1: Periodo 1 (03-jun al 02-jul-2026), leido de la rama congelada.
  - Pestana 2: 03-jun-2026 hasta la ultima fecha procesada actualmente (max(FECHA_SERVICIO)
    en la vista), combinando ambos periodos.
"""
import oracledb
import os
import openpyxl
from datetime import datetime
from openpyxl.styles import Font

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

cur.execute("SELECT MAX(FECHA_SERVICIO) FROM V_SICM_KM_SERVICIO_RECALC")
fecha_max = cur.fetchone()[0]
print(f"Fecha maxima procesada actualmente en la vista: {fecha_max}")

def obtener_padron(fecha_ini, fecha_fin):
    cur.execute("""
        SELECT DISTINCT v.RUC_EMPRESA, te.RAZON_SOCIAL, v.CODIGO_RUTA, v.PLACA
        FROM V_SICM_KM_SERVICIO_RECALC v
        LEFT JOIN TM_EMPRESA@DBL_ORCLATU te ON te.RUC = v.RUC_EMPRESA
        WHERE v.FECHA_SERVICIO BETWEEN :fi AND :ff
        ORDER BY v.RUC_EMPRESA, v.CODIGO_RUTA, v.PLACA
    """, fi=fecha_ini, ff=fecha_fin)
    return cur.fetchall()

FECHA_INICIO_GLOBAL = datetime(2026, 6, 3)

print("Consultando Periodo 1 (03-jun al 02-jul-2026)...")
p1 = obtener_padron(FECHA_INICIO_GLOBAL, datetime(2026, 7, 2))
print(f"  {len(p1)} combinaciones RUC+RUTA+PLACA")

print(f"Consultando 03-jun-2026 al {fecha_max.date()} (todo lo procesado a la fecha)...")
p2 = obtener_padron(FECHA_INICIO_GLOBAL, fecha_max)
print(f"  {len(p2)} combinaciones RUC+RUTA+PLACA")

wb = openpyxl.Workbook()

def llenar_hoja(ws, titulo, datos):
    ws.title = titulo
    ws.append(['N', 'RUC EMPRESA', 'RAZON SOCIAL EMP TRANSPORTE', 'RUTA', 'PLACA'])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for i, (ruc, razon, ruta, placa) in enumerate(datos, start=1):
        ws.append([i, ruc, razon, ruta, placa])
    for col in ws.columns:
        maxlen = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(maxlen + 2, 55)

ws1 = wb.active
llenar_hoja(ws1, 'Periodo 1 (03jun-02jul)', p1)

ws2 = wb.create_sheet()
llenar_hoja(ws2, f'03jun a {fecha_max.strftime("%d%b")}', p2)

out_path = r'_recalc\EXCEL_OBSERVADO\PADRON_RUC_RUTA_PLACA_2_PERIODOS.xlsx'
wb.save(out_path)
print(f"\nGuardado en: {out_path}")

cur.close(); con.close()
