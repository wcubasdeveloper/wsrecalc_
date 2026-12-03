import sys
sys.path.insert(0, '../_dbtool')
import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

df = pd.read_csv('lista_135_riesgosos.csv')
emp_block = parse_blocks('../_dbtool/obs_empresas_nombres.out')[0]
ruc_emp = dict(zip(emp_block['RUC_EMPRESA'].astype(str), emp_block['OPERADOR']))
df['EMPRESA'] = df['RUC_EMPRESA'].astype(str).map(ruc_emp)

# Grupos que se retienen para revision manual (salto extremo de casi nada a casi el tope, repetido)
RUTAS_RETENER = {('20138179363', '1493'), ('20503370574', '1260')}  # Proceres / Inversiones Polo
df['RUC_EMPRESA'] = df['RUC_EMPRESA'].astype(str)
df['RETENER_REVISION'] = df.apply(lambda r: (r['RUC_EMPRESA'], str(r['CODIGO_RUTA'])) in RUTAS_RETENER, axis=1)
# Caso unico Machu Pichu tambien se retiene (salto grande, 1 solo caso atipico)
df.loc[df['ID_OBSERVACION'] == df.loc[df['EMPRESA'].str.contains('MACHU PICHU', na=False), 'ID_OBSERVACION'].values[0] if df['EMPRESA'].str.contains('MACHU PICHU', na=False).any() else -1, 'RETENER_REVISION'] = True

a_aprobar = df[~df['RETENER_REVISION']].copy().sort_values('KM_AJUSTADO_SUGERIDO', ascending=False)
revisar = df[df['RETENER_REVISION']].copy().sort_values('KM_AJUSTADO_SUGERIDO', ascending=False)

cols_detalle = ['ID_OBSERVACION', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'PLACA', 'FECHA_SERVICIO',
                'KM_RUTA_SENTIDO', 'KM_APROBADO_ORIGINAL', 'KM_AJUSTADO_SUGERIDO', 'TOTAL_PROPUESTO',
                'EXCESO_SOBRE_RUTA', 'MOTIVO_RIESGO']
a_aprobar = a_aprobar[cols_detalle]
revisar = revisar[cols_detalle]

resumen_grupo = df.groupby(['EMPRESA', 'CODIGO_RUTA', 'RETENER_REVISION']).agg(
    CASOS=('ID_OBSERVACION', 'count'),
    KM_ADICIONAL_TOTAL=('KM_AJUSTADO_SUGERIDO', 'sum'),
    KM_ADICIONAL_PROM=('KM_AJUSTADO_SUGERIDO', 'mean'),
    KM_APROBADO_ORIG_PROM=('KM_APROBADO_ORIGINAL', 'mean'),
).reset_index().sort_values('KM_ADICIONAL_TOTAL', ascending=False)
for c in ['KM_ADICIONAL_TOTAL', 'KM_ADICIONAL_PROM', 'KM_APROBADO_ORIG_PROM']:
    resumen_grupo[c] = resumen_grupo[c].round(1)
resumen_grupo = resumen_grupo.rename(columns={'RETENER_REVISION': 'RETENIDO_PARA_REVISION'})

resumen = pd.DataFrame([
    {'INDICADOR': 'Total de observaciones evaluadas en este grupo (riesgosas, excluidas del lote automatico)', 'VALOR': len(df)},
    {'INDICADOR': 'A APROBAR ahora (patron de ajuste razonable, ya tenian buena parte del viaje reconocido)', 'VALOR': len(a_aprobar)},
    {'INDICADOR': 'KM adicional total de las que se aprueban ahora', 'VALOR': round(a_aprobar['KM_AJUSTADO_SUGERIDO'].sum(), 2)},
    {'INDICADOR': 'A REVISAR ANTES (salto extremo de casi 0 a casi el tope, repetido por empresa+ruta)', 'VALOR': len(revisar)},
    {'INDICADOR': 'KM adicional total de las que quedan pendientes de revision', 'VALOR': round(revisar['KM_AJUSTADO_SUGERIDO'].sum(), 2)},
])

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'RESUMEN_POR_GRUPO', 'A_APROBAR', 'A_REVISAR_ANTES'], 'DESCRIPCION': [
    'Indicadores generales de este sub-lote de 135 observaciones "riesgosas" (excluidas del lote automatico de 1933 ya aprobado).',
    'Agrupado por empresa+ruta: cantidad de casos, KM adicional total/promedio, y KM ya aprobado originalmente en promedio -- para ver el patron de cada grupo.',
    'Las 99 observaciones que se recomienda aprobar ahora: ya tenian una porcion sustancial del viaje reconocida (18-43 km de un viaje de ~40-60 km) y el ajuste es un complemento razonable, no una reconstruccion casi total.',
    'Las 37 observaciones que quedan pendientes de revision manual antes de aprobar: patron de salto extremo (de casi 0 km a casi el tope completo de la ruta), concentrado en Empresa de Transportes Proceres (ruta 1493), Inversiones y Repr. Polo (ruta 1260), y 1 caso de Machu Pichu.',
]})

dest = 'PROBAR_GRUPO_135_RIESGOSOS.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    resumen_grupo.to_excel(xw, index=False, sheet_name='RESUMEN_POR_GRUPO')
    a_aprobar.to_excel(xw, index=False, sheet_name='A_APROBAR')
    revisar.to_excel(xw, index=False, sheet_name='A_REVISAR_ANTES')

import openpyxl
wb = openpyxl.load_workbook(dest)
assert len(wb.sheetnames) == 5

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['RESUMEN_POR_GRUPO'], *resumen_grupo.shape, 'TBL_GRUPO')
add_table(wb['A_APROBAR'], *a_aprobar.shape, 'TBL_APROBAR')
add_table(wb['A_REVISAR_ANTES'], *revisar.shape, 'TBL_REVISAR')

green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
ws = wb['A_APROBAR']
for row in range(2, ws.max_row + 1):
    for col in range(1, a_aprobar.shape[1] + 1):
        ws.cell(row=row, column=col).fill = green

wb.save(dest)
print('Creado:', dest)
print()
print(resumen.to_string(index=False))
print()
print(resumen_grupo.to_string(index=False))
