"""
INSUMO_DASHBOARD_GPS_v2.xlsx -- mismo formato que el original (INSUMO_DASHBOARD_GPS.xlsx,
que cubria 18-24 jun 2026), pero para el rango 25-jun al 01-jul-2026 (siguiente semana).
Fuente: SICM_VEHICULO_MONITOREO (catalogo) y SICM_VEHICULO_TRANSMISIONES (posteos crudos),
PROD. Todo ya exportado a CSV (solo lectura), este script solo arma el Excel.
"""
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

DEST = '_dbtool/INSUMO_DASHBOARD_GPS_v2.xlsx'

fact_dia = pd.read_csv('_dbtool/_tmp_v2_fact_transmision_dia_b1.csv')
fact_dia['DIA'] = pd.to_datetime(fact_dia['DIA']).dt.strftime('%Y-%m-%d')

fact_ruta = pd.read_csv('_dbtool/_tmp_v2_fact_posteos_dia_ruta.csv')
fact_ruta['DIA'] = pd.to_datetime(fact_ruta['DIA']).dt.strftime('%Y-%m-%d')

fact_veh = pd.read_csv('_dbtool/_tmp_v2_fact_posteos_dia_vehiculo.csv')
fact_veh['DIA'] = pd.to_datetime(fact_veh['DIA']).dt.strftime('%Y-%m-%d')

dim_mon = pd.read_csv('_dbtool/_tmp_v2_dim_monitoreo.csv')
muestra = pd.read_csv('_dbtool/_tmp_v2_muestra_posteos.csv')

CATALOGO = len(dim_mon)
ACTIVOS = (dim_mon['ID_ESTADO'] == 1).sum()
PLACAS_TRANSMITIERON = 9995
RUTAS_TRANSMISION = 215
POSTEOS_TOTALES = int(fact_dia['POSTEOS'].sum())
PCT_COBERTURA = round(PLACAS_TRANSMITIERON / ACTIVOS * 100, 1)

leeme = pd.DataFrame({'HOJA': ['(periodo)', '(fuente)', 'COBERTURA', 'DIM_MONITOREO', 'FACT_TRANSMISION_DIA',
                                'FACT_POSTEOS_DIA_RUTA', 'FACT_POSTEOS_DIA_VEHICULO', 'MUESTRA_POSTEOS', '(nota cruda)'],
    'DESCRIPCION': [
    'Data GPS del 2026-06-25 al 2026-07-01 (7 dias). Version 2 -- continua la semana del INSUMO_DASHBOARD_GPS.xlsx original (18-24 jun 2026).',
    'Tablas SICM_VEHICULO_MONITOREO (catalogo+ultima posicion) y SICM_VEHICULO_TRANSMISIONES (posteos crudos).',
    'KPIs de cobertura: catalogo vs activos vs los que realmente transmitieron.',
    'Catalogo de unidades GPS: PLACA, IMEI, RUC, RUTA, estado, ultimo track, origen. Dimension (snapshot actual, no depende del periodo).',
    'HECHO por DIA: posteos, placas activas, rutas, viajes, velocidad prom, delay prom de registro.',
    'HECHO por DIA x RUTA: posteos, placas, viajes, velocidad prom. (derivado)',
    'HECHO por DIA x PLACA: posteos, viajes, vel prom/max, delay prom. Grano fino por unidad.',
    'Muestra de posteos CRUDOS (lat/lon, velocidad) del 01-jul-2026 y varias rutas, para mapas. 150,000 filas (limite practico para Excel).',
    f'La data cruda completa de la semana son ~{POSTEOS_TOTALES/1e6:.0f}M filas: no entra en Excel. Para mapas a gran escala, conectar Power BI directo a Oracle o exportar CSV por dia/ruta.',
    ]})

dashboards = pd.DataFrame({
    'DASHBOARD_SUGERIDO': [
        'Volumen de posteos GPS por dia (tendencia de transmision)',
        'Cobertura: vehiculos transmitiendo vs catalogo activo (gauge / %)',
        'Posteos y placas por ruta (que rutas transmiten mas/menos)',
        'Delay de registro por dia/ruta (calidad de transmision; alertar >20 min)',
        'Velocidad promedio/maxima por ruta y vehiculo (deteccion de anomalias)',
        'Mapa de calor de posteos (lat/lon) con la hoja MUESTRA_POSTEOS',
        'Ranking de vehiculos por nro de posteos / viajes',
    ],
    'CAMPOS_CLAVE': [
        'FACT_TRANSMISION_DIA[DIA, POSTEOS]',
        'COBERTURA + FACT_POSTEOS_DIA_VEHICULO[PLACA] vs DIM_MONITOREO',
        'FACT_POSTEOS_DIA_RUTA[RUTA, POSTEOS, PLACAS]',
        'FACT_*_DIA*[DELAY_PROM_MIN]',
        'FACT_POSTEOS_DIA_VEHICULO[VEL_PROM, VEL_MAX] / FACT_POSTEOS_DIA_RUTA[VEL_PROM]',
        'MUESTRA_POSTEOS[LATITUD, LONGITUD, VELOCIDAD]',
        'FACT_POSTEOS_DIA_VEHICULO[PLACA, POSTEOS, VIAJES]',
    ]})

cobertura = pd.DataFrame({
    'METRICA': ['Vehiculos en catalogo (SICM_VEHICULO_MONITOREO)', 'Vehiculos activos (ID_ESTADO=1)',
                'Vehiculos que transmitieron 25jun-01jul', '% cobertura (transmitieron / activos)',
                'Posteos totales 25jun-01jul', 'Rutas con transmision'],
    'VALOR': [CATALOGO, ACTIVOS, PLACAS_TRANSMITIERON, PCT_COBERTURA, POSTEOS_TOTALES, RUTAS_TRANSMISION],
})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    dashboards.to_excel(xw, index=False, sheet_name='DASHBOARDS_SUGERIDOS')
    cobertura.to_excel(xw, index=False, sheet_name='COBERTURA')
    dim_mon.to_excel(xw, index=False, sheet_name='DIM_MONITOREO')
    fact_dia.to_excel(xw, index=False, sheet_name='FACT_TRANSMISION_DIA')
    fact_ruta.to_excel(xw, index=False, sheet_name='FACT_POSTEOS_DIA_RUTA')
    fact_veh.to_excel(xw, index=False, sheet_name='FACT_POSTEOS_DIA_VEHICULO')
    muestra.to_excel(xw, index=False, sheet_name='MUESTRA_POSTEOS')

import openpyxl
wb = openpyxl.load_workbook(DEST)

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['DASHBOARDS_SUGERIDOS'], *dashboards.shape, 'TBL_DASH')
add_table(wb['COBERTURA'], *cobertura.shape, 'TBL_COB')
add_table(wb['FACT_TRANSMISION_DIA'], *fact_dia.shape, 'TBL_FACTDIA')

for sheet in ['LEEME', 'DASHBOARDS_SUGERIDOS', 'COBERTURA', 'DIM_MONITOREO', 'FACT_TRANSMISION_DIA',
              'FACT_POSTEOS_DIA_RUTA', 'FACT_POSTEOS_DIA_VEHICULO', 'MUESTRA_POSTEOS']:
    ws = wb[sheet]
    for col_i in range(1, ws.max_column + 1):
        ws.cell(row=1, column=col_i).fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
        ws.cell(row=1, column=col_i).font = Font(bold=True, color='FFFFFF')

wb.save(DEST)
print('Creado:', DEST)
print()
print(cobertura.to_string(index=False))
print()
print(fact_dia.to_string(index=False))
