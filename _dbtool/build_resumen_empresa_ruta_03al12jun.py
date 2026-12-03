import re
import sys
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

b = parse_blocks('_dbtool/resumen_empresa_ruta_03al12jun.out')
det = b[0]

# Totales y lista de rutas por empresa (como en formato_resumen.png: "RUTAS: 1253, 1254" y "KM PERDIDA TOTAL")
por_empresa = det.groupby(['RUC_EMPRESA', 'OPERADOR']).agg(
    RUTAS_AFECTADAS=('CODIGO_RUTA', lambda s: ', '.join(sorted(s.astype(str)))),
    NRO_RUTAS=('CODIGO_RUTA', 'nunique'),
    KM_PERDIDA_TOTAL_EMPRESA=('KM_PERDIDA_RUTA', 'sum'),
).reset_index()
por_empresa['KM_PERDIDA_TOTAL_EMPRESA'] = por_empresa['KM_PERDIDA_TOTAL_EMPRESA'].round(2)

# Una fila por ruta, con las columnas de empresa repetidas (igual info que las tarjetas de la imagen, en formato tabla)
out = det.merge(por_empresa[['RUC_EMPRESA', 'RUTAS_AFECTADAS', 'NRO_RUTAS', 'KM_PERDIDA_TOTAL_EMPRESA']], on='RUC_EMPRESA', how='left')
out = out[['RUC_EMPRESA', 'OPERADOR', 'RUTAS_AFECTADAS', 'NRO_RUTAS', 'KM_PERDIDA_TOTAL_EMPRESA',
           'CODIGO_RUTA', 'SERVICIOS_AFECTADOS', 'PLACAS_AFECTADAS', 'KM_REAL_RUTA', 'KM_APROBADO_RUTA', 'KM_PERDIDA_RUTA']]
out = out.rename(columns={'RUC_EMPRESA': 'RUC', 'OPERADOR': 'EMPRESA', 'CODIGO_RUTA': 'RUTA'})
out = out.sort_values(['KM_PERDIDA_TOTAL_EMPRESA', 'RUC', 'KM_PERDIDA_RUTA'], ascending=[False, True, False])

dest = sys.argv[1] if len(sys.argv) > 1 else 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/DESPACHO_MULTIVIAJE_POR_RANGO.xlsx'
sheet_name = 'RESUMEN_EMP_RUTA_03al12jun'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a') as xw:
    out.to_excel(xw, index=False, sheet_name=sheet_name)

# Formato: resaltar en amarillo la columna KM_PERDIDA_TOTAL_EMPRESA, igual estilo que formato_resumen.png
import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb[sheet_name]
yellow = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')
bold = Font(bold=True)
col_idx = list(out.columns).index('KM_PERDIDA_TOTAL_EMPRESA') + 1
for row in range(2, ws.max_row + 1):
    cell = ws.cell(row=row, column=col_idx)
    cell.fill = yellow
    cell.font = bold
for col in range(1, ws.max_column + 1):
    ws.cell(row=1, column=col).font = Font(bold=True, color='FFFFFF')
    ws.cell(row=1, column=col).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
wb.save(dest)

print('agregado a', dest, 'hoja', sheet_name)
print('Empresas afectadas (03-12 jun):', por_empresa.shape[0], '| Filas ruta:', len(out))
print('\nTop 8 empresas por KM perdido total:')
print(por_empresa.sort_values('KM_PERDIDA_TOTAL_EMPRESA', ascending=False)[['RUC_EMPRESA','OPERADOR','RUTAS_AFECTADAS','KM_PERDIDA_TOTAL_EMPRESA']].head(8).to_string(index=False))
