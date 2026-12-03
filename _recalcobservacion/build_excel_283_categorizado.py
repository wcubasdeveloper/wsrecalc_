import sys
sys.path.insert(0, '../_dbtool')
import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

df = pd.read_csv('detalle_283_final.csv')

emp_block = parse_blocks('../_dbtool/obs_empresas_nombres.out')[0]
ruc_emp = dict(zip(emp_block['RUC_EMPRESA'].astype(str), emp_block['OPERADOR']))
df['RUC_EMPRESA'] = df['RUC_EMPRESA'].astype(str)
df['EMPRESA'] = df['RUC_EMPRESA'].map(ruc_emp)

df['GAP_VALIDADO_VS_APROBADO'] = (df['KM_COMERCIALES_CSV_VALIDADO'] - df['KM_APROBADO_ORIGINAL']).round(2)
df['PCT_YA_RECONOCIDO'] = (df['KM_APROBADO_ORIGINAL'] / df['KM_RUTA_SENTIDO'] * 100).round(1)

MOTIVO_1 = 'Se rechaza la observación al verificarse que el desvío ejecutado se encuentra fuera del área de influencia, conforme la definición contenida en el literal a), artículo 3 del lineamiento operativo.'
MOTIVO_OTROS_BASE = 'Se rechaza el aumento solicitado: la traza CSV cargada, validada con el motor de reglas de _recalc (buffer 1km + desvíos autorizados 500m, SALTO_DISTANCIA, VELOCIDAD_CERO, REENTRADA, y comparación por ventana de tiempo vs. lo ya cubierto oficialmente), no logra superar el kilometraje ya aprobado.'


def categoriza(r):
    if r['PCT_PUNTOS_DENTRO_BUFFER'] < 70:
        return ('CSV_MAYORMENTE_FUERA_DE_CORREDOR', 1, MOTIVO_1 + f" El {100 - r['PCT_PUNTOS_DENTRO_BUFFER']:.0f}% de los puntos del CSV cae fuera del corredor/desvío autorizado.")
    if r['METODO_CALCULO'] == 'SUMAR_COMPLEMENTO':
        return ('COMPLEMENTO_INSUFICIENTE', 3, MOTIVO_OTROS_BASE + ' El CSV cubre un tramo distinto al ya oficial (complemento), pero el kilometraje adicional demostrado no supera el umbral minimo de 0.5 km.')
    if r['PCT_YA_RECONOCIDO'] >= 90:
        return ('YA_CASI_COMPLETO', 3, MOTIVO_OTROS_BASE + f" El viaje ya tenia reconocido el {r['PCT_YA_RECONOCIDO']:.0f}% del largo de la ruta; no queda margen real que demostrar.")
    if r['GAP_VALIDADO_VS_APROBADO'] < -0.5:
        return ('CSV_POR_DEBAJO_DE_LO_APROBADO', 3, MOTIVO_OTROS_BASE + f" El kilometraje validado ({r['KM_COMERCIALES_CSV_VALIDADO']:.2f} km) es menor al ya aprobado ({r['KM_APROBADO_ORIGINAL']:.2f} km) en {abs(r['GAP_VALIDADO_VS_APROBADO']):.2f} km."
                )
    return ('CSV_CONFIRMA_SIN_APORTE_ADICIONAL', 3, MOTIVO_OTROS_BASE + ' El kilometraje validado esta practicamente igual al ya aprobado (diferencia menor a 0.5 km); el CSV solo confirma lo que ya se tenia.')


cat = df.apply(categoriza, axis=1, result_type='expand')
df['CATEGORIA'] = cat[0]
df['ID_MOTIVO_RECHAZO_SUGERIDO'] = cat[1]
df['TEXTO_MOTIVO_SUGERIDO'] = cat[2]

cols_detalle = ['ID_OBSERVACION', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'PLACA', 'FECHA_SERVICIO',
                'KM_RUTA_SENTIDO', 'KM_APROBADO_ORIGINAL', 'KM_COMERCIALES_CSV_VALIDADO', 'GAP_VALIDADO_VS_APROBADO',
                'PCT_YA_RECONOCIDO', 'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA', 'METODO_CALCULO',
                'CATEGORIA', 'ID_MOTIVO_RECHAZO_SUGERIDO', 'TEXTO_MOTIVO_SUGERIDO', 'MOTIVO_OBSERVACION_EMPRESA']
detalle = df[cols_detalle].sort_values(['PLACA', 'FECHA_SERVICIO'])

