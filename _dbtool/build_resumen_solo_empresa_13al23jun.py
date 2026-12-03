import re
import pandas as pd
from openpyxl.styles import PatternFill, Font

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip():
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')] if ' | ' in hdr else [hdr.strip()]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if lines[k].strip():
                    rows.append([c.strip() for c in lines[k].split(' | ')] if ' | ' in lines[k] else [lines[k].strip()])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/casos_1despacho_multiviaje_13al23jun.out')
detalle = b[3]

FACTOR = {'MINIBUS': 0.4, 'MICROBUS': 0.3, 'OMNIBUS': 0.5}
detalle = detalle.copy()
detalle['MONTO_PERDIDO_SOLES'] = (detalle['KM_PERDIDO'] * detalle['CARROCERIA_SUBSIDIO'].map(FACTOR)).round(2)

por_empresa = detalle.groupby(['RUC_EMPRESA', 'OPERADOR']).agg(
    RUTAS_AFECTADAS=('CODIGO_RUTA', 'nunique'),
    KM_PERDIDO_TOTAL=('KM_PERDIDO', 'sum'),
    MONTO_PERDIDO_SOLES=('MONTO_PERDIDO_SOLES', 'sum'),
).reset_index()
por_empresa['KM_PERDIDO_TOTAL'] = por_empresa['KM_PERDIDO_TOTAL'].round(2)
por_empresa['MONTO_PERDIDO_SOLES'] = por_empresa['MONTO_PERDIDO_SOLES'].round(2)
por_empresa = por_empresa.rename(columns={'RUC_EMPRESA': 'RUC', 'OPERADOR': 'EMPRESA'})
por_empresa = por_empresa.sort_values('MONTO_PERDIDO_SOLES', ascending=False)

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/DESPACHO_MULTIVIAJE_POR_RANGO_13jun_23jun_CON_MONTO.xlsx'
sheet_name = 'RESUMEN_SOLO_EMPRESA_13al23jun'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a') as xw:
    por_empresa.to_excel(xw, index=False, sheet_name=sheet_name)

import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb[sheet_name]
yellow = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')
orange = PatternFill(start_color='FFC000', end_color='FFC000', fill_type='solid')
bold = Font(bold=True)
col_km = list(por_empresa.columns).index('KM_PERDIDO_TOTAL') + 1
col_soles = list(por_empresa.columns).index('MONTO_PERDIDO_SOLES') + 1
for row in range(2, ws.max_row + 1):
    c1 = ws.cell(row=row, column=col_km); c1.fill = yellow; c1.font = bold
    c2 = ws.cell(row=row, column=col_soles); c2.fill = orange; c2.font = bold
for col in range(1, ws.max_column + 1):
    ws.cell(row=1, column=col).font = Font(bold=True, color='FFFFFF')
    ws.cell(row=1, column=col).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
wb.save(dest)

print('agregado a', dest, 'hoja', sheet_name)
print('Empresas:', len(por_empresa))
print('\nTop 10:')
print(por_empresa.head(10).to_string(index=False))
print('\nTotal KM perdido:', round(por_empresa['KM_PERDIDO_TOTAL'].sum(), 2), '| Total S/. perdido:', round(por_empresa['MONTO_PERDIDO_SOLES'].sum(), 2))
