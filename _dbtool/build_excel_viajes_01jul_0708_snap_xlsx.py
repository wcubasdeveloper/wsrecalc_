"""
Excel final: detalle de viajes de TODOS los vehiculos GPS, ventana 07:00-08:00 del 01-jul-2026 (PROD),
con proyeccion a la ruta oficial (snapping, corte a 500m) y filtro de paradas (30min/20m).
Fuente: _tmp_viajes_01jul_0708_snap.csv (generado por build_excel_viajes_01jul_0708_snap.py).
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_dbtool/_tmp_viajes_01jul_0708_snap.csv'
DEST = '_dbtool/VIAJES_TODOS_VEHICULOS_01jul2026_0708_snap.xlsx'

df = pd.read_csv(SRC)
for c in ['FECHORA_INI_VIAJE', 'HORA_INICIO', 'HORA_FIN']:
    df[c] = pd.to_datetime(df[c], errors='coerce', format='mixed')
df['KM_TOTAL'] = pd.to_numeric(df['KM_TOTAL'], errors='coerce').fillna(0)
df['TRAMAS'] = df['TRAMAS'].astype(int)
df['SALTOS_DESCARTADOS'] = df['SALTOS_DESCARTADOS'].astype(int)
df['RUIDO_DESCARTADO'] = df['RUIDO_DESCARTADO'].astype(int)
df['PROYECCIONES_APLICADAS'] = df['PROYECCIONES_APLICADAS'].astype(int)
df['CORTADO_POR_500M'] = df['CORTADO_POR_500M'].astype(bool)
df['MINUTOS_DETENIDO'] = pd.to_numeric(df['MINUTOS_DETENIDO'], errors='coerce').fillna(0)

total_bruto = len(df)

# Filtrar fragmentos degenerados: reconexiones GPS que generan un nuevo FECHORA_INI_VIAJE
# con 1 sola trama y/o practicamente sin desplazamiento real -- no son viajes reales.
sig = df[(df['TRAMAS'] >= 2) & (df['KM_TOTAL'] >= 0.05)].copy()
descartados_degenerados = total_bruto - len(sig)

sig = sig.sort_values(['PLACA', 'HORA_INICIO'])
sig['N'] = sig.groupby('PLACA').cumcount() + 1
sig['DIA'] = sig['HORA_INICIO'].dt.strftime('%d/%m/%Y')
sig['DIFERENCIA_HORAS'] = ((sig['HORA_FIN'] - sig['HORA_INICIO']).dt.total_seconds() / 3600).round(2)
sig['LONGITUD_KM'] = sig['KM_TOTAL'].round(2)

# ---------- Resumen por placa (usa las columnas datetime originales, antes de formatear a texto) ----------
resumen = sig.groupby('PLACA').agg(
    VIAJES=('N', 'max'),
    KM_TOTAL_VENTANA=('LONGITUD_KM', 'sum'),
    HORAS_TOTAL_VENTANA=('DIFERENCIA_HORAS', 'sum'),
    PRIMER_INICIO=('HORA_INICIO', 'min'),
    ULTIMO_FIN=('HORA_FIN', 'max'),
    VIAJES_CORTADOS_500M=('CORTADO_POR_500M', 'sum'),
    MINUTOS_DETENIDO_TOTAL=('MINUTOS_DETENIDO', 'sum'),
).reset_index().sort_values('KM_TOTAL_VENTANA', ascending=False)
resumen['KM_TOTAL_VENTANA'] = resumen['KM_TOTAL_VENTANA'].round(2)
resumen['HORAS_TOTAL_VENTANA'] = resumen['HORAS_TOTAL_VENTANA'].round(2)
resumen['MINUTOS_DETENIDO_TOTAL'] = resumen['MINUTOS_DETENIDO_TOTAL'].round(1)
resumen['PRIMER_INICIO'] = resumen['PRIMER_INICIO'].dt.strftime('%d/%m/%Y %H:%M:%S')
resumen['ULTIMO_FIN'] = resumen['ULTIMO_FIN'].dt.strftime('%d/%m/%Y %H:%M:%S')

# ---------- Formatear fechas a texto DESPUES de calcular el resumen ----------
sig['FECHA_HORA_INICIO'] = sig['HORA_INICIO'].dt.strftime('%d/%m/%Y %H:%M:%S')
sig['FECHA_HORA_FIN'] = sig['HORA_FIN'].dt.strftime('%d/%m/%Y %H:%M:%S')
sig['CORTADO_POR_500M'] = sig['CORTADO_POR_500M'].map({True: 'SI', False: 'NO'})

detalle = sig[['N', 'DIA', 'PLACA', 'FECHA_HORA_INICIO', 'FECHA_HORA_FIN', 'DIFERENCIA_HORAS',
               'LONGITUD_KM', 'TRAMAS', 'RUIDO_DESCARTADO', 'SALTOS_DESCARTADOS',
               'PROYECCIONES_APLICADAS', 'CORTADO_POR_500M', 'MINUTOS_DETENIDO', 'TRAMAS_ORIGINALES']].copy()
detalle.columns = ['N', 'DIA', 'PLACA', 'FECHA HORA INICIO', 'FECHA HORA FIN', 'DIFERENCIA TIEMPO (Horas)',
                    'LONGITUD (KM)', 'TRAMAS_GPS', 'SEGMENTOS_RUIDO_DESCARTADOS', 'SALTOS_IMPOSIBLES_DESCARTADOS',
                    'PROYECCIONES_A_RUTA_APLICADAS', 'CORTADO_POR_EXCEDER_500M_DE_RUTA', 'MINUTOS_DETENIDO_EXCLUIDOS',
                    'TRAMAS_GPS_ORIGINALES_ANTES_DEL_CORTE']

leeme = pd.DataFrame({'HOJA': ['RESUMEN_POR_PLACA', 'DETALLE_VIAJES'],
    'DESCRIPCION': [
    f'Total de vehiculos con al menos 1 viaje significativo entre 07:00 y 08:00 del 01-jul-2026: {resumen.shape[0]}.',
    (f'Detalle viaje por viaje, SOLO ventana 07:00-08:00 del 01-jul-2026. Ajustes respecto a la version de dia completo (v2): '
     f'(1) PROYECCION A LA RUTA (snapping): cada trama se proyecta al punto mas cercano de la geometria real de su ruta '
     f'(misma fuente que _recalc). Si la proyeccion supera 500m, el viaje se corta ahi (columna CORTADO_POR_EXCEDER_500M_DE_RUTA=SI, '
     f'FECHA HORA FIN / DIFERENCIA TIEMPO / TRAMAS_GPS reflejan solo hasta el corte). Si es <=500m, se usa el punto proyectado '
     f'para el calculo de distancia entre tramas consecutivas -- elimina el ruido de zigzag perpendicular a la ruta. '
     f'PROYECCIONES_A_RUTA_APLICADAS = cuantas tramas de ese viaje fueron efectivamente movidas al proyectar (referencia). '
     f'(2) FILTRO DE PARADAS: tramas consecutivas que se mantienen a <=20m de un punto ancla durante >=30 minutos se consideran '
     f'vehiculo detenido -- su desplazamiento interno NO se suma a la distancia (columna MINUTOS_DETENIDO_EXCLUIDOS). '
     f'(3) Se mantienen de la v2: piso de 100m por segmento (SEGMENTOS_RUIDO_DESCARTADOS) y techo de 1km / salto imposible '
     f'(SALTOS_IMPOSIBLES_DESCARTADOS), ambos sobre la distancia entre tramas ya proyectadas. '
     f'Del total bruto de {total_bruto:,} agrupaciones por FECHORA_INI_VIAJE en la ventana, se descartaron {descartados_degenerados:,} '
     f'fragmentos degenerados (1 sola trama y/o menos de 0.05 km neto). Quedan {len(detalle):,} viajes significativos.'),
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
print(f'Total bruto (agrupaciones por FECHORA_INI_VIAJE en la ventana): {total_bruto:,}')
print(f'Descartados (fragmentos degenerados, 1 trama y/o <0.05km neto): {descartados_degenerados:,}')
print(f'Viajes significativos incluidos en el Excel: {len(detalle):,}')
print(f'Vehiculos distintos con viajes en la ventana: {resumen.shape[0]:,}')
print(f'Viajes cortados por exceder 500m de la ruta: {int(sig["CORTADO_POR_500M"].eq("SI").sum())}')
print(f'Viajes con minutos de parada excluidos: {int((sig["MINUTOS_DETENIDO"]>0).sum())}')
print()
print('Top 10 vehiculos con mas KM en la ventana 07-08:')
print(resumen.head(10).to_string(index=False))
