import re
import pandas as pd
from openpyxl.worksheet.table import Table, TableStyleInfo

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip():
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')] if ' | ' in hdr else [hdr.strip()]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if lines[k].strip():
                    rows.append([c.strip() for c in lines[k].split(' | ')] if ' | ' in lines[k] else [lines[k].strip()])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/casos_1despacho_multiviaje_rangos.out')
r1, r1_tot, r1_tope, r2, r2_tot, r2_tope, r3, r3_tot, r3_tope, detalle = b

rangos = [
    ('03 jun - 13 jun', r1, r1_tot, r1_tope, 'RUTA_03jun_13jun'),
    ('13 jun - 23 jun', r2, r2_tot, r2_tope, 'RUTA_13jun_23jun'),
    ('13 jun - 01 jul', r3, r3_tot, r3_tope, 'RUTA_13jun_01jul'),
]

resumen_rows = []
for nombre, df, tot, tope, _ in rangos:
    df = df.sort_values('KM_PERDIDO_TOTAL', ascending=False)
    total_serv = int(tot.iloc[0, 0])
    con_tope = int(tope.iloc[0, 0])
    resumen_rows.append([
        nombre, total_serv, con_tope, round(con_tope / total_serv * 100, 2) if total_serv else 0,
        len(df), int(df['SERVICIOS_AFECTADOS'].sum()), int(df['PLACAS_AFECTADAS'].sum()),
        round(df['KM_REAL_TOTAL'].sum(), 2), round(df['KM_APROBADO_TOTAL'].sum(), 2), round(df['KM_PERDIDO_TOTAL'].sum(), 2)
    ])
resumen = pd.DataFrame(resumen_rows, columns=[
    'RANGO', 'TOTAL_SERVICIOS_PERIODO', 'SERVICIOS_CON_TOPE_APLICADO', 'PCT_SERVICIOS_CON_TOPE',
    'RUTAS_AFECTADAS', 'SERVICIOS_AFECTADOS', 'PLACAS_AFECTADAS', 'KM_REAL_TOTAL', 'KM_APROBADO_TOTAL', 'KM_PERDIDO_TOTAL'
])

detalle = detalle.sort_values('KM_PERDIDO', ascending=False)

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_RANGOS',
    'RUTA_03jun_13jun', 'RUTA_13jun_23jun', 'RUTA_13jun_01jul',
    'DETALLE_03jun_01jul'],
    'DESCRIPCION': [
    'Comparativo de los 3 rangos solicitados: total de servicios, cuantos cayeron en el tope ruta+2km, y el KM perdido por rango.',
    'Casuistica "1 despacho = varios viajes" agregada por ruta, SOLO para el corte 03 jun al 13 jun.',
    'Igual, para el corte 13 jun al 23 jun.',
    'Igual, para el corte 13 jun al 01 jul.',
    'Detalle a nivel de servicio (1 fila = 1 viaje afectado) para TODO el rango 03 jun - 01 jul, en formato de Tabla de Excel: usa el filtro de la columna FECHA_SERVICIO para acotar a cualquier rango propio, sin depender de que se genere una pestaña nueva por cada corte.'
    ]})

dest = 'recursos/DESPACHO_MULTIVIAJE_POR_RANGO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_RANGOS')
    for nombre, df, tot, tope, sheet in rangos:
        df.sort_values('KM_PERDIDO_TOTAL', ascending=False).to_excel(xw, index=False, sheet_name=sheet)
    detalle.to_excel(xw, index=False, sheet_name='DETALLE_03jun_01jul')

# Convertir la hoja de detalle en una Tabla de Excel real (autofiltro nativo por columna, incl. FECHA_SERVICIO)
import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb['DETALLE_03jun_01jul']
nrows, ncols = detalle.shape
last_col = openpyxl.utils.get_column_letter(ncols)
tbl = Table(displayName='TBL_DESPACHO_MULTIVIAJE', ref=f'A1:{last_col}{nrows+1}')
tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws.add_table(tbl)
wb.save(dest)

print('creado', dest)
print(resumen.to_string(index=False))
