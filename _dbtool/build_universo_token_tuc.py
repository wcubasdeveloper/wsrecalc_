import re
import pandas as pd
from datetime import date, timedelta
from openpyxl.styles import PatternFill, Font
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

b = parse_blocks('_dbtool/universo_token_tuc_03jun_02jul.out')
flota, actividad = b

flota = flota.drop_duplicates(subset=['PLACA'])  # 1 placa = 1 empresa/ruta segun padron
actividad['FECHA_SERVICIO'] = actividad['FECHA_SERVICIO'].astype(str)

dias = [(date(2026, 6, 3) + timedelta(days=i)).isoformat() for i in range((date(2026, 7, 2) - date(2026, 6, 3)).days + 1)]
TOTAL_DIAS = len(dias)

act_by_placa_dia = {(r.PLACA, r.FECHA_SERVICIO): (r.SERVICIOS, r.KM) for r in actividad.itertuples(index=False)}
act_por_placa = actividad.groupby('PLACA').agg(
    DIAS_CON_TRANSMISION=('FECHA_SERVICIO', 'nunique'),
    SERVICIOS_TOTAL=('SERVICIOS', 'sum'),
    KM_TOTAL=('KM', 'sum'),
    PRIMERA_FECHA=('FECHA_SERVICIO', 'min'),
    ULTIMA_FECHA=('FECHA_SERVICIO', 'max'),
).reset_index()

det_placa = flota.merge(act_por_placa, on='PLACA', how='left')
det_placa['DIAS_CON_TRANSMISION'] = det_placa['DIAS_CON_TRANSMISION'].fillna(0).astype(int)
det_placa['SERVICIOS_TOTAL'] = det_placa['SERVICIOS_TOTAL'].fillna(0).astype(int)
det_placa['KM_TOTAL'] = det_placa['KM_TOTAL'].fillna(0).round(2)
det_placa['DIAS_SIN_TRANSMISION'] = TOTAL_DIAS - det_placa['DIAS_CON_TRANSMISION']

def categoria(d):
    if d['DIAS_CON_TRANSMISION'] == 0:
        return 'NUNCA_TRANSMITIO'
    if d['DIAS_CON_TRANSMISION'] < TOTAL_DIAS:
        return 'TRANSMITIO_PARCIAL'
    return 'TRANSMITIO_TODOS_LOS_DIAS'
det_placa['CATEGORIA'] = det_placa.apply(categoria, axis=1)
det_placa = det_placa[['RUC', 'EMPRESA', 'CODIGO_RUTA', 'PLACA', 'DIAS_CON_TRANSMISION', 'DIAS_SIN_TRANSMISION',
                        'SERVICIOS_TOTAL', 'KM_TOTAL', 'PRIMERA_FECHA', 'ULTIMA_FECHA', 'CATEGORIA']]
det_placa = det_placa.sort_values(['CATEGORIA', 'KM_TOTAL'], ascending=[True, False])

# Resumen por empresa
resumen_emp = det_placa.groupby(['RUC', 'EMPRESA']).agg(
    FLOTA_AUTORIDAD=('PLACA', 'nunique'),
    PLACAS_QUE_TRANSMITIERON=('DIAS_CON_TRANSMISION', lambda s: (s > 0).sum()),
    PLACAS_NUNCA_TRANSMITIERON=('DIAS_CON_TRANSMISION', lambda s: (s == 0).sum()),
    PLACAS_TODOS_LOS_DIAS=('DIAS_CON_TRANSMISION', lambda s: (s == TOTAL_DIAS).sum()),
    KM_TOTAL=('KM_TOTAL', 'sum'),
).reset_index()
resumen_emp['KM_TOTAL'] = resumen_emp['KM_TOTAL'].round(2)
resumen_emp['PCT_PLACAS_QUE_TRANSMITIERON'] = (resumen_emp['PLACAS_QUE_TRANSMITIERON'] / resumen_emp['FLOTA_AUTORIDAD'] * 100).round(1)
resumen_emp = resumen_emp.sort_values('PLACAS_NUNCA_TRANSMITIERON', ascending=False)

