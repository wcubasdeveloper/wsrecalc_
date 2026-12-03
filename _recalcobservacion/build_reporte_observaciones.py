import sys
sys.path.insert(0, '_dbtool')
import pandas as pd
import numpy as np
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

df = pd.read_csv('_recalcobservacion/obs_prototipo_full.out', sep='|', encoding='utf-16')
num_cols = ['KM_RUTA_SENTIDO', 'KM_COMERCIALES_ORIGINAL', 'KM_APROBADO_ORIGINAL', 'CANT_PUNTOS_CSV',
            'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO', 'PCT_PUNTOS_DENTRO_BUFFER',
            'CANT_SALTOS_DISTANCIA', 'KM_AJUSTADO_SUGERIDO', 'MONTO_SUGERIDO_SOLES']
for c in num_cols:
    df[c] = pd.to_numeric(df[c], errors='coerce')

# Empresa (RAZON_SOCIAL) via TM_EMPRESA, consulta fresca especifica del universo de observaciones
emp_block = parse_blocks('_dbtool/obs_empresas_nombres.out')[0]
ruc_emp = dict(zip(emp_block['RUC_EMPRESA'].astype(str), emp_block['OPERADOR']))
df['EMPRESA'] = df['RUC_EMPRESA'].astype(str).map(ruc_emp).fillna('(no encontrado en TM_EMPRESA)')

# Diferencia entre el metodo actual (ingenuo) y el nuevo (validado con reglas) -- evidencia del gap
df['DIFERENCIA_INGENUO_VS_VALIDADO'] = (df['KM_CARGADO_CSV_ACTUAL_INGENUO'] - df['KM_COMERCIALES_CSV_VALIDADO']).round(2)
df['PCT_INGENUO_SOBRE_VALIDADO'] = np.where(df['KM_COMERCIALES_CSV_VALIDADO'] > 0,
    (df['KM_CARGADO_CSV_ACTUAL_INGENUO'] / df['KM_COMERCIALES_CSV_VALIDADO'] * 100).round(0), np.nan)

cols_orden = ['ID_OBSERVACION', 'ID_SERVICIO', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'SENTIDO', 'PLACA',
              'FECHA_SERVICIO', 'CARROCERIA_SUBSIDIO', 'KM_RUTA_SENTIDO', 'KM_COMERCIALES_ORIGINAL', 'KM_APROBADO_ORIGINAL',
              'CANT_PUNTOS_CSV', 'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO',
              'DIFERENCIA_INGENUO_VS_VALIDADO', 'PCT_INGENUO_SOBRE_VALIDADO',
              'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA',
              'KM_AJUSTADO_SUGERIDO', 'MONTO_SUGERIDO_SOLES', 'VEREDICTO_SUGERIDO', 'MOTIVO_OBSERVACION_EMPRESA']
df = df[cols_orden].sort_values('KM_AJUSTADO_SUGERIDO', ascending=False)

# ---------- Resumen ----------
n_total = len(df)
n_sugiere = int((df['VEREDICTO_SUGERIDO'] == 'SUGIERE_APROBAR_AUMENTO').sum())
n_sin_sustento = int((df['VEREDICTO_SUGERIDO'] == 'SIN_SUSTENTO_SUFICIENTE').sum())
n_insuf = int((df['VEREDICTO_SUGERIDO'] == 'REVISAR_TRAZA_INSUFICIENTE').sum())
n_sin_traza = int((df['VEREDICTO_SUGERIDO'] == 'SIN_TRAZA_CSV_CARGADA').sum())
km_total_sugerido = round(df['KM_AJUSTADO_SUGERIDO'].sum(), 2)
monto_total_sugerido = round(df['MONTO_SUGERIDO_SOLES'].sum(), 2)
n_metodo_diverge = int((df['DIFERENCIA_INGENUO_VS_VALIDADO'] > 1).sum())
gap_prom_pct = round(df.loc[df['PCT_INGENUO_SOBRE_VALIDADO'].notna(), 'PCT_INGENUO_SOBRE_VALIDADO'].mean(), 0)

resumen = pd.DataFrame([
    {'INDICADOR': 'Total de observaciones pendientes evaluadas (universo: PENDIENTE, sin motivo de rechazo, cargo_viaje_observado=1, hasta 02/07/2026)', 'VALOR': n_total},
    {'INDICADOR': 'Sugiere APROBAR un aumento de KM (KM_AJUSTADO_SUGERIDO > 0.5)', 'VALOR': n_sugiere},
    {'INDICADOR': 'Sin sustento suficiente para aumentar KM (la traza validada no supera lo ya aprobado)', 'VALOR': n_sin_sustento},
    {'INDICADOR': 'Traza CSV insuficiente para confiar en el resultado (< 5 puntos)', 'VALOR': n_insuf},
    {'INDICADOR': 'Observaciones sin ninguna traza CSV cargada en SICM_KM_TRAZA_CORREGIDA', 'VALOR': n_sin_traza},
    {'INDICADOR': 'KM total sugerido a aprobar (suma de KM_AJUSTADO_SUGERIDO)', 'VALOR': km_total_sugerido},
    {'INDICADOR': 'Monto total sugerido en soles (segun factor de CARROCERIA_SUBSIDIO)', 'VALOR': monto_total_sugerido},
    {'INDICADOR': 'Observaciones donde el metodo actual (ingenuo) difiere del nuevo (validado) en mas de 1 km', 'VALOR': n_metodo_diverge},
    {'INDICADOR': 'En promedio, el metodo actual (ingenuo) sobreestima el metodo validado en (%)', 'VALOR': f'{gap_prom_pct:.0f}%'},
])

