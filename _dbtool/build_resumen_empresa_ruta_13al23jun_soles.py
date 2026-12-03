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

# Reutiliza el detalle ya consultado (mismo periodo 03-12 jun), no vuelve a golpear PROD
b = parse_blocks('_dbtool/casos_1despacho_multiviaje_13al23jun.out')
detalle = b[3]

FACTOR = {'MINIBUS': 0.4, 'MICROBUS': 0.3, 'OMNIBUS': 0.5}
detalle = detalle.copy()
detalle['FACTOR_SOLES_KM'] = detalle['CARROCERIA_SUBSIDIO'].map(FACTOR)
detalle['MONTO_PERDIDO_SOLES'] = (detalle['KM_PERDIDO'] * detalle['FACTOR_SOLES_KM']).round(2)

# Agregado por empresa+ruta (una fila por ruta)
por_ruta = detalle.groupby(['RUC_EMPRESA', 'OPERADOR', 'CODIGO_RUTA']).agg(
    SERVICIOS_AFECTADOS=('PLACA', 'size'),
    PLACAS_AFECTADAS=('PLACA', 'nunique'),
    KM_REAL_RUTA=('KM_COMERCIALES_REAL', 'sum'),
    KM_APROBADO_RUTA=('KM_APROBADO', 'sum'),
    KM_PERDIDA_RUTA=('KM_PERDIDO', 'sum'),
    MONTO_PERDIDO_RUTA=('MONTO_PERDIDO_SOLES', 'sum'),
).reset_index()
for c in ['KM_REAL_RUTA', 'KM_APROBADO_RUTA', 'KM_PERDIDA_RUTA', 'MONTO_PERDIDO_RUTA']:
    por_ruta[c] = por_ruta[c].round(2)

# Totales y lista de rutas por empresa (igual formato que la tarjeta de formato_resumen.png, + columna de soles)
por_empresa = detalle.groupby(['RUC_EMPRESA', 'OPERADOR']).agg(
    RUTAS_AFECTADAS=('CODIGO_RUTA', lambda s: ', '.join(sorted(s.astype(str).unique()))),
    NRO_RUTAS=('CODIGO_RUTA', 'nunique'),
    KM_PERDIDA_TOTAL_EMPRESA=('KM_PERDIDO', 'sum'),
    MONTO_PERDIDO_TOTAL_EMPRESA=('MONTO_PERDIDO_SOLES', 'sum'),
).reset_index()
por_empresa['KM_PERDIDA_TOTAL_EMPRESA'] = por_empresa['KM_PERDIDA_TOTAL_EMPRESA'].round(2)
por_empresa['MONTO_PERDIDO_TOTAL_EMPRESA'] = por_empresa['MONTO_PERDIDO_TOTAL_EMPRESA'].round(2)

out = por_ruta.merge(
    por_empresa[['RUC_EMPRESA', 'RUTAS_AFECTADAS', 'NRO_RUTAS', 'KM_PERDIDA_TOTAL_EMPRESA', 'MONTO_PERDIDO_TOTAL_EMPRESA']],
    on='RUC_EMPRESA', how='left')
out = out[['RUC_EMPRESA', 'OPERADOR', 'RUTAS_AFECTADAS', 'NRO_RUTAS', 'KM_PERDIDA_TOTAL_EMPRESA', 'MONTO_PERDIDO_TOTAL_EMPRESA',
           'CODIGO_RUTA', 'SERVICIOS_AFECTADOS', 'PLACAS_AFECTADAS', 'KM_REAL_RUTA', 'KM_APROBADO_RUTA', 'KM_PERDIDA_RUTA', 'MONTO_PERDIDO_RUTA']]
out = out.rename(columns={'RUC_EMPRESA': 'RUC', 'OPERADOR': 'EMPRESA', 'CODIGO_RUTA': 'RUTA'})
out = out.sort_values(['MONTO_PERDIDO_TOTAL_EMPRESA', 'RUC', 'MONTO_PERDIDO_RUTA'], ascending=[False, True, False])

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/DESPACHO_MULTIVIAJE_POR_RANGO_13jun_23jun_CON_MONTO.xlsx'
sheet_name = 'RESUMEN_EMP_RUTA_13al23jun'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a') as xw:
    out.to_excel(xw, index=False, sheet_name=sheet_name)

import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb[sheet_name]
yellow = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')
orange = PatternFill(start_color='FFC000', end_color='FFC000', fill_type='solid')
bold = Font(bold=True)
col_km = list(out.columns).index('KM_PERDIDA_TOTAL_EMPRESA') + 1
col_soles = list(out.columns).index('MONTO_PERDIDO_TOTAL_EMPRESA') + 1
for row in range(2, ws.max_row + 1):
    c1 = ws.cell(row=row, column=col_km); c1.fill = yellow; c1.font = bold
    c2 = ws.cell(row=row, column=col_soles); c2.fill = orange; c2.font = bold
for col in range(1, ws.max_column + 1):
    ws.cell(row=1, column=col).font = Font(bold=True, color='FFFFFF')
    ws.cell(row=1, column=col).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
wb.save(dest)

print('agregado a', dest, 'hoja', sheet_name)
print('Empresas afectadas (03-12 jun):', por_empresa.shape[0], '| Filas ruta:', len(out))
print('\nTop 8 empresas por MONTO PERDIDO (S/.):')
print(por_empresa.sort_values('MONTO_PERDIDO_TOTAL_EMPRESA', ascending=False)[['RUC_EMPRESA','OPERADOR','RUTAS_AFECTADAS','KM_PERDIDA_TOTAL_EMPRESA','MONTO_PERDIDO_TOTAL_EMPRESA']].head(8).to_string(index=False))
print('\nTotal monto perdido (todas las empresas):', round(por_empresa['MONTO_PERDIDO_TOTAL_EMPRESA'].sum(), 2))
