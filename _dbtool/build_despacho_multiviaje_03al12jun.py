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

b = parse_blocks('_dbtool/casos_1despacho_multiviaje_03al12jun.out')
ruta, tot_periodo, tot_tope, detalle = b
ruta = ruta.sort_values('KM_PERDIDO_TOTAL', ascending=False)
detalle = detalle.sort_values('KM_PERDIDO', ascending=False)

total_servicios = int(tot_periodo.iloc[0, 0])
total_con_tope = int(tot_tope.iloc[0, 0])

resumen = pd.DataFrame([{
    'INDICADOR': 'Rango', 'VALOR': '03 jun - 12 jun 2026'
}, {
    'INDICADOR': 'Fuente', 'VALOR': 'V_SICM_KM_SERVICIO_RECALC (solo vehiculos programados)'
}, {
    'INDICADOR': 'Total servicios en el periodo (vista)', 'VALOR': total_servicios
}, {
    'INDICADOR': 'Servicios con tope aplicado (KM_COMERCIALES > KM_RUTA_SENTIDO + 2 km)', 'VALOR': total_con_tope
}, {
    'INDICADOR': '% de servicios con tope aplicado', 'VALOR': round(total_con_tope / total_servicios * 100, 2) if total_servicios else 0
}, {
    'INDICADOR': 'Rutas afectadas', 'VALOR': ruta['CODIGO_RUTA'].nunique()
}, {
    'INDICADOR': 'Operadores afectados', 'VALOR': ruta['RUC_EMPRESA'].nunique()
}, {
    'INDICADOR': 'Placas afectadas', 'VALOR': detalle['PLACA'].nunique()
}, {
    'INDICADOR': 'KM real acumulado en esos servicios (KM_COMERCIALES)', 'VALOR': round(ruta['KM_REAL_TOTAL'].sum(), 2)
}, {
    'INDICADOR': 'KM efectivamente aprobado (KM_COMERCIALES_APROBADO, con tope)', 'VALOR': round(ruta['KM_APROBADO_TOTAL'].sum(), 2)
}, {
    'INDICADOR': 'KM PERDIDO total por el tope en el periodo', 'VALOR': round(ruta['KM_PERDIDO_TOTAL'].sum(), 2)
}, {
    'INDICADOR': 'Monto APROBADO total (S/.) — factor por CARROCERIA_SUBSIDIO x KM_APROBADO', 'VALOR': round(detalle['MONTO_APROBADO_SOLES'].sum(), 2)
}, {
    'INDICADOR': 'Factores usados (S//km)', 'VALOR': 'MINIBUS=0.4  MICROBUS=0.3  OMNIBUS=0.5'
}])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN',
    'POR_RUTA',
    'DETALLE'],
    'DESCRIPCION': [
    'Resumen ejecutivo del corte 03 jun - 12 jun 2026, fuente V_SICM_KM_SERVICIO_RECALC (solo vehiculos programados esos dias).',
    'Casuistica "1 despacho = varios viajes" agregada por operador+ruta: cuantos servicios/placas/dias afectados y cuanto KM se perdio por el tope (KM_RUTA_SENTIDO + 2 km).',
    'Detalle a nivel de servicio (1 fila = 1 viaje afectado): KM real vs KM aprobado, VECES_LARGO_RUTA, y las 2 columnas nuevas: CARROCERIA_SUBSIDIO y MONTO_APROBADO_SOLES (= KM_APROBADO x factor S//km segun tipo de carroceria: MINIBUS 0.4, MICROBUS 0.3, OMNIBUS 0.5). Formato de Tabla de Excel con autofiltro.'
    ]})

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/DESPACHO_MULTIVIAJE_POR_RANGO_03jun_12jun_CON_MONTO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    ruta.to_excel(xw, index=False, sheet_name='POR_RUTA')
    detalle.to_excel(xw, index=False, sheet_name='DETALLE')

import openpyxl
wb = openpyxl.load_workbook(dest)
ws = wb['DETALLE']
nrows, ncols = detalle.shape
last_col = openpyxl.utils.get_column_letter(ncols)
tbl = Table(displayName='TBL_DESPACHO_MULTIVIAJE_03_12', ref=f'A1:{last_col}{nrows+1}')
tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws.add_table(tbl)
wb.save(dest)

print('creado', dest)
print(resumen.to_string(index=False))
print('\nMonto aprobado por tipo de carroceria:')
print(detalle.groupby('CARROCERIA_SUBSIDIO')['MONTO_APROBADO_SOLES'].sum().round(2).to_string())
print('\nTop 8 rutas por KM perdido:')
print(ruta[['RUC_EMPRESA','OPERADOR','CODIGO_RUTA','SERVICIOS_AFECTADOS','KM_PERDIDO_TOTAL']].head(8).to_string(index=False))