# ---------- Resumen por categoria (donde esta el grueso) ----------
resumen_cat = df.groupby('CATEGORIA').agg(
    CASOS=('ID_OBSERVACION', 'count'),
    PLACAS_UNICAS=('PLACA', 'nunique'),
    EMPRESAS_UNICAS=('RUC_EMPRESA', 'nunique'),
).reset_index().sort_values('CASOS', ascending=False)
resumen_cat['PCT_DEL_TOTAL'] = (resumen_cat['CASOS'] / len(df) * 100).round(1)

# ---------- Resumen por placa ----------
resumen_placa = df.groupby(['PLACA', 'RUC_EMPRESA', 'EMPRESA']).agg(
    CASOS=('ID_OBSERVACION', 'count'),
    RUTAS_DISTINTAS=('CODIGO_RUTA', 'nunique'),
    CATEGORIA_MAS_FRECUENTE=('CATEGORIA', lambda s: s.mode().iloc[0]),
    KM_YA_APROBADO_TOTAL=('KM_APROBADO_ORIGINAL', 'sum'),
    PCT_PUNTOS_DENTRO_BUFFER_PROM=('PCT_PUNTOS_DENTRO_BUFFER', 'mean'),
).reset_index().sort_values('CASOS', ascending=False)
resumen_placa['KM_YA_APROBADO_TOTAL'] = resumen_placa['KM_YA_APROBADO_TOTAL'].round(1)
resumen_placa['PCT_PUNTOS_DENTRO_BUFFER_PROM'] = resumen_placa['PCT_PUNTOS_DENTRO_BUFFER_PROM'].round(1)

resumen = pd.DataFrame([
    {'INDICADOR': 'Total observaciones sin sustento (universo 03jun-02jul, ya re-evaluadas con la logica corregida)', 'VALOR': len(df)},
    {'INDICADOR': 'Placas unicas involucradas', 'VALOR': df['PLACA'].nunique()},
    {'INDICADOR': 'Empresas unicas involucradas', 'VALOR': df['RUC_EMPRESA'].nunique()},
    {'INDICADOR': 'Categoria con mas casos', 'VALOR': f"{resumen_cat.iloc[0]['CATEGORIA']} ({resumen_cat.iloc[0]['CASOS']} casos, {resumen_cat.iloc[0]['PCT_DEL_TOTAL']}%)"},
    {'INDICADOR': 'Motivo de rechazo sugerido para todas: ID 3 (Otros), salvo las que caen fuera del corredor (ID 1)', 'VALOR': int((df['ID_MOTIVO_RECHAZO_SUGERIDO'] == 1).sum())},
])

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'RESUMEN_POR_CATEGORIA', 'RESUMEN_POR_PLACA', 'DETALLE_283'], 'DESCRIPCION': [
    'Indicadores generales de las 283 observaciones sin sustento, re-evaluadas con el motor corregido (distingue re-transmision vs. complemento de tramo faltante).',
    'Donde esta el grueso: cantidad de casos por categoria de rechazo, cuantas placas y empresas distintas involucra cada una. Util para decidir el orden de rechazo por lote.',
    'Agrupado por PLACA: cuantos casos tiene cada placa, la categoria mas frecuente, y el % promedio de puntos dentro del corredor -- para priorizar que placas revisar primero en el mapa.',
    'Detalle fila por fila: categoria asignada, motivo y texto de rechazo sugeridos (columna TEXTO_MOTIVO_SUGERIDO), listo para usar en SP_ACTUALIZAR_OBSERVACION si se decide rechazar. Ordenado por PLACA para facilitar la revision en el mapa placa por placa.',
]})

dest = 'DETALLE_283_CATEGORIZADO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    resumen_cat.to_excel(xw, index=False, sheet_name='RESUMEN_POR_CATEGORIA')
    resumen_placa.to_excel(xw, index=False, sheet_name='RESUMEN_POR_PLACA')
    detalle.to_excel(xw, index=False, sheet_name='DETALLE_283')

import openpyxl
wb = openpyxl.load_workbook(dest)
assert len(wb.sheetnames) == 5


def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)


add_table(wb['RESUMEN_POR_CATEGORIA'], *resumen_cat.shape, 'TBL_CAT')
add_table(wb['RESUMEN_POR_PLACA'], *resumen_placa.shape, 'TBL_PLACA')
add_table(wb['DETALLE_283'], *detalle.shape, 'TBL_DETALLE')

wb.save(dest)
print('Creado:', dest)
print()
print(resumen.to_string(index=False))
print()
print(resumen_cat.to_string(index=False))
print()
print('Top 15 placas con mas casos:')
print(resumen_placa.head(15).to_string(index=False))
