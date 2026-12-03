"""
Detalle de viajes de TODOS los vehiculos GPS del 01-jul-2026 (PROD), reconstruidos desde
SICM_VEHICULO_TRANSMISIONES agrupando por FECHORA_INI_VIAJE (mismo criterio que usa el
calculo de subsidio para separar viajes). Distancia = Haversine punto a punto (calculada
en Oracle via LAG, sin validacion de corredor -- esto es TODA la flota, no solo rutas de
subsidio). Fuente: _tmp_viajes_01jul_todos.csv (ya exportado, solo lectura, no vuelve a
golpear PROD).
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_viajes_01jul_v2.csv'
DEST = '_dbtool/VIAJES_TODOS_VEHICULOS_01jul2026.xlsx'

df = pd.read_csv(SRC)
for c in ['FECHORA_INI_VIAJE', 'HORA_INICIO', 'HORA_FIN']:
    # format='mixed': el CSV mezcla timestamps con y sin microsegundos (str(datetime) de Python
    # omite ".000000" cuando microsegundos=0), lo que rompe la inferencia de formato unico de pandas
    # y generaba ~36% de NaT (celdas vacias) sin este parametro.
    df[c] = pd.to_datetime(df[c], errors='coerce', format='mixed')
df['KM_TOTAL'] = pd.to_numeric(df['KM_TOTAL'], errors='coerce').fillna(0)
df['TRAMAS'] = df['TRAMAS'].astype(int)

total_bruto = len(df)

# Filtrar fragmentos degenerados: reconexiones GPS que generan un nuevo FECHORA_INI_VIAJE
# con 1 sola trama y ~0 km -- no son viajes reales.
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

detalle = sig[['N', 'DIA', 'PLACA', 'FECHA_HORA_INICIO', 'FECHA_HORA_FIN', 'DIFERENCIA_HORAS', 'LONGITUD_KM', 'TRAMAS']].copy()
detalle.columns = ['N', 'DIA', 'PLACA', 'FECHA HORA INICIO', 'FECHA HORA FIN', 'DIFERENCIA TIEMPO (Horas)', 'LONGITUD (KM)', 'TRAMAS_GPS']

leeme = pd.DataFrame({'HOJA': ['RESUMEN_POR_PLACA', 'DETALLE_VIAJES'],
    'DESCRIPCION': [
    f'Total de vehiculos con al menos 1 viaje significativo el 01-jul-2026: {resumen.shape[0]}. KM y horas totales del dia por placa.',
    f'Detalle viaje por viaje (N = numero de viaje de esa placa ese dia), reconstruido agrupando la trama cruda de GPS (SICM_VEHICULO_TRANSMISIONES) por FECHORA_INI_VIAJE -- mismo criterio que usa el calculo de subsidio para separar viajes. '
    f'Distancia = suma de distancias punto a punto (Haversine) entre tramas consecutivas del viaje, SIN validar contra corredor de ruta (esto es TODA la flota, no solo rutas de subsidio). '
    f'Se descartaron los saltos de GPS fisicamente imposibles (>1 km entre 2 tramas consecutivas, mismo filtro SALTO_DISTANCIA que usa el motor de subsidio) -- esos puntos se excluyen del calculo de distancia pero no se elimina el viaje. '
    f'Nota: del total bruto de {total_bruto:,} agrupaciones por FECHORA_INI_VIAJE, se descartaron {descartados:,} fragmentos degenerados (1 sola trama y/o menos de 0.05 km -- reconexiones del GPS, no viajes reales). Quedan {len(detalle):,} viajes significativos.',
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
print(f'Descartados (fragmentos degenerados, 1 trama y/o <0.05km): {descartados:,}')
print(f'Viajes significativos incluidos en el Excel: {len(detalle):,}')
print(f'Vehiculos distintos con viajes ese dia: {resumen.shape[0]:,}')
print()
print('Top 10 vehiculos con mas KM el 01-jul:')
print(resumen.head(10).to_string(index=False))
