import re
import pandas as pd
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo
import openpyxl


def _read_text(path):
    raw = open(path, 'rb').read()
    if raw[:2] == b'\xff\xfe':
        return raw.decode('utf-16', errors='replace')
    if raw[:3] == b'\xef\xbb\xbf':
        return raw.decode('utf-8-sig', errors='replace')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('utf-16', errors='replace')


def parse_blocks(path):
    lines = _read_text(path).splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip():
                    hdr = lines[j]
                    break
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
            blocks.append(df)
            i = k
        i += 1
    return blocks


# ---------- Carga de bloques ----------
b09 = parse_blocks('_dbtool/gerencial_09_totales_v2.out')
totales = b09[0]  # SERVICIOS, PLACAS, EMPRESAS, KM_COMERCIALES_TOTAL

b06 = parse_blocks('_dbtool/gerencial_06_sinprog_materialize.out')
sinprog_emp, sinprog_det = b06

b07 = parse_blocks('_dbtool/gerencial_07_maldespacho.out')
maldesp_emp, maldesp_det = b07

b08 = parse_blocks('_dbtool/gerencial_08_sintransmision.out')
sintr_emp, sintr_tot = b08

b03 = parse_blocks('_dbtool/gerencial_03_bitacora_proveedor.out')
tokens, bitacora_transm, bitacora_conex_motivo, bitacora_conex_tot = b03

KM_TOTAL_PERIODO = float(totales['KM_COMERCIALES_TOTAL'].iloc[0])
SERVICIOS_TOTAL = int(totales['SERVICIOS'].iloc[0])
PLACAS_TOTAL = int(totales['PLACAS'].iloc[0])
EMPRESAS_TOTAL = int(totales['EMPRESAS'].iloc[0])

# ---------- Normalizacion proveedor GPS (mismas reglas que build_proveedores_gps.py) ----------
RULES = [
    (r'ABEXA', 'ABEXA'), (r'TELEMATIX', 'TELEMATIX'), (r'STRONG.?TRACK|RONG TRACK', 'STRONG TRACK'),
    (r'SIT.?EXPRES', 'SIT EXPRESS'), (r'TIDY', 'TIDY COMPANY'), (r'GYZ.?TEC', 'GYZTEC'),
    (r'LECOM', 'LECOMPERU'), (r'SOLSATEL|SOLTATEL', 'SOLSATEL'), (r'KOTEXI', 'KOTEXI'),
    (r'MS ?GLOBAL|MSGLOBAL', 'MS GLOBAL'), (r'OVERSIGHT', 'OVERSIGHT'), (r'CHALO', 'CHALO'),
    (r'JM SECURITY|JM Security', 'JM SECURITY GLOBAL'), (r'SIMA ITS', 'SIMA ITS'),
    (r'SMART TRAFFIC', 'SMART TRAFFIC'), (r'SMART INDUSTRY', 'SMART INDUSTRY'), (r'TCONTUR', 'TCONTUR'),
    (r'EDSA', 'EDSA'), (r'SATELITE PERU', 'SATELITE PERU'), (r'TUMICRO', 'TUMICRO'), (r'GODSAC', 'GODSAC'),
    (r'VELSAT', 'VELSAT'), (r'AEMUS', 'AEMUS'), (r'OP CAPITAL', 'OP CAPITAL Y SOLUCIONES INTEGRALES'),
    (r'VIPUSA', 'VIPUSA'), (r'GPS PLUS', 'GPS PLUS'), (r'SISTEMAS INTEGRALES', 'SIDET (SISTEMAS INTEGRALES Y DESARROLLO ELECTRONICO)'),
]


def normaliza_proveedor(raw):
    if not raw or pd.isna(raw):
        return 'SIN_PROVEEDOR'
    s = str(raw).strip()
    for pattern, canon in RULES:
        if re.search(pattern, s, re.IGNORECASE):
            return canon
    return s.strip().upper()


tokens = tokens.copy()
tokens['PROVEEDOR_GPS'] = tokens['OPERADOR_TECNOLOGICO'].apply(normaliza_proveedor)
tokens['VIGENTE'] = tokens['ID_ESTADO'] == 1
tokens_vig = tokens[tokens['VIGENTE']].drop_duplicates(subset=['RUC_EMPRESA', 'PROVEEDOR_GPS'])
prov_map = tokens_vig.groupby('RUC_EMPRESA')['PROVEEDOR_GPS'].apply(lambda s: ', '.join(sorted(set(s)))).to_dict()

