"""
De las 10 empresas de subsidio (PROD), solo los dias del rango 13-jun al 02-jul-2026
donde el KM aprobado total del dia fue EXACTAMENTE 0 (sin ninguna transmision/servicio
registrado ese dia). Fuente: SICM_KM_SERVICIO_PRIMERO (NRO_COPIA=1), reutiliza el export
ya hecho (_tmp_detalle_10empresas_13jun_02jul.csv), no vuelve a golpear PROD.
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_detalle_10empresas_13jun_02jul.csv'
NOMBRES = '_dbtool/_tmp_nombres_empresa.csv'
DEST = '_dbtool/DIAS_CERO_KM_10EMPRESAS_13jun_02jul.xlsx'

df = pd.read_csv(SRC, parse_dates=['FECHA_SERVICIO'])
df['RUC_EMPRESA'] = df['RUC_EMPRESA'].astype(str)
df['KM'] = pd.to_numeric(df['KM'], errors='coerce').fillna(0)

nombres = {}
with open(NOMBRES, encoding='utf-8') as f:
    for line in f:
        ruc, nom = line.rstrip('\n').split(',', 1)
        nombres[ruc] = nom

por_dia = df.groupby(['RUC_EMPRESA', 'FECHA_SERVICIO'])['KM'].sum().reset_index()

rango = pd.date_range('2026-06-13', '2026-07-02', freq='D')
rucs = list(nombres.keys())
completo = pd.MultiIndex.from_product([rucs, rango], names=['RUC_EMPRESA', 'FECHA_SERVICIO']).to_frame(index=False)
completo = completo.merge(por_dia, on=['RUC_EMPRESA', 'FECHA_SERVICIO'], how='left')
completo['KM'] = completo['KM'].fillna(0)
completo['EMPRESA'] = completo['RUC_EMPRESA'].map(nombres)

detalle = completo[completo['KM'] == 0][['RUC_EMPRESA', 'EMPRESA', 'FECHA_SERVICIO']].copy()
detalle['DIA_SEMANA'] = detalle['FECHA_SERVICIO'].dt.day_name()
detalle = detalle.sort_values(['RUC_EMPRESA', 'FECHA_SERVICIO'])

resumen = detalle.groupby(['RUC_EMPRESA', 'EMPRESA']).agg(
    DIAS_CON_0_KM=('FECHA_SERVICIO', 'count'),
    PRIMER_DIA=('FECHA_SERVICIO', 'min'),
    ULTIMO_DIA=('FECHA_SERVICIO', 'max'),
).reset_index().sort_values('DIAS_CON_0_KM', ascending=False)

# Empresas que NO tuvieron ningun dia en 0 (para dejar constancia explicita)
sin_ceros = [r for r in rucs if r not in detalle['RUC_EMPRESA'].unique()]
sin_ceros_df = pd.DataFrame({'RUC_EMPRESA': sin_ceros, 'EMPRESA': [nombres[r] for r in sin_ceros],
                              'OBSERVACION': ['Sin ningun dia en 0 km en el rango 13-jun al 02-jul'] * len(sin_ceros)})

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'DETALLE_DIAS_CERO', 'EMPRESAS_SIN_DIAS_CERO'],
    'DESCRIPCION': [
    'Por empresa: cuantos dias del rango 13-jun al 02-jul-2026 tuvieron KM aprobado TOTAL = 0 (ningun servicio/transmision ese dia).',
    'Detalle fila por fila de cada dia con 0 km, por empresa.',
    'De las 10 empresas analizadas, las que NO tuvieron ningun dia en 0 km en este rango (para que quede explicito que no aplica).',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    detalle.to_excel(xw, index=False, sheet_name='DETALLE_DIAS_CERO')
    sin_ceros_df.to_excel(xw, index=False, sheet_name='EMPRESAS_SIN_DIAS_CERO')

import openpyxl
wb = openpyxl.load_workbook(DEST)

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['RESUMEN'], *resumen.shape, 'TBL_RESUMEN')
add_table(wb['DETALLE_DIAS_CERO'], *detalle.shape, 'TBL_DETALLE')
add_table(wb['EMPRESAS_SIN_DIAS_CERO'], *sin_ceros_df.shape, 'TBL_SINCEROS')

for sheet in ['RESUMEN', 'DETALLE_DIAS_CERO', 'EMPRESAS_SIN_DIAS_CERO']:
    ws = wb[sheet]
    for col_i in range(1, ws.max_column + 1):
        ws.cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
        ws.cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

rojo = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
ws = wb['DETALLE_DIAS_CERO']
for row in range(2, ws.max_row + 1):
    ws.cell(row=row, column=3).fill = rojo

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print('Empresas SIN dias en 0 km:', len(sin_ceros_df))
for _, r in sin_ceros_df.iterrows():
    print(' -', r['RUC_EMPRESA'], r['EMPRESA'])
