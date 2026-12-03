import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

no = pd.read_csv('detalle_286_sin_sustento.csv')
d202 = no[no['GAP_VALIDADO_VS_APROBADO'] <= 0].copy()

d202['DIFERENCIA_SI_SE_APLICA_VALIDADO'] = d202['GAP_VALIDADO_VS_APROBADO']
d202['SE_DISMINUIRIA'] = d202['DIFERENCIA_SI_SE_APLICA_VALIDADO'] < -0.5

cols = ['ID_OBSERVACION', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'PLACA', 'FECHA_SERVICIO',
        'KM_RUTA_SENTIDO', 'KM_APROBADO_ORIGINAL', 'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO',
        'DIFERENCIA_SI_SE_APLICA_VALIDADO', 'SE_DISMINUIRIA', 'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA',
        'MOTIVO_OBSERVACION_EMPRESA']
d202 = d202[cols].rename(columns={
    'KM_APROBADO_ORIGINAL': 'KM_QUE_TIENE_HOY',
    'KM_COMERCIALES_CSV_VALIDADO': 'KM_QUE_LE_QUEDARIA_SI_SE_ACEPTA',
})
d202 = d202.sort_values('DIFERENCIA_SI_SE_APLICA_VALIDADO')

disminuyen = d202[d202['SE_DISMINUIRIA']]
iguales = d202[~d202['SE_DISMINUIRIA']]

resumen = pd.DataFrame([
    {'INDICADOR': 'Total observaciones en este subgrupo (validado <= ya aprobado)', 'VALOR': len(d202)},
    {'INDICADOR': 'Casos donde el CSV validado, aplicado literalmente, DISMINUIRIA el km en mas de 0.5 km', 'VALOR': len(disminuyen)},
    {'INDICADOR': 'KM que se les quitaria en total a esos casos (si se aplicara el validado)', 'VALOR': round(disminuyen['DIFERENCIA_SI_SE_APLICA_VALIDADO'].sum(), 2)},
    {'INDICADOR': 'Casos donde el validado queda practicamente igual (dentro de +-0.5 km)', 'VALOR': len(iguales)},
    {'INDICADOR': 'IMPORTANTE: la herramienta de aprobacion (SP_ACTUALIZAR_OBSERVACION) NUNCA resta km -- KM_AJUSTADO solo puede ser positivo o 0. Esta columna es informativa: muestra que pasaria si se aplicara el numero validado tal cual, no una propuesta de accion.', 'VALOR': ''},
])

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'DETALLE_202', 'DISMINUIRIAN', 'QUEDAN_IGUAL'], 'DESCRIPCION': [
    'Indicadores del subgrupo de 202 observaciones (de las 286 sin sustento) donde el KM validado con el motor de reglas es igual o menor al ya aprobado.',
    'Detalle completo: KM que tiene hoy vs KM que le quedaria si se aceptara el CSV validado literalmente, con la diferencia y si implica una disminucion real.',
    'Los 83 casos donde aplicar el CSV validado literalmente bajaria el km reconocido en mas de 0.5 km -- NO se recomienda actuar sobre ellos (el mecanismo de aprobacion no resta), pero quedan documentados por transparencia.',
    'Los 119 casos donde el validado esta practicamente igual (dentro de +-0.5km) a lo ya aprobado -- el CSV simplemente confirma lo que ya tenian, no hay diferencia real que gestionar.',
]})

dest = 'DETALLE_202_SIN_SUSTENTO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    d202.to_excel(xw, index=False, sheet_name='DETALLE_202')
    disminuyen.to_excel(xw, index=False, sheet_name='DISMINUIRIAN')
    iguales.to_excel(xw, index=False, sheet_name='QUEDAN_IGUAL')

import openpyxl
wb = openpyxl.load_workbook(dest)
assert len(wb.sheetnames) == 5

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['DETALLE_202'], *d202.shape, 'TBL_202')
add_table(wb['DISMINUIRIAN'], *disminuyen.shape, 'TBL_DISMINUYEN')
add_table(wb['QUEDAN_IGUAL'], *iguales.shape, 'TBL_IGUALES')

red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
ws = wb['DETALLE_202']
col = list(d202.columns).index('SE_DISMINUIRIA') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    if v:
        ws.cell(row=row, column=col).fill = red

wb.save(dest)
print('Creado:', dest)
print(resumen.to_string(index=False))