# Resumen por empresa: transmision NINGUNA / PARCIAL / COMPLETA (conteo y % explicitos de las 3 categorias)
resumen_transmision = det_placa.groupby(['RUC', 'EMPRESA']).agg(
    FLOTA_AUTORIDAD=('PLACA', 'nunique'),
    PLACAS_NINGUNA=('CATEGORIA', lambda s: (s == 'NUNCA_TRANSMITIO').sum()),
    PLACAS_PARCIAL=('CATEGORIA', lambda s: (s == 'TRANSMITIO_PARCIAL').sum()),
    PLACAS_COMPLETA=('CATEGORIA', lambda s: (s == 'TRANSMITIO_TODOS_LOS_DIAS').sum()),
).reset_index()
resumen_transmision['PCT_NINGUNA'] = (resumen_transmision['PLACAS_NINGUNA'] / resumen_transmision['FLOTA_AUTORIDAD'] * 100).round(1)
resumen_transmision['PCT_PARCIAL'] = (resumen_transmision['PLACAS_PARCIAL'] / resumen_transmision['FLOTA_AUTORIDAD'] * 100).round(1)
resumen_transmision['PCT_COMPLETA'] = (resumen_transmision['PLACAS_COMPLETA'] / resumen_transmision['FLOTA_AUTORIDAD'] * 100).round(1)
resumen_transmision = resumen_transmision[['RUC', 'EMPRESA', 'FLOTA_AUTORIDAD',
    'PLACAS_NINGUNA', 'PCT_NINGUNA', 'PLACAS_PARCIAL', 'PCT_PARCIAL', 'PLACAS_COMPLETA', 'PCT_COMPLETA']]
resumen_transmision = resumen_transmision.sort_values('PCT_NINGUNA', ascending=False)

# Detalle por placa+dia, SOLO para placas con huecos (nunca o parcial) -- las 100% completas ya se ven en DETALLE_PLACA
placas_con_hueco = det_placa[det_placa['CATEGORIA'] != 'TRANSMITIO_TODOS_LOS_DIAS']
filas_dia = []
for row in placas_con_hueco.itertuples(index=False):
    for d in dias:
        srv, km = act_by_placa_dia.get((row.PLACA, d), (0, 0))
        filas_dia.append([row.RUC, row.EMPRESA, row.CODIGO_RUTA, row.PLACA, d, 'SI' if srv > 0 else 'NO', srv, km])
det_dia = pd.DataFrame(filas_dia, columns=['RUC', 'EMPRESA', 'CODIGO_RUTA', 'PLACA', 'FECHA', 'TRANSMITIO', 'SERVICIOS', 'KM'])

total_flota = len(det_placa)
resumen_general = pd.DataFrame([{
    'INDICADOR': 'Periodo', 'VALOR': '03 jun - 02 jul 2026 (primera armada)'
}, {
    'INDICADOR': 'Empresas con TOKEN vigente (posibilidad tecnica de enviar)', 'VALOR': resumen_emp.shape[0]
}, {
    'INDICADOR': 'Universo de PLACAS autorizadas (TUC vigente) de esas empresas', 'VALOR': total_flota
}, {
    'INDICADOR': 'Placas que transmitieron al menos 1 dia', 'VALOR': int((det_placa['CATEGORIA'] != 'NUNCA_TRANSMITIO').sum())
}, {
    'INDICADOR': 'Placas que NUNCA transmitieron (tenian token+TUC pero 0 dias)', 'VALOR': int((det_placa['CATEGORIA'] == 'NUNCA_TRANSMITIO').sum())
}, {
    'INDICADOR': 'Placas que transmitieron TODOS los dias del rango (30/30)', 'VALOR': int((det_placa['CATEGORIA'] == 'TRANSMITIO_TODOS_LOS_DIAS').sum())
}, {
    'INDICADOR': 'Placas con transmision PARCIAL (huecos)', 'VALOR': int((det_placa['CATEGORIA'] == 'TRANSMITIO_PARCIAL').sum())
}, {
    'INDICADOR': 'KM total acumulado por el universo', 'VALOR': round(det_placa['KM_TOTAL'].sum(), 2)
}])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN',
    'RESUMEN_EMPRESA',
    'RESUMEN_TRANSMISION_EMPRESA',
    'DETALLE_PLACA',
    'DETALLE_PLACA_DIA'],
    'DESCRIPCION': [
    'Indicadores generales del universo: empresas con TOKEN vigente (GPS_EMP_TRANSPORTE_TOKEN) interseccion con placas de TUC vigente (TM_VEHICULO+TR_EMPRESA_RUTA+TM_TARJETA_CIRCULACION). Periodo 03 jun - 02 jul 2026.',
    'Una fila por empresa: flota autorizada, cuantas placas transmitieron vs nunca, cuantas transmitieron TODOS los dias, y KM total.',
    'Una fila por empresa/operador: desglose explicito de PLACAS_NINGUNA (0 dias transmitidos) / PLACAS_PARCIAL (algunos dias) / PLACAS_COMPLETA (los 30 dias), con su % respecto a la flota autorizada de esa empresa.',
    'Una fila por placa (universo completo): dias con/sin transmision, servicios, KM, primera/ultima fecha de transmision, y categoria (NUNCA_TRANSMITIO / TRANSMITIO_PARCIAL / TRANSMITIO_TODOS_LOS_DIAS).',
    'Detalle dia por dia (1 fila = 1 placa + 1 dia) SOLO para las placas con huecos (NUNCA_TRANSMITIO o TRANSMITIO_PARCIAL) -- las placas que transmitieron los 30 dias completos no se explotan aqui (ya se ven en DETALLE_PLACA) para mantener el archivo manejable. Columna TRANSMITIO indica SI/NO por ese dia.'
    ]})

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/UNIVERSO_TOKEN_TUC_03jun_02jul.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen_general.to_excel(xw, index=False, sheet_name='RESUMEN')
    resumen_emp.to_excel(xw, index=False, sheet_name='RESUMEN_EMPRESA')
    resumen_transmision.to_excel(xw, index=False, sheet_name='RESUMEN_TRANSMISION_EMPRESA')
    det_placa.to_excel(xw, index=False, sheet_name='DETALLE_PLACA')
    det_dia.to_excel(xw, index=False, sheet_name='DETALLE_PLACA_DIA')

