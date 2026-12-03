"""
Vehiculos unicos (placas) que transmitieron GPS por dia y por hora, julio 2026 (PROD).
Fuente: SICM_VEHICULO_TRANSMISIONES (WHERE FECHA_TRACK_DIA BETWEEN 01-jul y 31-jul), agrupado
por TRUNC(FECHA_HORA_TRACK) + HH24, COUNT(DISTINCT PLACA). Solo lectura.
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_vehiculos_hora_julio.csv'
DEST = '_dbtool/VEHICULOS_UNICOS_POR_HORA_JULIO_2026.xlsx'

df = pd.read_csv(SRC, parse_dates=['DIA'])
df['DIA'] = df['DIA'].dt.date
df['HORA'] = df['HORA'].astype(str).str.zfill(2)
df['VEHICULOS'] = df['VEHICULOS'].astype(int)

# ---------- Matriz dia x hora ----------
matriz = df.pivot(index='DIA', columns='HORA', values='VEHICULOS').fillna(0).astype(int)
horas_orden = [f'{h:02d}' for h in range(24)]
matriz = matriz[[h for h in horas_orden if h in matriz.columns]]
matriz = matriz.sort_index()
matriz_out = matriz.reset_index()
matriz_out.columns = ['DIA'] + list(matriz.columns)

# ---------- Resumen: hora pico por dia ----------
resumen = df.loc[df.groupby('DIA')['VEHICULOS'].idxmax()][['DIA', 'HORA', 'VEHICULOS']]
resumen = resumen.rename(columns={'HORA': 'HORA_PICO', 'VEHICULOS': 'VEHICULOS_EN_HORA_PICO'})
totales_dia = df.groupby('DIA').agg(
    VEHICULOS_MAX_SIMULTANEO_EN_UNA_HORA=('VEHICULOS', 'max'),
    PROMEDIO_VEHICULOS_POR_HORA=('VEHICULOS', 'mean'),
).reset_index()
resumen = resumen.merge(totales_dia[['DIA', 'PROMEDIO_VEHICULOS_POR_HORA']], on='DIA')
resumen['PROMEDIO_VEHICULOS_POR_HORA'] = resumen['PROMEDIO_VEHICULOS_POR_HORA'].round(0).astype(int)
resumen = resumen.sort_values('DIA')

# ---------- Top 10 combinaciones dia+hora con mas vehiculos (para ver el pico absoluto del mes) ----------
top10 = df.sort_values('VEHICULOS', ascending=False).head(10)[['DIA', 'HORA', 'VEHICULOS']]

leeme = pd.DataFrame({'HOJA': ['RESUMEN_PICO_POR_DIA', 'MATRIZ_DIA_HORA', 'TOP10_PICOS_MES'],
    'DESCRIPCION': [
    'Por cada dia de julio: la hora con mas vehiculos distintos transmitiendo (pico), cuantos vehiculos fueron, y el promedio de vehiculos/hora ese dia.',
    'Matriz completa: filas = dias de julio, columnas = las 24 horas (00-23), valores = cantidad de placas distintas que transmitieron en esa hora de ese dia.',
    'Las 10 combinaciones dia+hora con mas vehiculos unicos transmitiendo simultaneamente en todo julio.',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_PICO_POR_DIA')
    matriz_out.to_excel(xw, index=False, sheet_name='MATRIZ_DIA_HORA')
    top10.to_excel(xw, index=False, sheet_name='TOP10_PICOS_MES')

import openpyxl
wb = openpyxl.load_workbook(DEST)

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['RESUMEN_PICO_POR_DIA'], *resumen.shape, 'TBL_RESUMEN')
add_table(wb['TOP10_PICOS_MES'], *top10.shape, 'TBL_TOP10')

for sheet in ['RESUMEN_PICO_POR_DIA', 'TOP10_PICOS_MES', 'MATRIZ_DIA_HORA']:
    ws = wb[sheet]
    for col_i in range(1, ws.max_column + 1):
        ws.cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
        ws.cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

# Heatmap de color en la matriz (verde=bajo, amarillo=medio, rojo=alto)
ws = wb['MATRIZ_DIA_HORA']
last_col = get_column_letter(matriz_out.shape[1])
rng = f'B2:{last_col}{matriz_out.shape[0] + 1}'
rule = ColorScaleRule(
    start_type='min', start_color='63BE7B',
    mid_type='percentile', mid_value=50, mid_color='FFEB84',
    end_type='max', end_color='F8696B')
ws.conditional_formatting.add(rng, rule)
ws.freeze_panes = 'B2'

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print('Top 10 picos absolutos del mes:')
print(top10.to_string(index=False))
