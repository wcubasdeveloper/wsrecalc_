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

b = parse_blocks('_dbtool/proveedores_gps_universo.out')
tokens, actividad = b

# Normalizacion de nombre de proveedor (texto libre, sin catalogo formal -> agrupacion manual por patrones)
RULES = [
    (r'ABEXA', 'ABEXA'),
    (r'TELEMATIX', 'TELEMATIX'),
    (r'STRONG.?TRACK|RONG TRACK', 'STRONG TRACK'),
    (r'SIT.?EXPRES', 'SIT EXPRESS'),
    (r'TIDY', 'TIDY COMPANY'),
    (r'GYZ.?TEC', 'GYZTEC'),
    (r'LECOM', 'LECOMPERU'),
    (r'SOLSATEL|SOLTATEL', 'SOLSATEL'),
    (r'KOTEXI', 'KOTEXI'),
    (r'MS ?GLOBAL|MSGLOBAL', 'MS GLOBAL'),
    (r'OVERSIGHT', 'OVERSIGHT'),
    (r'CHALO', 'CHALO'),
    (r'JM SECURITY|JM Security', 'JM SECURITY GLOBAL'),
    (r'SIMA ITS', 'SIMA ITS'),
    (r'SMART TRAFFIC', 'SMART TRAFFIC'),
    (r'SMART INDUSTRY', 'SMART INDUSTRY'),
    (r'TCONTUR', 'TCONTUR'),
    (r'EDSA', 'EDSA'),
    (r'SATELITE PERU', 'SATELITE PERU'),
    (r'TUMICRO', 'TUMICRO'),
    (r'GODSAC', 'GODSAC'),
]

def normaliza_proveedor(raw):
    if not raw or pd.isna(raw):
        return 'SIN_PROVEEDOR'
    s = str(raw).strip()
    for pattern, canon in RULES:
        if re.search(pattern, s, re.IGNORECASE):
            return canon
    return s.strip().upper()

HOY = '2026-07-09'
tokens = tokens.copy()
tokens['PROVEEDOR_GPS'] = tokens['OPERADOR_TECNOLOGICO'].apply(normaliza_proveedor)
tokens['VIGENTE'] = (tokens['ID_ESTADO'] == 1) & (tokens['FECHA_VENCIMIENTO'].isna() | (tokens['FECHA_VENCIMIENTO'] >= HOY))

filas_antes = len(tokens)
tokens = tokens[tokens['VIGENTE']].copy()
print(f'Filtrado a tokens VIGENTES (ID_ESTADO=1 y no vencidos al {HOY}): {len(tokens)} de {filas_antes} filas totales.')

act_dict = {r.RUC_EMPRESA: (r.SERVICIOS, r.KM_TOTAL) for r in actividad.itertuples(index=False)}
tokens['SERVICIOS_HISTORICOS'] = tokens['RUC_EMPRESA'].map(lambda r: act_dict.get(r, (0, 0))[0])
tokens['KM_HISTORICO'] = tokens['RUC_EMPRESA'].map(lambda r: act_dict.get(r, (0, 0))[1])
tokens['TRANSMITIO_ALGUNA_VEZ'] = tokens['SERVICIOS_HISTORICOS'].fillna(0) > 0
tokens['TIENE_KM_SUBSIDIO'] = tokens['KM_HISTORICO'].fillna(0) > 0

# Detalle por empresa (1 fila por RUC+proveedor tal como esta registrado; una empresa con 2 proveedores aparece 2 veces)
# Nota: ya se filtro arriba a SOLO tokens vigentes, por eso no se repite la columna VIGENTE aqui (siempre seria True).
det_empresa = tokens[['RUC_EMPRESA', 'NOMBRE_EMPRESA_TRANSPORTE', 'OPERADOR_TECNOLOGICO', 'PROVEEDOR_GPS',
                       'FECHA_VENCIMIENTO', 'SERVICIOS_HISTORICOS', 'KM_HISTORICO', 'TRANSMITIO_ALGUNA_VEZ', 'TIENE_KM_SUBSIDIO']]
det_empresa = det_empresa.rename(columns={'NOMBRE_EMPRESA_TRANSPORTE': 'EMPRESA', 'RUC_EMPRESA': 'RUC'})
det_empresa = det_empresa.sort_values(['PROVEEDOR_GPS', 'TIENE_KM_SUBSIDIO'], ascending=[True, False])

# Resumen por proveedor (dedupe por RUC dentro de cada proveedor, por si el mismo RUC aparece 2 veces con igual proveedor)
base = det_empresa.drop_duplicates(subset=['PROVEEDOR_GPS', 'RUC'])
resumen_prov = base.groupby('PROVEEDOR_GPS').agg(
    EMPRESAS_REGISTRADAS=('RUC', 'nunique'),
    EMPRESAS_TRANSMITIERON_ALGUNA_VEZ=('TRANSMITIO_ALGUNA_VEZ', 'sum'),
    EMPRESAS_NUNCA_TRANSMITIERON=('TRANSMITIO_ALGUNA_VEZ', lambda s: (~s).sum()),
    EMPRESAS_CON_KM_SUBSIDIO=('TIENE_KM_SUBSIDIO', 'sum'),
    KM_TOTAL_HISTORICO=('KM_HISTORICO', 'sum'),
).reset_index()
resumen_prov['KM_TOTAL_HISTORICO'] = resumen_prov['KM_TOTAL_HISTORICO'].round(2)
resumen_prov['PCT_CON_KM_SUBSIDIO'] = (resumen_prov['EMPRESAS_CON_KM_SUBSIDIO'] / resumen_prov['EMPRESAS_REGISTRADAS'] * 100).round(1)
resumen_prov = resumen_prov.sort_values('EMPRESAS_REGISTRADAS', ascending=False)

