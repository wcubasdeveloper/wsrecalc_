"""
Analisis de 10 empresas (subsidio PROD) en el rango 13-jun al 02-jul-2026:
dias en que "perdieron" km (por debajo de su propio promedio diario del rango, o sin
transmision) y dias en que "acumularon" (por encima del promedio) -- en KM y en soles.
Fuente: SICM_KM_SERVICIO_PRIMERO (NRO_COPIA=1), ya exportado a CSV (solo lectura, sin
volver a golpear PROD). Dinero = KM_APROBADO x factor S/.-km segun CARROCERIA_SUBSIDIO
(mismo factor usado en build_resumen_empresa_ruta_13al23jun_soles.py: MINIBUS=0.4,
MICROBUS=0.3, OMNIBUS=0.5).
"""
import pandas as pd
import numpy as np
from datetime import date, timedelta
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_detalle_10empresas_13jun_02jul.csv'
NOMBRES = '_dbtool/_tmp_nombres_empresa.csv'
DEST = '_dbtool/ANALISIS_10EMPRESAS_PERDIDA_ACUMULACION_KM_13jun_02jul.xlsx'

FACTOR = {'MINIBUS': 0.4, 'MICROBUS': 0.3, 'OMNIBUS': 0.5}

df = pd.read_csv(SRC, parse_dates=['FECHA_SERVICIO'])
df['KM'] = pd.to_numeric(df['KM'], errors='coerce').fillna(0)
df['RUC_EMPRESA'] = df['RUC_EMPRESA'].astype(str)
df['FACTOR_SOLES_KM'] = df['CARROCERIA_SUBSIDIO'].map(FACTOR).fillna(0.4)
df['MONTO_SOLES'] = (df['KM'] * df['FACTOR_SOLES_KM']).round(2)

nombres = {}
with open(NOMBRES, encoding='utf-8') as f:
    for line in f:
        ruc, nom = line.rstrip('\n').split(',', 1)
        nombres[ruc] = nom

# ---------- Totales por empresa+dia ----------
por_dia = df.groupby(['RUC_EMPRESA', 'FECHA_SERVICIO']).agg(
    KM_DIA=('KM', 'sum'),
    MONTO_DIA=('MONTO_SOLES', 'sum'),
    PLACAS_ACTIVAS=('PLACA', 'nunique'),
    SERVICIOS=('PLACA', 'size'),
).reset_index()

# Completar TODOS los dias del rango (13-jun a 02-jul) por empresa, dias sin data = 0
rango = pd.date_range('2026-06-13', '2026-07-02', freq='D')
completo = []
for ruc in df['RUC_EMPRESA'].unique():
    base = pd.DataFrame({'FECHA_SERVICIO': rango})
    base['RUC_EMPRESA'] = ruc
    completo.append(base)
completo = pd.concat(completo, ignore_index=True)
por_dia = completo.merge(por_dia, on=['RUC_EMPRESA', 'FECHA_SERVICIO'], how='left')
por_dia[['KM_DIA', 'MONTO_DIA', 'PLACAS_ACTIVAS', 'SERVICIOS']] = por_dia[['KM_DIA', 'MONTO_DIA', 'PLACAS_ACTIVAS', 'SERVICIOS']].fillna(0)

# Promedio diario de la empresa SOLO sobre dias con actividad (linea base para medir perdida/ganancia)
prom = por_dia[por_dia['KM_DIA'] > 0].groupby('RUC_EMPRESA')['KM_DIA'].mean().rename('PROMEDIO_DIA_EMPRESA')
por_dia = por_dia.merge(prom, on='RUC_EMPRESA', how='left')
por_dia['DIFERENCIA_KM'] = (por_dia['KM_DIA'] - por_dia['PROMEDIO_DIA_EMPRESA']).round(2)
por_dia['DIFERENCIA_SOLES'] = por_dia.apply(
    lambda r: round(r['DIFERENCIA_KM'] * (r['MONTO_DIA'] / r['KM_DIA']) if r['KM_DIA'] > 0 else r['DIFERENCIA_KM'] * 0.4, 2), axis=1)