# ---------- Enriquecer top-empresas con proveedor GPS ----------
maldesp_emp = maldesp_emp.copy()
maldesp_emp['PROVEEDOR_GPS'] = maldesp_emp['RUC_EMPRESA'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
maldesp_emp['PCT_KM_PERDIDO_DEL_TOTAL_PERIODO'] = (maldesp_emp['KM_PERDIDO_TOTAL'] / KM_TOTAL_PERIODO * 100).round(3)
maldesp_emp = maldesp_emp.sort_values('KM_PERDIDO_TOTAL', ascending=False)

sinprog_emp = sinprog_emp.copy()
sinprog_emp['PROVEEDOR_GPS'] = sinprog_emp['RUC_EMPRESA'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
sinprog_emp['PCT_KM_NO_RECONOCIDO_DEL_TOTAL_PERIODO'] = (sinprog_emp['KM_SIN_PROGRAMACION'] / KM_TOTAL_PERIODO * 100).round(3)
sinprog_emp = sinprog_emp.sort_values('KM_SIN_PROGRAMACION', ascending=False)

sintr_emp = sintr_emp.copy()
sintr_emp['PROVEEDOR_GPS'] = sintr_emp['RUC'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
sintr_emp['PCT_PLACA_DIAS_SIN_TRANSMITIR'] = (sintr_emp['PLACA_DIAS_SIN_TRANSMISION'] / sintr_emp['PLACA_DIAS_PROGRAMADOS'] * 100).round(1)
sintr_emp = sintr_emp.sort_values('PLACA_DIAS_SIN_TRANSMISION', ascending=False)

conex_tot_eventos = int(bitacora_conex_tot['TOTAL_EVENTOS_CONEXION'].iloc[0])
conex_rechazados = int(bitacora_conex_tot['RECHAZADOS'].iloc[0])
conex_pct_rechazo = round(conex_rechazados / conex_tot_eventos * 100, 2)
conex_motivos_txt = ', '.join(
    f"{round(r.EVENTOS/conex_rechazados*100)}% \"{r.MOTIVO_RECHAZO}\""
    for r in bitacora_conex_motivo.sort_values('EVENTOS', ascending=False).itertuples(index=False)
)

bitacora_transm = bitacora_transm.copy()
bitacora_transm['OPERADOR'] = bitacora_transm['RUC_EMPRESA'].map(lambda r: None)
razon_map_md = dict(zip(maldesp_emp['RUC_EMPRESA'], maldesp_emp['OPERADOR']))
razon_map_sp = dict(zip(sinprog_emp['RUC_EMPRESA'], sinprog_emp['OPERADOR']))
bitacora_transm['OPERADOR'] = bitacora_transm['RUC_EMPRESA'].map(lambda r: razon_map_md.get(r) or razon_map_sp.get(r) or '')
bitacora_transm['PROVEEDOR_GPS'] = bitacora_transm['RUC_EMPRESA'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
bitacora_transm = bitacora_transm.sort_values('MIN_PERDIDOS_TOTAL', ascending=False)

# ---------- Resumen de categorias ----------
km_maldespacho = round(maldesp_emp['KM_PERDIDO_TOTAL'].sum(), 2)
km_sinprog = round(sinprog_emp['KM_SIN_PROGRAMACION'].sum(), 2)
emp_maldespacho = maldesp_emp['RUC_EMPRESA'].nunique()
emp_sinprog = sinprog_emp['RUC_EMPRESA'].nunique()
serv_maldespacho = int(maldesp_emp['SERVICIOS_AFECTADOS'].sum())
placadias_sintr_total = int(sintr_tot['PLACA_DIAS_SIN_TRANSMISION_TOTAL'].iloc[0])
placadias_prog_total = int(sintr_tot['PLACA_DIAS_PROGRAMADOS_TOTAL'].iloc[0])

resumen = pd.DataFrame([
    {
        'CATEGORIA': 'MAL_DESPACHO (1 despacho = varios viajes, tope ruta+2km aplicado)',
        'EMPRESAS_AFECTADAS': emp_maldespacho, 'SERVICIOS_AFECTADOS': serv_maldespacho,
        'KM_IMPACTADO': km_maldespacho, 'PCT_DEL_KM_TOTAL_PERIODO': round(km_maldespacho / KM_TOTAL_PERIODO * 100, 2),
        'METRICA': 'KM real - KM reconocido (tope aplicado por el propio calculo)'
    },
    {
        'CATEGORIA': 'SIN_PROGRAMACION_CON_KM (transmitio GPS real pero no estaba en la programacion del dia -> 0 km reconocido)',
        'EMPRESAS_AFECTADAS': emp_sinprog, 'SERVICIOS_AFECTADOS': int(sinprog_emp['SERVICIOS'].sum()),
        'KM_IMPACTADO': km_sinprog, 'PCT_DEL_KM_TOTAL_PERIODO': round(km_sinprog / KM_TOTAL_PERIODO * 100, 2),
        'METRICA': 'KM real registrado en dias/placas sin programacion oficial ese dia'
    },
    {
        'CATEGORIA': 'SIN_TRANSMISION (placa programada pero SIN ningun km ese dia -- requiere validacion, ver LEEME)',
        'EMPRESAS_AFECTADAS': sintr_emp[sintr_emp['PLACA_DIAS_SIN_TRANSMISION'] > 0]['RUC'].nunique(),
        'SERVICIOS_AFECTADOS': None,
        'KM_IMPACTADO': None, 'PCT_DEL_KM_TOTAL_PERIODO': None,
        'METRICA': f'{placadias_sintr_total:,} de {placadias_prog_total:,} placa-dias programados ({round(placadias_sintr_total/placadias_prog_total*100,1)}%) sin ningun km reconocido ese dia'
    },
])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_CATEGORIAS', 'MAL_DESPACHO_EMPRESA', 'MAL_DESPACHO_DETALLE',
    'SIN_PROGRAMACION_EMPRESA', 'SIN_PROGRAMACION_DETALLE', 'SIN_TRANSMISION_EMPRESA',
    'PROVEEDORES_GPS', 'BITACORA_TRANSMISION'],
    'DESCRIPCION': [
    f'Comparativo de las 3 categorias de problema identificadas en el periodo 03 jun - 02 jul 2026 (primera armada, rango corregido -- excluye 03 jul), sobre el universo oficial SICM_KM_SERVICIO_RECALC ({SERVICIOS_TOTAL:,} servicios, {PLACAS_TOTAL:,} placas, {EMPRESAS_TOTAL} empresas, {KM_TOTAL_PERIODO:,.2f} km comerciales en el periodo). Nota metodologica: la vista V_SICM_KM_SERVICIO_RECALC no pudo consultarse directamente para este analisis (timeout >10 min en PROD, mismo patron de estadisticas desactualizadas ya diagnosticado en SICM_KM_TRAZA_RECALC); se uso la tabla base + la MISMA logica de negocio que aplica la vista (INNER JOIN a programacion VEHICULOS.PLACAS_OPERATIVAS + tope LARGO_RUTA_SENTIDO+2km), validada contra script previo ya usado en este proyecto.',
    'Empresas ordenadas por KM perdido por mal despacho (un solo registro/servicio que en realidad cubre varios viajes porque el sistema no corto el viaje -- se les reconoce solo ruta+2km en vez del recorrido real). Incluye columna PROVEEDOR_GPS.',
    f'Detalle servicio por servicio ({len(maldesp_det):,} filas) de la casuistica anterior. Tabla de Excel con autofiltro -- usar la columna FECHA_SERVICIO o PLACA para acotar.',
    'Empresas cuyas placas SI transmitieron GPS real (con KM > 0 calculado) pero NO figuraban en la programacion oficial (VEHICULOS.PLACAS_OPERATIVAS) ese dia especifico -> la vista oficial las excluye por su INNER JOIN obligatorio, reconociendo 0 km pese a existir recorrido real.',
    'Detalle por placa/ruta de la casuistica anterior.',
    f'Placas programadas (VEHICULOS.PLACAS_OPERATIVAS) que NO tienen NINGUN km reconocido ese dia (posible falta de transmision GPS, GPS malogrado, o el vehiculo simplemente no salio). ADVERTENCIA: el % de placa-dias sin transmitir resulto muy alto ({round(placadias_sintr_total/placadias_prog_total*100,1)}% del total programado) -- esto puede indicar que PLACAS_OPERATIVAS no representa un despacho diario real sino un padron/flota mas amplio. SE RECOMIENDA VALIDAR esta cifra con el area que administra PLACAS_OPERATIVAS antes de usarla en un informe oficial; se incluye aqui como insumo, no como cifra cerrada.',
    'Universo de tokens GPS vigentes (GPS_EMP_TRANSPORTE_TOKEN, ID_ESTADO=1) por empresa, con el nombre de proveedor normalizado (texto libre agrupado por patrones).',
    f'Bitacora de cortes de transmision (SICM_BITACORA_TRANSMISION) del periodo, agregada por empresa: cantidad de eventos, minutos perdidos totales y placas con al menos 1 corte. NOTA: se evaluo tambien cruzar con SICM_BITACORA_CONEXION (codigos de rechazo de conexion/token) pero esa tabla NO registra el RUC en los eventos rechazados (JWT invalido / token no encontrado = el sistema nunca llega a identificar la empresa), por lo que ese cruce por empresa NO es confiable y se omite del detalle por empresa. Cifra agregada: de {conex_tot_eventos:,} eventos de conexion en el periodo, {conex_rechazados:,} ({conex_pct_rechazo}%) fueron rechazados ({conex_motivos_txt}) -- sin poder atribuirlos a una empresa especifica.'
    ]})

dest = 'recursos/REPORTE_EJECUTIVO_PROBLEMAS_KM_03junal02jul.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_CATEGORIAS')
    maldesp_emp.to_excel(xw, index=False, sheet_name='MAL_DESPACHO_EMPRESA')
    maldesp_det.to_excel(xw, index=False, sheet_name='MAL_DESPACHO_DETALLE')
    sinprog_emp.to_excel(xw, index=False, sheet_name='SIN_PROGRAMACION_EMPRESA')
    sinprog_det.to_excel(xw, index=False, sheet_name='SIN_PROGRAMACION_DETALLE')
    sintr_emp.to_excel(xw, index=False, sheet_name='SIN_TRANSMISION_EMPRESA')
    tokens_vig[['RUC_EMPRESA', 'NOMBRE_EMPRESA_TRANSPORTE', 'PROVEEDOR_GPS', 'FECHA_VENCIMIENTO']].sort_values('PROVEEDOR_GPS').to_excel(xw, index=False, sheet_name='PROVEEDORES_GPS')
    bitacora_transm.to_excel(xw, index=False, sheet_name='BITACORA_TRANSMISION')