por_veredicto = df.groupby('VEREDICTO_SUGERIDO').agg(
    CANTIDAD=('ID_OBSERVACION', 'count'),
    KM_SUGERIDO_TOTAL=('KM_AJUSTADO_SUGERIDO', 'sum'),
    MONTO_SUGERIDO_TOTAL=('MONTO_SUGERIDO_SOLES', 'sum'),
).reset_index().sort_values('CANTIDAD', ascending=False)
por_veredicto['KM_SUGERIDO_TOTAL'] = por_veredicto['KM_SUGERIDO_TOTAL'].round(2)
por_veredicto['MONTO_SUGERIDO_TOTAL'] = por_veredicto['MONTO_SUGERIDO_TOTAL'].round(2)

por_empresa = df.groupby(['RUC_EMPRESA', 'EMPRESA']).agg(
    OBSERVACIONES=('ID_OBSERVACION', 'count'),
    SUGIERE_AUMENTO=('VEREDICTO_SUGERIDO', lambda s: (s == 'SUGIERE_APROBAR_AUMENTO').sum()),
    KM_SUGERIDO_TOTAL=('KM_AJUSTADO_SUGERIDO', 'sum'),
    MONTO_SUGERIDO_TOTAL=('MONTO_SUGERIDO_SOLES', 'sum'),
).reset_index().sort_values('KM_SUGERIDO_TOTAL', ascending=False)
por_empresa['KM_SUGERIDO_TOTAL'] = por_empresa['KM_SUGERIDO_TOTAL'].round(2)
por_empresa['MONTO_SUGERIDO_TOTAL'] = por_empresa['MONTO_SUGERIDO_TOTAL'].round(2)

# Casos mas dramaticos donde el metodo ingenuo se aleja mucho del validado (evidencia del problema del metodo actual)
top_divergencia = df.sort_values('DIFERENCIA_INGENUO_VS_VALIDADO', ascending=False).head(30)

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'POR_VEREDICTO', 'POR_EMPRESA', 'TOP_DIVERGENCIA_METODO_ACTUAL', 'DETALLE_COMPLETO'],
    'DESCRIPCION': [
    'Indicadores generales del prototipo: motor _recalc (corredor 1km + desvios autorizados 500m, SALTO_DISTANCIA, VELOCIDAD_CERO, REENTRADA) aplicado a la traza CSV de cada observacion pendiente, comparado contra KM ya aprobado. SOLO LECTURA -- no se modifico ninguna tabla ni se llamo a SP_ACTUALIZAR_OBSERVACION.',
    'Cantidad de observaciones, KM y monto sugerido, agrupado por el veredicto automatico.',
    'Mismo agregado, por empresa (RUC). Util para priorizar la revision manual por operador.',
    'Las 30 observaciones donde el metodo actual (Haversine ingenuo, igual a SP_OBTENER_KILOMETRAJE_TRAZA) mas se aleja del metodo nuevo (validado con las reglas de _recalc) -- evidencia concreta de por que el metodo actual no es confiable para decidir automaticamente.',
    'Detalle fila por fila de las 2,359 observaciones evaluadas, con ambos metodos de calculo, el KM/monto sugerido y el veredicto automatico.',
    ]})

dest = '_recalcobservacion/PROTOTIPO_VALIDACION_OBSERVACIONES.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    por_veredicto.to_excel(xw, index=False, sheet_name='POR_VEREDICTO')
    por_empresa.to_excel(xw, index=False, sheet_name='POR_EMPRESA')
    top_divergencia.to_excel(xw, index=False, sheet_name='TOP_DIVERGENCIA_METODO_ACTUAL')
    df.to_excel(xw, index=False, sheet_name='DETALLE_COMPLETO')

import openpyxl
wb = openpyxl.load_workbook(dest)
print('Hojas creadas:', wb.sheetnames)
assert len(wb.sheetnames) == 6

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['POR_VEREDICTO'], *por_veredicto.shape, 'TBL_VEREDICTO')
add_table(wb['POR_EMPRESA'], *por_empresa.shape, 'TBL_EMPRESA')
add_table(wb['TOP_DIVERGENCIA_METODO_ACTUAL'], *top_divergencia.shape, 'TBL_DIVERGENCIA')
add_table(wb['DETALLE_COMPLETO'], *df.shape, 'TBL_DETALLE')

green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
yellow = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
ws = wb['DETALLE_COMPLETO']
col = list(df.columns).index('VEREDICTO_SUGERIDO') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    fill = green if v == 'SUGIERE_APROBAR_AUMENTO' else (yellow if v == 'REVISAR_TRAZA_INSUFICIENTE' else red)
    ws.cell(row=row, column=col).fill = fill

wb.save(dest)
print('Creado:', dest)
print()
print(resumen.to_string(index=False))
print()
print(por_veredicto.to_string(index=False))
print()
print('Top 10 empresas por KM sugerido:')
print(por_empresa.head(10).to_string(index=False))