por_dia['ESTADO_DIA'] = np.where(por_dia['KM_DIA'] == 0, 'SIN TRANSMISION',
                          np.where(por_dia['DIFERENCIA_KM'] < 0, 'PERDIO KM', 'ACUMULO KM'))
por_dia['EMPRESA'] = por_dia['RUC_EMPRESA'].map(nombres)
por_dia['KM_DIA'] = por_dia['KM_DIA'].round(2)
por_dia['MONTO_DIA'] = por_dia['MONTO_DIA'].round(2)
por_dia['PROMEDIO_DIA_EMPRESA'] = por_dia['PROMEDIO_DIA_EMPRESA'].round(2)

detalle_dia = por_dia[['RUC_EMPRESA', 'EMPRESA', 'FECHA_SERVICIO', 'KM_DIA', 'MONTO_DIA', 'PLACAS_ACTIVAS',
                        'SERVICIOS', 'PROMEDIO_DIA_EMPRESA', 'DIFERENCIA_KM', 'DIFERENCIA_SOLES', 'ESTADO_DIA']]
detalle_dia = detalle_dia.sort_values(['RUC_EMPRESA', 'FECHA_SERVICIO'])

# ---------- Solo dias de PERDIDA (lo pedido explicitamente) ----------
dias_perdida = detalle_dia[detalle_dia['ESTADO_DIA'].isin(['PERDIO KM', 'SIN TRANSMISION'])].copy()
dias_perdida = dias_perdida.sort_values(['RUC_EMPRESA', 'FECHA_SERVICIO'])

# ---------- Solo dias de ACUMULACION ----------
dias_acumula = detalle_dia[detalle_dia['ESTADO_DIA'] == 'ACUMULO KM'].copy()
dias_acumula = dias_acumula.sort_values(['RUC_EMPRESA', 'FECHA_SERVICIO'])

# ---------- Resumen por empresa ----------
resumen = detalle_dia.groupby(['RUC_EMPRESA', 'EMPRESA']).apply(lambda g: pd.Series({
    'DIAS_EN_RANGO': len(g),
    'DIAS_CON_TRANSMISION': (g['KM_DIA'] > 0).sum(),
    'DIAS_SIN_TRANSMISION': (g['KM_DIA'] == 0).sum(),
    'DIAS_PERDIO_KM': (g['ESTADO_DIA'] == 'PERDIO KM').sum(),
    'DIAS_ACUMULO_KM': (g['ESTADO_DIA'] == 'ACUMULO KM').sum(),
    'KM_TOTAL_RANGO': g['KM_DIA'].sum(),
    'MONTO_TOTAL_RANGO': g['MONTO_DIA'].sum(),
    'KM_PERDIDO_TOTAL': -g.loc[g['DIFERENCIA_KM'] < 0, 'DIFERENCIA_KM'].sum(),
    'MONTO_PERDIDO_TOTAL': -g.loc[g['DIFERENCIA_KM'] < 0, 'DIFERENCIA_SOLES'].sum(),
    'KM_ACUMULADO_TOTAL': g.loc[g['DIFERENCIA_KM'] > 0, 'DIFERENCIA_KM'].sum(),
    'MONTO_ACUMULADO_TOTAL': g.loc[g['DIFERENCIA_KM'] > 0, 'DIFERENCIA_SOLES'].sum(),
}), include_groups=False).reset_index()
for c in ['KM_TOTAL_RANGO', 'MONTO_TOTAL_RANGO', 'KM_PERDIDO_TOTAL', 'MONTO_PERDIDO_TOTAL', 'KM_ACUMULADO_TOTAL', 'MONTO_ACUMULADO_TOTAL']:
    resumen[c] = resumen[c].round(2)
resumen = resumen.sort_values('MONTO_PERDIDO_TOTAL', ascending=False)