import openpyxl
wb = openpyxl.load_workbook(dest)
green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
yellow = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

ws = wb['DETALLE_PLACA']
nrows, ncols = det_placa.shape
last_col = openpyxl.utils.get_column_letter(ncols)
tbl = Table(displayName='TBL_DETALLE_PLACA', ref=f'A1:{last_col}{nrows+1}')
tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws.add_table(tbl)
cat_col = list(det_placa.columns).index('CATEGORIA') + 1
for row in range(2, ws.max_row + 1):
    cat = ws.cell(row=row, column=cat_col).value
    fill = red if cat == 'NUNCA_TRANSMITIO' else (yellow if cat == 'TRANSMITIO_PARCIAL' else green)
    ws.cell(row=row, column=cat_col).fill = fill

if len(det_dia) > 0:
    ws2 = wb['DETALLE_PLACA_DIA']
    nrows2, ncols2 = det_dia.shape
    last_col2 = openpyxl.utils.get_column_letter(ncols2)
    tbl2 = Table(displayName='TBL_DETALLE_PLACA_DIA', ref=f'A1:{last_col2}{nrows2+1}')
    tbl2.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws2.add_table(tbl2)

ws3 = wb['RESUMEN_TRANSMISION_EMPRESA']
nrows3, ncols3 = resumen_transmision.shape
last_col3 = openpyxl.utils.get_column_letter(ncols3)
tbl3 = Table(displayName='TBL_RESUMEN_TRANSMISION', ref=f'A1:{last_col3}{nrows3+1}')
tbl3.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws3.add_table(tbl3)
col_ninguna = list(resumen_transmision.columns).index('PCT_NINGUNA') + 1
col_parcial = list(resumen_transmision.columns).index('PCT_PARCIAL') + 1
col_completa = list(resumen_transmision.columns).index('PCT_COMPLETA') + 1
bold = Font(bold=True)
for row in range(2, ws3.max_row + 1):
    ws3.cell(row=row, column=col_ninguna).fill = red
    ws3.cell(row=row, column=col_parcial).fill = yellow
    ws3.cell(row=row, column=col_completa).fill = green

wb.save(dest)

print('creado', dest)
print(resumen_general.to_string(index=False))
print('\nTop 10 empresas con mas placas que nunca transmitieron:')
print(resumen_emp[['RUC','EMPRESA','FLOTA_AUTORIDAD','PLACAS_NUNCA_TRANSMITIERON','PCT_PLACAS_QUE_TRANSMITIERON']].head(10).to_string(index=False))
print('\nFilas DETALLE_PLACA_DIA (solo placas con huecos):', len(det_dia))
