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


# ---------- Carga de bloques (v2 -- universo oficial validado, 160 empresas) ----------
# Alcance final: SOLO categorias estrictamente DENTRO del universo oficial de 160 empresas.
# SIN_PROGRAMACION_CON_KM fue eliminada del reporte por decision del usuario (no tiene sentido
# reportar KM que de todas formas no se va a pagar por quedar fuera de la vista oficial).
b_tot = parse_blocks('_dbtool/vw_optimizada.out')
totales = b_tot[0]  # SERVICIOS, PLACAS, EMPRESAS, KM_COMERCIALES_APROBADO_TOTAL

b10 = parse_blocks('_dbtool/gerencial_10_maldespacho_v2.out')
maldesp_emp, maldesp_det = b10

b12 = parse_blocks('_dbtool/gerencial_12_sintransmision_v3.out')
sintr_emp, sintr_tot = b12

b03 = parse_blocks('_dbtool/gerencial_03_bitacora_proveedor.out')
tokens, bitacora_transm, bitacora_conex_motivo, bitacora_conex_tot = b03

b13 = parse_blocks('_dbtool/gerencial_13_observaciones.out')
obs_estado, obs_emp = b13

KM_TOTAL_PERIODO = float(totales['KM_COMERCIALES_APROBADO_TOTAL'].iloc[0])
SERVICIOS_TOTAL = int(totales['SERVICIOS'].iloc[0])
PLACAS_TOTAL = int(totales['PLACAS'].iloc[0])
EMPRESAS_TOTAL = int(totales['EMPRESAS'].iloc[0])
assert EMPRESAS_TOTAL == 160, f'universo oficial esperado 160 empresas, obtenido {EMPRESAS_TOTAL}'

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
razon_map_md = dict(zip(maldesp_emp['RUC_EMPRESA'], maldesp_emp['OPERADOR']))
bitacora_transm['OPERADOR'] = bitacora_transm['RUC_EMPRESA'].map(lambda r: razon_map_md.get(r) or '')
bitacora_transm['PROVEEDOR_GPS'] = bitacora_transm['RUC_EMPRESA'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
bitacora_transm = bitacora_transm.sort_values('MIN_PERDIDOS_TOTAL', ascending=False)

# ---------- KM recuperado via observaciones (reclamos de operadores), filtrado por FECHA_SERVICIO
# (la fecha del servicio observado, no la fecha de resolucion) y restringido al universo oficial de 160 ----------
obs_estado = obs_estado.copy()
obs_emp = obs_emp.copy()
obs_emp['PROVEEDOR_GPS'] = obs_emp['RUC_EMPRESA'].map(lambda r: prov_map.get(r, 'SIN_TOKEN_VIGENTE'))
obs_emp = obs_emp.sort_values('KM_RECUPERADO', ascending=False)

obs_aprobado = obs_estado[obs_estado['ESTADO_EFECTIVO'] == 'APROBADO']
obs_pendiente = obs_estado[obs_estado['ESTADO_EFECTIVO'] == 'PENDIENTE']
obs_rechazado = obs_estado[obs_estado['ESTADO_EFECTIVO'] == 'RECHAZADO']
km_recuperado_total = round(float(obs_aprobado['KM_AJUSTADO_TOTAL'].sum()), 2) if len(obs_aprobado) else 0.0
obs_aprobadas_total = int(obs_aprobado['OBSERVACIONES'].sum()) if len(obs_aprobado) else 0
empresas_recuperaron = obs_emp['RUC_EMPRESA'].nunique()
obs_pendientes_total = int(obs_pendiente['OBSERVACIONES'].sum()) if len(obs_pendiente) else 0
obs_rechazadas_total = int(obs_rechazado['OBSERVACIONES'].sum()) if len(obs_rechazado) else 0

# Correlacion: empresas que recuperaron km vs las top-15 de mal despacho / sin transmision
top15_md_rucs = set(maldesp_emp.head(15)['RUC_EMPRESA'])
top15_st_rucs = set(sintr_emp.sort_values('PLACA_DIAS_SIN_TRANSMISION', ascending=False).head(15)['RUC'])
obs_rucs = set(obs_emp['RUC_EMPRESA'])
overlap_md = obs_rucs & top15_md_rucs
overlap_st = obs_rucs & top15_st_rucs

# ---------- Resumen de categorias (SOLO 2, ambas dentro del universo de 160 empresas) ----------
km_maldespacho = round(maldesp_emp['KM_PERDIDO_TOTAL'].sum(), 2)
emp_maldespacho = maldesp_emp['RUC_EMPRESA'].nunique()
serv_maldespacho = int(maldesp_emp['SERVICIOS_AFECTADOS'].sum())
placadias_sintr_total = int(sintr_tot['PLACA_DIAS_SIN_TRANSMISION_TOTAL'].iloc[0])
placadias_prog_total = int(sintr_tot['PLACA_DIAS_PROGRAMADOS_TOTAL'].iloc[0])
pct_maldespacho = round(km_maldespacho / KM_TOTAL_PERIODO * 100, 2)
pct_sintr = round(placadias_sintr_total / placadias_prog_total * 100, 1)

resumen = pd.DataFrame([
    {
        'CATEGORIA': 'MAL_DESPACHO (1 despacho = varios viajes, tope ruta+2km aplicado)',
        'EMPRESAS_AFECTADAS': emp_maldespacho, 'SERVICIOS_AFECTADOS': serv_maldespacho,
        'KM_IMPACTADO': km_maldespacho, 'PCT_DEL_KM_TOTAL_PERIODO': pct_maldespacho,
        'METRICA': 'KM real - KM reconocido (tope aplicado por el propio calculo), medido dentro del universo oficial de 160 empresas'
    },
    {
        'CATEGORIA': 'SIN_TRANSMISION (placa programada pero SIN ningun km/trama valida ese dia -- requiere validacion, ver LEEME)',
        'EMPRESAS_AFECTADAS': sintr_emp[sintr_emp['PLACA_DIAS_SIN_TRANSMISION'] > 0]['RUC'].nunique(),
        'SERVICIOS_AFECTADOS': None,
        'KM_IMPACTADO': None, 'PCT_DEL_KM_TOTAL_PERIODO': None,
        'METRICA': f'{placadias_sintr_total:,} de {placadias_prog_total:,} placa-dias programados ({pct_sintr}%) sin ningun km/trama valida ese dia -- ya restringido a las {EMPRESAS_TOTAL} empresas del universo oficial'
    },
    {
        'CATEGORIA': 'KM_RECUPERADO_OBSERVACIONES (informativo -- NO se resta de las 2 categorias anteriores, ver LEEME)',
        'EMPRESAS_AFECTADAS': empresas_recuperaron,
        'SERVICIOS_AFECTADOS': obs_aprobadas_total,
        'KM_IMPACTADO': km_recuperado_total, 'PCT_DEL_KM_TOTAL_PERIODO': round(km_recuperado_total / KM_TOTAL_PERIODO * 100, 3),
        'METRICA': f'{obs_aprobadas_total:,} observaciones APROBADAS (reclamos de operadores con evidencia GPS aceptada) = {km_recuperado_total:,.2f} km recuperados. Ademas: {obs_pendientes_total:,} observaciones aun PENDIENTES y {obs_rechazadas_total:,} RECHAZADAS en el mismo periodo/universo.'
    },
])
assert sintr_emp['RUC'].nunique() <= EMPRESAS_TOTAL, f"SIN_TRANSMISION trae {sintr_emp['RUC'].nunique()} empresas, mas que el universo de {EMPRESAS_TOTAL}"
assert empresas_recuperaron <= EMPRESAS_TOTAL, f"KM_RECUPERADO_OBSERVACIONES trae {empresas_recuperaron} empresas, mas que el universo de {EMPRESAS_TOTAL}"

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_CATEGORIAS', 'MAL_DESPACHO_EMPRESA', 'MAL_DESPACHO_DETALLE', 'SIN_TRANSMISION_EMPRESA',
    'KM_RECUPERADO_OBSERVACIONES', 'PROVEEDORES_GPS', 'BITACORA_TRANSMISION'],
    'DESCRIPCION': [
    f'Alcance: este reporte cubre UNICAMENTE lo que queda dentro del universo oficial de subsidio -- una replica exacta y optimizada (con hints) de la logica de la vista V_SICM_KM_SERVICIO_RECALC: INNER JOIN a VEHICULOS.PLACAS_OPERATIVAS (placa+fecha operativa), INNER JOIN a TR_EMPRESA_RUTA (ruta), INNER JOIN a TM_VEHICULO (padron), y filtro NVL(TRAMAS_TOTAL,0)>0, con el tope de KM aprobado a ruta+2km. Universo oficial: {SERVICIOS_TOTAL:,} servicios, {PLACAS_TOTAL:,} placas, {EMPRESAS_TOTAL} empresas, {KM_TOTAL_PERIODO:,.2f} km comerciales aprobados en el periodo 03 jun - 02 jul 2026. No se reporta KM que quede fuera de este universo (por decision del usuario, dado que ese KM de todas formas no se paga). La consulta directa a la vista V_SICM_KM_SERVICIO_RECALC seguia sin ser viable por timeout (mismas estadisticas de tabla desactualizadas ya diagnosticadas en SICM_KM_TRAZA_RECALC), por lo que se uso esta replica validada (corre en ~4 segundos con hints de indice y USE_HASH/NO_NLJ_BATCHING en los joins por DB link).',
    'Empresas ordenadas por KM perdido por mal despacho (un solo registro/servicio que en realidad cubre varios viajes porque el sistema no corto el viaje -- se les reconoce solo ruta+2km en vez del recorrido real), calculado dentro del universo oficial de 160 empresas (mismos INNER JOIN + filtro TRAMAS_TOTAL>0 que la vista). Incluye columna PROVEEDOR_GPS.',
    f'Detalle servicio por servicio ({len(maldesp_det):,} filas) de la casuistica anterior, dentro del universo oficial. Tabla de Excel con autofiltro -- usar la columna FECHA_SERVICIO o PLACA para acotar.',
    f'Placas programadas (VEHICULOS.PLACAS_OPERATIVAS) que NO tienen ningun km/trama valida ese dia, RESTRINGIDO a las {EMPRESAS_TOTAL} empresas del universo oficial (tanto el numerador -placa-dias sin transmitir- como el denominador -placa-dias programados- se filtran por RUC_EMPRESA IN universo oficial, usando el mismo INNER JOIN a ruta+padron+NVL(TRAMAS_TOTAL,0)>0 que define ese universo). CORRECCION: una version anterior de este calculo uso VEHICULOS.PLACAS_OPERATIVAS sin este filtro, lo que traia empresas del padron operativo general (322 RUCs) que no pertenecen al universo oficial de subsidio, inflando artificialmente tanto el numerador como sobre todo el denominador. ADVERTENCIA VIGENTE: el {pct_sintr}% resultante sigue siendo una cifra a validar -- se recomienda confirmar con el area que administra PLACAS_OPERATIVAS si su definicion de "programado" corresponde a un compromiso de despacho diario real.',
    f'KM recuperado via el proceso de observaciones/reclamos de operadores (SICM_KM_OBSERVACION + PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION), filtrado por la FECHA_SERVICIO del viaje observado (no la fecha en que se resolvio la observacion) entre 03 jun y 02 jul 2026, y restringido a las {EMPRESAS_TOTAL} empresas del universo oficial via JOIN a SICM_KM_SERVICIO_RECALC.ID_SERVICIO. En este periodo/universo: {obs_aprobadas_total:,} observaciones APROBADAS = {km_recuperado_total:,.2f} km recuperados en {empresas_recuperaron} empresas; {obs_pendientes_total:,} aun PENDIENTES; {obs_rechazadas_total:,} RECHAZADAS. '
    f'IMPORTANTE -- por que este KM NO se resta de MAL_DESPACHO ni de SIN_TRANSMISION: (1) los motivos de observacion registrados son disputas genericas de kilometraje (proveedor GPS vs calculo SICM/ATU) sin etiqueta que los vincule especificamente a la casuistica de mal despacho -- de las {empresas_recuperaron} empresas que recuperaron km, solo {len(overlap_md)} tambien esta en el top-15 de mal despacho y {len(overlap_st)} en el top-15 de sin transmision, es decir casi NO hay superposicion con las empresas que mas KM pierden en las otras 2 categorias; (2) SIN_TRANSMISION es estructuralmente NO reclamable por esta via: al no existir ID_SERVICIO (no hubo despacho ese dia), no hay observacion posible sobre ese hueco. Se reporta como cifra INFORMATIVA/paralela, no como neto de las categorias de perdida.',
    'Universo de tokens GPS vigentes (GPS_EMP_TRANSPORTE_TOKEN, ID_ESTADO=1) por empresa, con el nombre de proveedor normalizado (texto libre agrupado por patrones). No esta acotado al universo de 160 -- es el padron completo de tokens.',
    f'Bitacora de cortes de transmision (SICM_BITACORA_TRANSMISION) del periodo, agregada por empresa: cantidad de eventos, minutos perdidos totales y placas con al menos 1 corte. No esta acotada al universo de 160 -- es la bitacora completa del periodo. NOTA: se evaluo tambien cruzar con SICM_BITACORA_CONEXION (codigos de rechazo de conexion/token) pero esa tabla NO registra el RUC en los eventos rechazados (JWT invalido / token no encontrado = el sistema nunca llega a identificar la empresa), por lo que ese cruce por empresa NO es confiable y se omite del detalle por empresa. Cifra agregada: de {conex_tot_eventos:,} eventos de conexion en el periodo, {conex_rechazados:,} ({conex_pct_rechazo}%) fueron rechazados ({conex_motivos_txt}) -- sin poder atribuirlos a una empresa especifica.'
    ]})