wb = openpyxl.load_workbook(dest)
header_fill = PatternFill(start_color='305496', end_color='305496', fill_type='solid')
header_font = Font(color='FFFFFF', bold=True)
for sheet in wb.sheetnames:
    ws = wb[sheet]
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
    ws.freeze_panes = 'A2'
    for col in ws.columns:
        maxlen = max((len(str(c.value)) if c.value is not None else 0) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(maxlen + 2, 10), 60)

for sheet, df, tblname in [
    ('MAL_DESPACHO_EMPRESA', maldesp_emp, 'TBL_MD_EMP'),
    ('MAL_DESPACHO_DETALLE', maldesp_det, 'TBL_MD_DET'),
    ('SIN_PROGRAMACION_EMPRESA', sinprog_emp, 'TBL_SP_EMP'),
    ('SIN_PROGRAMACION_DETALLE', sinprog_det, 'TBL_SP_DET'),
    ('SIN_TRANSMISION_EMPRESA', sintr_emp, 'TBL_ST_EMP'),
    ('BITACORA_TRANSMISION', bitacora_transm, 'TBL_BT'),
]:
    ws = wb[sheet]
    nrows, ncols = df.shape
    last_col = openpyxl.utils.get_column_letter(ncols)
    tbl = Table(displayName=tblname, ref=f'A1:{last_col}{nrows+1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

wb.save(dest)
print('creado', dest)
print(f'\nUNIVERSO PERIODO 03jun-02jul: {SERVICIOS_TOTAL:,} servicios | {PLACAS_TOTAL:,} placas | {EMPRESAS_TOTAL} empresas | {KM_TOTAL_PERIODO:,.2f} km')
print(f'Bitacora conexion: {conex_tot_eventos:,} eventos, {conex_rechazados:,} rechazados ({conex_pct_rechazo}%) -- {conex_motivos_txt}')
print('\n=== RESUMEN CATEGORIAS ===')
print(resumen.to_string(index=False))
print('\n--- TOP 10 empresas MAL_DESPACHO ---')
print(maldesp_emp[['RUC_EMPRESA', 'OPERADOR', 'SERVICIOS_AFECTADOS', 'KM_PERDIDO_TOTAL', 'PROVEEDOR_GPS']].head(10).to_string(index=False))
print('\n--- TOP 10 empresas SIN_PROGRAMACION_CON_KM ---')
print(sinprog_emp[['RUC_EMPRESA', 'OPERADOR', 'KM_SIN_PROGRAMACION', 'PROVEEDOR_GPS']].head(10).to_string(index=False))
print('\n--- Top proveedores GPS de las empresas TOP 10 en MAL_DESPACHO ---')
print(maldesp_emp[['OPERADOR', 'PROVEEDOR_GPS']].head(10).to_string(index=False))
