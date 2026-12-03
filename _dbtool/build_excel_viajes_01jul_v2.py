"""
VERSION 2: Detalle de viajes de TODOS los vehiculos GPS del 01-jul-2026 (PROD), reconstruidos
desde SICM_VEHICULO_TRANSMISIONES agrupando por FECHORA_INI_VIAJE. Distancia = Haversine punto
a punto, con DOS filtros nuevos pedidos por el usuario respecto a la v1:
  1) Piso de 100m por segmento: un salto entre 2 tramas consecutivas de MENOS de 100m no cuenta
     como movimiento real (ruido de triangulacion GPS de un vehiculo parado). Se suma al techo ya
     existente de 1km (salto imposible) -- ahora solo cuenta la distancia entre 100m y 1km.
  2) Corte estricto al dia: solo tramas con FECHA_HORA_TRACK entre 01-jul 00:00:00 y 23:59:59. Si
     un viaje sigue al dia siguiente, se corta ahi (no se cuenta la parte del dia siguiente).
Fuente: _tmp_viajes_01jul_v3.csv (ya exportado con estos 2 filtros aplicados en SQL, solo lectura).
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_viajes_01jul_v3.csv'
DEST = '_dbtool/VIAJES_TODOS_VEHICULOS_01jul2026_v2.xlsx'

df = pd.read_csv(SRC)
for c in ['FECHORA_INI_VIAJE', 'HORA_INICIO', 'HORA_FIN']:
    df[c] = pd.to_datetime(df[c], errors='coerce', format='mixed')
df['KM_TOTAL'] = pd.to_numeric(df['KM_TOTAL'], errors='coerce').fillna(0)
df['TRAMAS'] = df['TRAMAS'].astype(int)
df['SALTOS_DESCARTADOS'] = df['SALTOS_DESCARTADOS'].astype(int)
df['RUIDO_DESCARTADO'] = df['RUIDO_DESCARTADO'].astype(int)

total_bruto = len(df)

# Filtrar fragmentos degenerados: reconexiones GPS que generan un nuevo FECHORA_INI_VIAJE
# con 1 sola trama y/o practicamente sin desplazamiento real -- no son viajes reales.
sig = df[(df['TRAMAS'] >= 2) & (df['KM_TOTAL'] >= 0.05)].copy()
descartados = total_bruto - len(sig)

sig = sig.sort_values(['PLACA', 'HORA_INICIO'])
sig['N'] = sig.groupby('PLACA').cumcount() + 1
sig['DIA'] = sig['HORA_INICIO'].dt.strftime('%d/%m/%Y')
sig['DIFERENCIA_HORAS'] = ((sig['HORA_FIN'] - sig['HORA_INICIO']).dt.total_seconds() / 3600).round(2)
sig['LONGITUD_KM'] = sig['KM_TOTAL'].round(2)

# ---------- Resumen por placa (usa las columnas datetime originales, antes de formatear a texto) ----------
resumen = sig.groupby('PLACA').agg(
    VIAJES=('N', 'max'),
    KM_TOTAL_DIA=('LONGITUD_KM', 'sum'),
    HORAS_TOTAL_DIA=('DIFERENCIA_HORAS', 'sum'),
    PRIMER_INICIO=('HORA_INICIO', 'min'),
    ULTIMO_FIN=('HORA_FIN', 'max'),
).reset_index().sort_values('KM_TOTAL_DIA', ascending=False)
resumen['KM_TOTAL_DIA'] = resumen['KM_TOTAL_DIA'].round(2)
resumen['HORAS_TOTAL_DIA'] = resumen['HORAS_TOTAL_DIA'].round(2)
resumen['PRIMER_INICIO'] = resumen['PRIMER_INICIO'].dt.strftime('%d/%m/%Y %H:%M:%S')
resumen['ULTIMO_FIN'] = resumen['ULTIMO_FIN'].dt.strftime('%d/%m/%Y %H:%M:%S')

# ---------- Formatear fechas a texto DESPUES de calcular el resumen ----------
sig['FECHA_HORA_INICIO'] = sig['HORA_INICIO'].dt.strftime('%d/%m/%Y %H:%M:%S')
sig['FECHA_HORA_FIN'] = sig['HORA_FIN'].dt.strftime('%d/%m/%Y %H:%M:%S')

detalle = sig[['N', 'DIA', 'PLACA', 'FECHA_HORA_INICIO', 'FECHA_HORA_FIN', 'DIFERENCIA_HORAS', 'LONGITUD_KM', 'TRAMAS', 'RUIDO_DESCARTADO']].copy()
detalle.columns = ['N', 'DIA', 'PLACA', 'FECHA HORA INICIO', 'FECHA HORA FIN', 'DIFERENCIA TIEMPO (Horas)', 'LONGITUD (KM)', 'TRAMAS_GPS', 'SEGMENTOS_RUIDO_DESCARTADOS']

leeme = pd.DataFrame({'HOJA': ['RESUMEN_POR_PLACA', 'DETALLE_VIAJES'],
    'DESCRIPCION': [
    f'Total de vehiculos con al menos 1 viaje significativo el 01-jul-2026 (v2, con filtro de ruido de 100m y corte estricto al dia): {resumen.shape[0]}.',
    f'Detalle viaje por viaje. V2 respecto a la primera version: (1) se descarta como ruido cualquier segmento punto-a-punto de MENOS de 100m (triangulacion GPS de vehiculo parado, ya no se acumula falsamente); '
    f'(2) solo se cuentan tramas entre 01-jul 00:00:00 y 23:59:59 -- si un viaje continua al dia siguiente, se corta ahi. '
    f'Se mantiene el filtro de saltos imposibles (>1km entre 2 tramas). '
    f'Columna SEGMENTOS_RUIDO_DESCARTADOS = cuantas tramas de ese viaje fueron descartadas por el filtro de 100m (referencia). '
    f'Del total bruto de {total_bruto:,} agrupaciones por FECHORA_INI_VIAJE, se descartaron {descartados:,} fragmentos degenerados (1 sola trama y/o menos de 0.05 km neto). Quedan {len(detalle):,} viajes significativos.',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_POR_PLACA')
    detalle.to_excel(xw, index=False, sheet_name='DETALLE_VIAJES')

import openpyxl
wb = openpyxl.load_workbook(DEST)

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['RESUMEN_POR_PLACA'], *resumen.shape, 'TBL_RESUMEN')
add_table(wb['DETALLE_VIAJES'], *detalle.shape, 'TBL_DETALLE')

for sheet in ['RESUMEN_POR_PLACA', 'DETALLE_VIAJES']:
    ws = wb[sheet]
    for col_i in range(1, ws.max_column + 1):
        ws.cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
        ws.cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

wb.save(DEST)
print('Creado:', DEST)
print()
print(f'Total bruto (agrupaciones por FECHORA_INI_VIAJE): {total_bruto:,}')
print(f'Descartados (fragmentos degenerados, 1 trama y/o <0.05km neto): {descartados:,}')
print(f'Viajes significativos incluidos en el Excel: {len(detalle):,}')
print(f'Vehiculos distintos con viajes ese dia: {resumen.shape[0]:,}')
print()
print('Top 10 vehiculos con mas KM el 01-jul (v2):')
print(resumen.head(10).to_string(index=False))