total_proveedores_raw = tokens['OPERADOR_TECNOLOGICO'].nunique()
total_proveedores_norm = resumen_prov.shape[0]
total_empresas_unicas = det_empresa['RUC'].nunique()

resumen = pd.DataFrame([{
    'INDICADOR': f'Filas de token VIGENTES (ID_ESTADO=1 y no vencido al {HOY}) -- se excluyeron tokens invalidos/vencidos', 'VALOR': len(tokens)
}, {
    'INDICADOR': 'Nombres de proveedor DISTINTOS tal cual estan escritos (texto libre, sin normalizar)', 'VALOR': total_proveedores_raw
}, {
    'INDICADOR': 'Proveedores GPS IDENTIFICADOS (normalizando variantes de texto del mismo proveedor)', 'VALOR': total_proveedores_norm
}, {
    'INDICADOR': 'Empresas de transporte unicas registradas (con algun proveedor)', 'VALOR': total_empresas_unicas
}, {
    'INDICADOR': 'Empresas que transmitieron alguna vez (algun servicio en SICM_KM_SERVICIO_RECALC, historico)', 'VALOR': int(det_empresa.drop_duplicates('RUC')['TRANSMITIO_ALGUNA_VEZ'].sum())
}, {
    'INDICADOR': 'Empresas que NUNCA transmitieron', 'VALOR': int((~det_empresa.drop_duplicates('RUC')['TRANSMITIO_ALGUNA_VEZ']).sum())
}, {
    'INDICADOR': 'Empresas con AL MENOS 1 km para subsidio (alguna vez)', 'VALOR': int(det_empresa.drop_duplicates('RUC')['TIENE_KM_SUBSIDIO'].sum())
}])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN',
    'RESUMEN_PROVEEDOR',
    'DETALLE_EMPRESA'],
    'DESCRIPCION': [
    f'Indicadores generales del universo de proveedores GPS registrados en GPS_EMP_TRANSPORTE_TOKEN. SOLO tokens VIGENTES (ID_ESTADO=1 y no vencidos al {HOY}) -- se excluyo cualquier token invalido/vencido de este analisis.',
    'Una fila por proveedor GPS (OPERADOR_TECNOLOGICO normalizado -- el campo es texto libre sin catalogo formal, asi que se agruparon variantes de escritura del mismo proveedor por patrones, ej. ABEXA/abexa/Abexa Cloud/ABEXA AERODIRECTO -> ABEXA). Muestra cuantas empresas tiene registradas (con token vigente), cuantas transmitieron alguna vez, cuantas nunca, y cuantas tienen al menos 1 km de subsidio.',
    'Una fila por empresa+proveedor (solo empresas con token vigente), nombre de proveedor original Y normalizado, si transmitio alguna vez, y si tiene km de subsidio (alguna vez). Empresas con 2 proveedores distintos aparecen 2 veces.'
    ]})

dest = 'src/Presentation.WebSocket/REPORTES_SUBSIDIO/PROVEEDORES_GPS_UNIVERSO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    resumen_prov.to_excel(xw, index=False, sheet_name='RESUMEN_PROVEEDOR')
    det_empresa.to_excel(xw, index=False, sheet_name='DETALLE_EMPRESA')

import openpyxl
wb = openpyxl.load_workbook(dest)
green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

ws = wb['RESUMEN_PROVEEDOR']
nrows, ncols = resumen_prov.shape
last_col = openpyxl.utils.get_column_letter(ncols)
tbl = Table(displayName='TBL_RESUMEN_PROVEEDOR', ref=f'A1:{last_col}{nrows+1}')
tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws.add_table(tbl)

ws2 = wb['DETALLE_EMPRESA']
nrows2, ncols2 = det_empresa.shape
last_col2 = openpyxl.utils.get_column_letter(ncols2)
tbl2 = Table(displayName='TBL_DETALLE_EMPRESA_PROV', ref=f'A1:{last_col2}{nrows2+1}')
tbl2.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
ws2.add_table(tbl2)
col_km = list(det_empresa.columns).index('TIENE_KM_SUBSIDIO') + 1
for row in range(2, ws2.max_row + 1):
    val = ws2.cell(row=row, column=col_km).value
    ws2.cell(row=row, column=col_km).fill = green if val else red

wb.save(dest)

print('creado', dest)
print(resumen.to_string(index=False))
print('\nTop proveedores por empresas registradas:')
print(resumen_prov.head(15).to_string(index=False))