# ---------- Detalle por vehiculo en los dias de perdida (para investigar causa) ----------
det_veh = df.merge(dias_perdida[['RUC_EMPRESA', 'FECHA_SERVICIO']], on=['RUC_EMPRESA', 'FECHA_SERVICIO'], how='inner')
det_veh['EMPRESA'] = det_veh['RUC_EMPRESA'].map(nombres)
det_veh = det_veh[['RUC_EMPRESA', 'EMPRESA', 'PLACA', 'CODIGO_RUTA', 'FECHA_SERVICIO', 'CARROCERIA_SUBSIDIO', 'KM', 'MONTO_SOLES']]
det_veh = det_veh.sort_values(['RUC_EMPRESA', 'FECHA_SERVICIO', 'PLACA'])

# ---------- LEEME ----------
leeme = pd.DataFrame({'HOJA': ['RESUMEN_EMPRESA', 'DIAS_PERDIDA', 'DIAS_ACUMULACION', 'DETALLE_TODOS_LOS_DIAS', 'DETALLE_VEHICULO_DIAS_PERDIDA'],
    'DESCRIPCION': [
    'Totales por empresa: dias con/sin transmision, dias que perdieron vs acumularon km, y KM/S. totales perdidos y acumulados en el rango 13-jun al 02-jul-2026.',
    'Solo los dias (por empresa) donde el KM del dia estuvo por debajo de su propio promedio diario del rango, o no hubo transmision (KM=0).',
    'Solo los dias (por empresa) donde el KM del dia estuvo por encima de su propio promedio diario del rango.',
    'Los 20 dias del rango para cada una de las 10 empresas (incluye dias sin actividad), con KM, monto S/., diferencia vs su promedio y el estado del dia.',
    'Detalle por vehiculo (placa) para cada dia de perdida, para poder investigar si la causa fue falta de transmision GPS u otro motivo.',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_EMPRESA')
    dias_perdida.to_excel(xw, index=False, sheet_name='DIAS_PERDIDA')
    dias_acumula.to_excel(xw, index=False, sheet_name='DIAS_ACUMULACION')
    detalle_dia.to_excel(xw, index=False, sheet_name='DETALLE_TODOS_LOS_DIAS')
    det_veh.to_excel(xw, index=False, sheet_name='DETALLE_VEHICULO_DIAS_PERDIDA')

import openpyxl
wb = openpyxl.load_workbook(DEST)

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['RESUMEN_EMPRESA'], *resumen.shape, 'TBL_RESUMEN')
add_table(wb['DIAS_PERDIDA'], *dias_perdida.shape, 'TBL_PERDIDA')
add_table(wb['DIAS_ACUMULACION'], *dias_acumula.shape, 'TBL_ACUM')
add_table(wb['DETALLE_TODOS_LOS_DIAS'], *detalle_dia.shape, 'TBL_TODOS')
add_table(wb['DETALLE_VEHICULO_DIAS_PERDIDA'], *det_veh.shape, 'TBL_VEH')

rojo = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
verde = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
gris = PatternFill(start_color='D9D9D9', end_color='D9D9D9', fill_type='solid')

ws = wb['DETALLE_TODOS_LOS_DIAS']
col = list(detalle_dia.columns).index('ESTADO_DIA') + 1
fills = {'PERDIO KM': rojo, 'SIN TRANSMISION': gris, 'ACUMULO KM': verde}
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    ws.cell(row=row, column=col).fill = fills.get(v, rojo)

for sheet, fill in [('DIAS_PERDIDA', rojo), ('DIAS_ACUMULACION', verde)]:
    ws2 = wb[sheet]
    for col_i in range(1, ws2.max_column + 1):
        ws2.cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
        ws2.cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

for col_i in range(1, wb['RESUMEN_EMPRESA'].max_column + 1):
    wb['RESUMEN_EMPRESA'].cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
    wb['RESUMEN_EMPRESA'].cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print('Total KM perdido (10 empresas):', round(resumen['KM_PERDIDO_TOTAL'].sum(), 2))
print('Total S/. perdido (10 empresas):', round(resumen['MONTO_PERDIDO_TOTAL'].sum(), 2))