dest = 'recursos/REPORTE_EJECUTIVO_PROBLEMAS_KM_03junal02jul_v2.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_CATEGORIAS')
    maldesp_emp.to_excel(xw, index=False, sheet_name='MAL_DESPACHO_EMPRESA')
    maldesp_det.to_excel(xw, index=False, sheet_name='MAL_DESPACHO_DETALLE')
    sintr_emp.to_excel(xw, index=False, sheet_name='SIN_TRANSMISION_EMPRESA')
    obs_emp.to_excel(xw, index=False, sheet_name='KM_RECUPERADO_OBSERVACIONES')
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
    ('MAL_DESPACHO_EMPRESA', maldesp_emp, 'TBL_MD_EMP_V2'),
    ('MAL_DESPACHO_DETALLE', maldesp_det, 'TBL_MD_DET_V2'),
    ('SIN_TRANSMISION_EMPRESA', sintr_emp, 'TBL_ST_EMP_V2'),
    ('KM_RECUPERADO_OBSERVACIONES', obs_emp, 'TBL_OBS_V2'),
    ('BITACORA_TRANSMISION', bitacora_transm, 'TBL_BT_V2'),
]:
    ws = wb[sheet]
    nrows, ncols = df.shape
    last_col = openpyxl.utils.get_column_letter(ncols)
    tbl = Table(displayName=tblname, ref=f'A1:{last_col}{nrows+1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

wb.save(dest)
print('creado', dest)
print(f'\nUNIVERSO OFICIAL VALIDADO 03jun-02jul: {SERVICIOS_TOTAL:,} servicios | {PLACAS_TOTAL:,} placas | {EMPRESAS_TOTAL} empresas | {KM_TOTAL_PERIODO:,.2f} km')
print(f'Bitacora conexion: {conex_tot_eventos:,} eventos, {conex_rechazados:,} rechazados ({conex_pct_rechazo}%) -- {conex_motivos_txt}')
print('\n=== RESUMEN CATEGORIAS ===')
print(resumen.to_string(index=False))
print('\n--- TOP 10 empresas MAL_DESPACHO ---')
print(maldesp_emp[['RUC_EMPRESA', 'OPERADOR', 'SERVICIOS_AFECTADOS', 'KM_PERDIDO_TOTAL', 'PROVEEDOR_GPS']].head(10).to_string(index=False))
print('\n--- Top proveedores GPS de las empresas TOP 10 en MAL_DESPACHO ---')
print(maldesp_emp[['OPERADOR', 'PROVEEDOR_GPS']].head(10).to_string(index=False))
print('\n--- KM_RECUPERADO_OBSERVACIONES (todas las empresas) ---')
print(obs_emp[['RUC_EMPRESA', 'OPERADOR', 'OBS_APROBADAS', 'KM_RECUPERADO', 'PROVEEDOR_GPS']].to_string(index=False))
print(f'\nCorrelacion: de {empresas_recuperaron} empresas que recuperaron km via observaciones, {len(overlap_md)} tambien esta en el top-15 de MAL_DESPACHO y {len(overlap_st)} en el top-15 de SIN_TRANSMISION.')
if overlap_md:
    print('  Overlap con top-15 MAL_DESPACHO:', sorted(overlap_md))
if overlap_st:
    print('  Overlap con top-15 SIN_TRANSMISION:', sorted(overlap_st))
