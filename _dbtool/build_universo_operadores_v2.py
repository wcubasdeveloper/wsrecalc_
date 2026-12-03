import re
import pandas as pd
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

b = parse_blocks('_dbtool/universo_operadores_subsidio_v2.out')
resumen_cat, detalle = b

total_empresas = int(detalle.shape[0])
se_acogio = int((detalle['CATEGORIA'] == 'SE_ACOGIO_AL_SUBSIDIO').sum())
transmitio_0km = int((detalle['CATEGORIA'] == 'TRANSMITIO_PERO_0_KM').sum())
nunca = int((detalle['CATEGORIA'] == 'NUNCA_TRANSMITIO').sum())

resumen = pd.DataFrame([{
    'INDICADOR': 'Periodo analizado', 'VALOR': '03 jun - 07 jul 2026 (todo lo cargado en PROD)'
}, {
    'INDICADOR': 'Universo total de operadores (RUC con flota autoritativa activa: GPS_EMP_TRANSPORTE_TOKEN vigente (ID_ESTADO=1 y no vencido por fecha))', 'VALOR': total_empresas
}, {
    'INDICADOR': 'SE ACOGIERON al subsidio (KM > 0 en el periodo)', 'VALOR': f'{se_acogio}  ({round(se_acogio/total_empresas*100,1)}%)'
}, {
    'INDICADOR': 'Transmitieron pero con 0 KM contabilizado (ej. caso Consorcio Briza)', 'VALOR': f'{transmitio_0km}  ({round(transmitio_0km/total_empresas*100,1)}%)'
}, {
    'INDICADOR': 'NUNCA transmitieron en el periodo (0 filas en SICM_KM_SERVICIO_RECALC)', 'VALOR': f'{nunca}  ({round(nunca/total_empresas*100,1)}%)'
}, {
    'INDICADOR': 'NO se acogieron al subsidio en total (0 KM + nunca transmitieron)', 'VALOR': f'{transmitio_0km + nunca}  ({round((transmitio_0km+nunca)/total_empresas*100,1)}%)'
}, {
    'INDICADOR': 'KM total acumulado por el universo en el periodo', 'VALOR': round(detalle['KM_TOTAL'].sum(), 2)
}])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN',
    'DETALLE_OPERADORES'],
    'DESCRIPCION': [
    'Universo total de operadores con token/flota autorizada activa en produccion (padron TM_VEHICULO+TR_EMPRESA_RUTA+TM_TARJETA_CIRCULACION), vs cuantos efectivamente se acogieron al subsidio (tuvieron KM>0) vs cuantos no, y por que (nunca transmitieron vs transmitieron pero con 0 km, tipo Consorcio Briza). Periodo: 03 jun - 07 jul 2026.',
    'Detalle por operador (RUC): flota segun padron, placas que transmitieron, servicios, KM total, y su categoria (SE_ACOGIO_AL_SUBSIDIO / TRANSMITIO_PERO_0_KM / NUNCA_TRANSMITIO). Formato de Tabla de Excel con autofiltro.'
    ]})

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/UNIVERSO_OPERADORES_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    detalle.to_excel(xw, index=False, sheet_name='DETALLE_OPERADORES')

import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb['DETALLE_OPERADORES']
nrows, ncols = detalle.shape
last_col = openpyxl.utils.get_column_letter(ncols)
tbl = Table(displayName='TBL_UNIVERSO_OPERADORES', ref=f'A1:{last_col}{nrows+1}')
tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws.add_table(tbl)

# Colorear filas por categoria: verde = se acogio, amarillo = transmitio 0km, rojo = nunca transmitio
green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
yellow = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
cat_col = list(detalle.columns).index('CATEGORIA') + 1
for row in range(2, ws.max_row + 1):
    cat = ws.cell(row=row, column=cat_col).value
    fill = green if cat == 'SE_ACOGIO_AL_SUBSIDIO' else (yellow if cat == 'TRANSMITIO_PERO_0_KM' else red)
    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).fill = fill
wb.save(dest)

print('creado', dest)
print(resumen.to_string(index=False))
print('\nTop 10 empresas que NO se acogieron (nunca transmitieron), por flota:')
print(detalle[detalle['CATEGORIA']=='NUNCA_TRANSMITIO'].sort_values('FLOTA_AUTORIDAD', ascending=False)[['RUC','EMPRESA','FLOTA_AUTORIDAD']].head(10).to_string(index=False))
print('\nEmpresas que transmitieron pero con 0 km (tipo Briza):')
print(detalle[detalle['CATEGORIA']=='TRANSMITIO_PERO_0_KM'][['RUC','EMPRESA','FLOTA_AUTORIDAD','SERVICIOS']].to_string(index=False))
