import re
import sys
sys.path.insert(0, '_dbtool')
import numpy as np
import pandas as pd
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

RANGO_INI, RANGO_FIN = '2026-06-03', '2026-07-02'
RECEPCION_MIN_FECHA = '2026-06-07'  # SICM_RECEPCION_RESUMEN no tiene data antes de esta fecha

# ---------- 0. Normalizacion de nombre de proveedor GPS (misma regla que build_proveedores_gps.py) ----------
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

# Descripciones de TrackErrorCode (Domain/Enums/TrackErrorCode.cs) para el detalle de GPS invalido
CODIGO_DESC = {
    1: 'Formato general de trama invalido', 2: 'Timestamp (ts) invalido', 3: 'Token de autenticacion invalido',
    4: 'Trama rechazada (fuera de tiempo)', 5: 'Identificador vacio', 6: 'IMEI invalido (formato)',
    7: 'Placa invalida (formato)', 8: 'Coordenadas invalidas', 9: 'Velocidad invalida',
    10: 'Operador invalido (formato)', 11: 'ID de ruta invalido', 12: 'ID de direccion/sentido invalido',
    13: 'ID de conductor invalido (deprecado, ver 14)', 14: 'ID de conductor invalido', 15: 'Mensaje demasiado grande',
    16: 'Timestamp anterior al inicio del viaje', 17: 'Timestamp fuera de rango (>1h vs hora servidor)',
    18: 'IMEI no registrado/inactivo en catalogo de vehiculos', 19: 'Placa/empresa/ruta no coincide con registro de autoridad',
}

# ---------- 1. Mapeo RUC -> PROVEEDOR_GPS (tokens vigentes, GPS_EMP_TRANSPORTE_TOKEN ID_ESTADO=1) ----------
prov = pd.read_excel('src/Presentation.WebSocket/REPORTES_SUBSIDIO/PROVEEDORES_GPS_UNIVERSO.xlsx', sheet_name='DETALLE_EMPRESA')
prov['RUC'] = prov['RUC'].astype(str)
prov_por_ruc = prov.groupby('RUC').agg(PROVEEDOR_GPS=('PROVEEDOR_GPS', lambda s: ' / '.join(sorted(set(s)))),
                                        EMPRESA=('EMPRESA', 'first')).reset_index()

def con_proveedor(df, ruc_col='RUC_EMPRESA'):
    df = df.copy()
    df[ruc_col] = df[ruc_col].astype(str)
    df = df.merge(prov_por_ruc, left_on=ruc_col, right_on='RUC', how='left')
    df['PROVEEDOR_GPS'] = df['PROVEEDOR_GPS'].fillna('SIN_TOKEN_VIGENTE')
    if 'RUC' in df.columns and ruc_col != 'RUC':
        df = df.drop(columns=['RUC'])
    return df

# Nombre de empresa (razon social) desde la data de programacion PVT (TM_EMPRESA), reusado como diccionario
prog_raw = parse_blocks('_dbtool/ev_prog_empresa_dia_03jun_02jul.out')[0]
prog_raw['RUC'] = prog_raw['RUC'].astype(str)
nombre_empresa = prog_raw[['RUC', 'OPERADOR']].drop_duplicates('RUC').rename(columns={'OPERADOR': 'EMPRESA_AUTORIDAD'})

def con_nombre(df, ruc_col='RUC_EMPRESA'):
    df = df.copy()
    df[ruc_col] = df[ruc_col].astype(str)
    df = df.merge(nombre_empresa, left_on=ruc_col, right_on='RUC', how='left')
    if 'RUC' in df.columns and ruc_col != 'RUC':
        df = df.drop(columns=['RUC'])
    return df

# ============================================================================
# CASUISTICA 1 y 2: DELAY_REGISTRO (>20min) y FUERA_BUFFER (>1km) -- SICM_KM_TRAZA_RECALC + SICM_KM_SERVICIO_RECALC
# ============================================================================
c12 = parse_blocks('_dbtool/ev_delay_buffer_gpsinvalido_03jun_02jul.out')[0]
for col in ['TOTAL_TRAMAS', 'TRAMAS_DELAY', 'TRAMAS_FUERA_BUFFER', 'KM_PERDIDO_DELAY', 'KM_PERDIDO_FUERA_BUFFER',
            'TOTAL_SERVICIOS', 'SERVICIOS_CON_DELAY', 'SERVICIOS_CON_FUERA_BUFFER']:
    c12[col] = pd.to_numeric(c12[col], errors='coerce')

c12['PROM_TRAMAS_POR_SERVICIO'] = (c12['TOTAL_TRAMAS'] / c12['TOTAL_SERVICIOS'].replace(0, np.nan)).round(1)
c12['FRAGMENTACION_SEVERA'] = c12['PROM_TRAMAS_POR_SERVICIO'] <= 2
c12['PCT_TRAMAS_DELAY'] = (c12['TRAMAS_DELAY'] / c12['TOTAL_TRAMAS'] * 100).round(3)
c12['PCT_TRAMAS_FUERA_BUFFER'] = (c12['TRAMAS_FUERA_BUFFER'] / c12['TOTAL_TRAMAS'] * 100).round(3)
c12['PCT_SERVICIOS_CON_DELAY'] = (c12['SERVICIOS_CON_DELAY'] / c12['TOTAL_SERVICIOS'] * 100).round(2)
c12['PCT_SERVICIOS_CON_FUERA_BUFFER'] = (c12['SERVICIOS_CON_FUERA_BUFFER'] / c12['TOTAL_SERVICIOS'] * 100).round(2)
c12 = con_nombre(c12)
c12 = con_proveedor(c12)

cas1_empresa = c12[['RUC_EMPRESA', 'EMPRESA_AUTORIDAD', 'PROVEEDOR_GPS', 'TOTAL_TRAMAS', 'TOTAL_SERVICIOS',
                    'TRAMAS_DELAY', 'PCT_TRAMAS_DELAY', 'SERVICIOS_CON_DELAY', 'PCT_SERVICIOS_CON_DELAY',
                    'FRAGMENTACION_SEVERA']].sort_values('TRAMAS_DELAY', ascending=False)
cas2_empresa = c12[['RUC_EMPRESA', 'EMPRESA_AUTORIDAD', 'PROVEEDOR_GPS', 'TOTAL_TRAMAS', 'TOTAL_SERVICIOS',
                    'TRAMAS_FUERA_BUFFER', 'PCT_TRAMAS_FUERA_BUFFER', 'SERVICIOS_CON_FUERA_BUFFER', 'PCT_SERVICIOS_CON_FUERA_BUFFER',
                    'FRAGMENTACION_SEVERA']].sort_values('TRAMAS_FUERA_BUFFER', ascending=False)

def agg_por_proveedor(df, col_tramas, col_servicios):
    g = df.groupby('PROVEEDOR_GPS').agg(
        EMPRESAS=('RUC_EMPRESA', 'nunique'),
        TOTAL_TRAMAS=('TOTAL_TRAMAS', 'sum'),
        TOTAL_SERVICIOS=('TOTAL_SERVICIOS', 'sum'),
        TRAMAS_CASUISTICA=(col_tramas, 'sum'),
        SERVICIOS_CASUISTICA=(col_servicios, 'sum'),
        EMPRESAS_CON_CASUISTICA=(col_tramas, lambda s: (s > 0).sum()),
    ).reset_index()
    g['PCT_TRAMAS'] = (g['TRAMAS_CASUISTICA'] / g['TOTAL_TRAMAS'] * 100).round(3)
    g['PCT_SERVICIOS'] = (g['SERVICIOS_CASUISTICA'] / g['TOTAL_SERVICIOS'] * 100).round(2)
    g['PCT_EMPRESAS_CON_CASUISTICA'] = (g['EMPRESAS_CON_CASUISTICA'] / g['EMPRESAS'] * 100).round(1)
    return g.sort_values('TRAMAS_CASUISTICA', ascending=False)

cas1_proveedor = agg_por_proveedor(c12, 'TRAMAS_DELAY', 'SERVICIOS_CON_DELAY')
cas2_proveedor = agg_por_proveedor(c12, 'TRAMAS_FUERA_BUFFER', 'SERVICIOS_CON_FUERA_BUFFER')

# ============================================================================
# CASUISTICA 3: SIN PROGRAMACION VEHICULAR PVT -- comparando SICM_KM_SERVICIO_RECALC vs join de la vista a PLACAS_OPERATIVAS
# ============================================================================
c3 = parse_blocks('_dbtool/ev_sinpvt_empresa_precisa_03jun_02jul.out')[0]
for col in ['SERVICIOS_TOTALES', 'SERVICIOS_SIN_PVT', 'PLACAS_TOTALES', 'PLACAS_SIN_PVT_ALGUN_DIA']:
    c3[col] = pd.to_numeric(c3[col], errors='coerce')
c3['PCT_SERVICIOS_SIN_PVT'] = (c3['SERVICIOS_SIN_PVT'] / c3['SERVICIOS_TOTALES'] * 100).round(2)
c3['PCT_PLACAS_SIN_PVT_ALGUN_DIA'] = (c3['PLACAS_SIN_PVT_ALGUN_DIA'] / c3['PLACAS_TOTALES'] * 100).round(1)
c3 = con_nombre(c3)
c3 = con_proveedor(c3)
cas3_empresa = c3[['RUC_EMPRESA', 'EMPRESA_AUTORIDAD', 'PROVEEDOR_GPS', 'SERVICIOS_TOTALES', 'SERVICIOS_SIN_PVT',
                   'PCT_SERVICIOS_SIN_PVT', 'PLACAS_TOTALES', 'PLACAS_SIN_PVT_ALGUN_DIA', 'PCT_PLACAS_SIN_PVT_ALGUN_DIA']]
cas3_empresa = cas3_empresa.sort_values('SERVICIOS_SIN_PVT', ascending=False)

cas3_proveedor = c3.groupby('PROVEEDOR_GPS').agg(
    EMPRESAS=('RUC_EMPRESA', 'nunique'),
    SERVICIOS_TOTALES=('SERVICIOS_TOTALES', 'sum'),
    SERVICIOS_SIN_PVT=('SERVICIOS_SIN_PVT', 'sum'),
    EMPRESAS_CON_SIN_PVT=('SERVICIOS_SIN_PVT', lambda s: (s > 0).sum()),
).reset_index()
cas3_proveedor['PCT_SERVICIOS_SIN_PVT'] = (cas3_proveedor['SERVICIOS_SIN_PVT'] / cas3_proveedor['SERVICIOS_TOTALES'] * 100).round(2)
cas3_proveedor['PCT_EMPRESAS_CON_SIN_PVT'] = (cas3_proveedor['EMPRESAS_CON_SIN_PVT'] / cas3_proveedor['EMPRESAS'] * 100).round(1)
cas3_proveedor = cas3_proveedor.sort_values('SERVICIOS_SIN_PVT', ascending=False)

# ============================================================================
# CASUISTICA 4: INFORMACION GPS INVALIDA (rechazada por el websocket) -- SICM_RECEPCION_RESUMEN
# Cobertura real de la tabla: desde 2026-06-07 (NO desde 03-jun -- faltan los primeros 4 dias del rango pedido)
# ============================================================================
c4_raw = parse_blocks('_dbtool/ev_delay_buffer_gpsinvalido_03jun_02jul.out')[1]
for col in ['TOTAL_TRAMAS', 'TRAMAS_VALIDAS', 'TRAMAS_INVALIDAS']:
    c4_raw[col] = pd.to_numeric(c4_raw[col], errors='coerce')
c4_raw['PROVEEDOR_GPS'] = c4_raw['PROVEEDOR_RAW'].apply(normaliza_proveedor)
c4_raw['RUC_EMPRESA'] = c4_raw['RUC_EMPRESA'].astype(str)
c4_raw = con_nombre(c4_raw)

cas4_empresa = c4_raw.groupby(['RUC_EMPRESA', 'EMPRESA_AUTORIDAD']).agg(
    TOTAL_TRAMAS=('TOTAL_TRAMAS', 'sum'), TRAMAS_VALIDAS=('TRAMAS_VALIDAS', 'sum'), TRAMAS_INVALIDAS=('TRAMAS_INVALIDAS', 'sum'),
    PROVEEDORES_GPS_USADOS=('PROVEEDOR_GPS', lambda s: ' / '.join(sorted(set(s)))),
).reset_index()
cas4_empresa['PCT_TRAMAS_INVALIDAS'] = (cas4_empresa['TRAMAS_INVALIDAS'] / cas4_empresa['TOTAL_TRAMAS'] * 100).round(2)
cas4_empresa = cas4_empresa.sort_values('TRAMAS_INVALIDAS', ascending=False)

cas4_proveedor = c4_raw.groupby('PROVEEDOR_GPS').agg(
    EMPRESAS=('RUC_EMPRESA', 'nunique'), TOTAL_TRAMAS=('TOTAL_TRAMAS', 'sum'),
    TRAMAS_VALIDAS=('TRAMAS_VALIDAS', 'sum'), TRAMAS_INVALIDAS=('TRAMAS_INVALIDAS', 'sum'),
).reset_index()
cas4_proveedor['PCT_TRAMAS_INVALIDAS'] = (cas4_proveedor['TRAMAS_INVALIDAS'] / cas4_proveedor['TOTAL_TRAMAS'] * 100).round(2)
cas4_proveedor = cas4_proveedor.sort_values('TRAMAS_INVALIDAS', ascending=False)

# Detalle de codigos de rechazo (TrackErrorCode) a nivel global del periodo
cod = parse_blocks('_dbtool/ev_delay_buffer_gpsinvalido_03jun_02jul.out')[2]
cod['CODIGO_RESULTADO'] = pd.to_numeric(cod['CODIGO_RESULTADO'], errors='coerce').astype(int)
cod['CANT'] = pd.to_numeric(cod['CANT'], errors='coerce')
cod['RUCS_AFECTADOS'] = pd.to_numeric(cod['RUCS_AFECTADOS'], errors='coerce')
cod['DESCRIPCION'] = cod['CODIGO_RESULTADO'].map(CODIGO_DESC)
cod['PCT_DEL_TOTAL_INVALIDO'] = (cod['CANT'] / cod['CANT'].sum() * 100).round(2)
cod = cod.sort_values('CANT', ascending=False)

# ============================================================================
# RESUMEN EJECUTIVO
# ============================================================================
TOTAL_TRAMAS_1_2 = c12['TOTAL_TRAMAS'].sum()
TOTAL_SERVICIOS_1_2_3 = c12['TOTAL_SERVICIOS'].sum()
TOTAL_TRAMAS_DELAY = c12['TRAMAS_DELAY'].sum()
TOTAL_TRAMAS_FUERA_BUFFER = c12['TRAMAS_FUERA_BUFFER'].sum()
TOTAL_SERVICIOS_CON_DELAY = c12['SERVICIOS_CON_DELAY'].sum()
TOTAL_SERVICIOS_CON_FUERA_BUFFER = c12['SERVICIOS_CON_FUERA_BUFFER'].sum()

TOTAL_SERVICIOS_SIN_PVT = c3['SERVICIOS_SIN_PVT'].sum()
TOTAL_SERVICIOS_3 = c3['SERVICIOS_TOTALES'].sum()
RUC_BRIZA = '20614001616'
SIN_PVT_BRIZA = int(c3.loc[c3['RUC_EMPRESA'] == RUC_BRIZA, 'SERVICIOS_SIN_PVT'].sum())
PCT_SIN_PVT_ES_BRIZA = SIN_PVT_BRIZA / TOTAL_SERVICIOS_SIN_PVT * 100 if TOTAL_SERVICIOS_SIN_PVT else 0
TOTAL_SERVICIOS_SIN_PVT_SIN_BRIZA = int(TOTAL_SERVICIOS_SIN_PVT - SIN_PVT_BRIZA)
TOTAL_SERVICIOS_3_SIN_BRIZA = int(TOTAL_SERVICIOS_3 - c3.loc[c3['RUC_EMPRESA'] == RUC_BRIZA, 'SERVICIOS_TOTALES'].sum())

TOTAL_TRAMAS_RECEPCION = c4_raw['TOTAL_TRAMAS'].sum()
TOTAL_TRAMAS_INVALIDAS = c4_raw['TRAMAS_INVALIDAS'].sum()

EMPRESAS_CON_DELAY = int((c12['TRAMAS_DELAY'] > 0).sum())
EMPRESAS_CON_FUERA_BUFFER = int((c12['TRAMAS_FUERA_BUFFER'] > 0).sum())
EMPRESAS_CON_SIN_PVT = int((c3['SERVICIOS_SIN_PVT'] > 0).sum())
EMPRESAS_CON_GPS_INVALIDO = int((cas4_empresa['TRAMAS_INVALIDAS'] > 0).sum())
EMPRESAS_FRAGMENTACION_SEVERA = int(c12['FRAGMENTACION_SEVERA'].sum())

resumen_ejecutivo = pd.DataFrame([
    {'INDICADOR': 'Rango analizado', 'VALOR': f'{RANGO_INI} a {RANGO_FIN}'},
    {'INDICADOR': 'Proveedores GPS vigentes evaluados (GPS_EMP_TRANSPORTE_TOKEN, ID_ESTADO=1)', 'VALOR': prov_por_ruc.shape[0]},
    {'INDICADOR': '--- CASUISTICA 1: DELAY > 20 MINUTOS (MOTIVO_DESCARTE=DELAY_REGISTRO) ---', 'VALOR': ''},
    {'INDICADOR': 'Total de tramas GPS evaluadas (SICM_KM_TRAZA_RECALC)', 'VALOR': int(TOTAL_TRAMAS_1_2)},
    {'INDICADOR': 'Tramas descartadas por delay > 20 min', 'VALOR': int(TOTAL_TRAMAS_DELAY)},
    {'INDICADOR': '% de tramas descartadas por delay', 'VALOR': f'{TOTAL_TRAMAS_DELAY/TOTAL_TRAMAS_1_2*100:.3f}%'},
    {'INDICADOR': 'Servicios (viajes) con al menos 1 trama con delay', 'VALOR': int(TOTAL_SERVICIOS_CON_DELAY)},
    {'INDICADOR': 'Empresas con al menos 1 caso de delay', 'VALOR': EMPRESAS_CON_DELAY},
    {'INDICADOR': '--- CASUISTICA 2: FUERA DEL BUFFER (1KM) (MOTIVO_DESCARTE=FUERA_BUFFER) ---', 'VALOR': ''},
    {'INDICADOR': 'Tramas descartadas por estar fuera del corredor/desvio autorizado', 'VALOR': int(TOTAL_TRAMAS_FUERA_BUFFER)},
    {'INDICADOR': '% de tramas descartadas por fuera de buffer', 'VALOR': f'{TOTAL_TRAMAS_FUERA_BUFFER/TOTAL_TRAMAS_1_2*100:.3f}%'},
    {'INDICADOR': 'Servicios (viajes) con al menos 1 trama fuera del buffer', 'VALOR': int(TOTAL_SERVICIOS_CON_FUERA_BUFFER)},
    {'INDICADOR': 'Empresas con al menos 1 caso de fuera de buffer', 'VALOR': EMPRESAS_CON_FUERA_BUFFER},
    {'INDICADOR': '--- CASUISTICA 3: SIN PROGRAMACION VEHICULAR PVT VIGENTE ---', 'VALOR': ''},
    {'INDICADOR': 'Total de servicios recalculados evaluados (SICM_KM_SERVICIO_RECALC)', 'VALOR': int(TOTAL_SERVICIOS_3)},
    {'INDICADOR': 'Servicios sin PVT vigente ese dia (excluidos silenciosamente por V_SICM_KM_SERVICIO_RECALC)', 'VALOR': int(TOTAL_SERVICIOS_SIN_PVT)},
    {'INDICADOR': '% de servicios sin PVT', 'VALOR': f'{TOTAL_SERVICIOS_SIN_PVT/TOTAL_SERVICIOS_3*100:.2f}%'},
    {'INDICADOR': 'Empresas con al menos 1 dia sin PVT', 'VALOR': EMPRESAS_CON_SIN_PVT},
    {'INDICADOR': f'ADVERTENCIA: CONSORCIO BRIZA S.A.C. (RUC {RUC_BRIZA}) concentra por si sola el {PCT_SIN_PVT_ES_BRIZA:.1f}% del total de servicios sin PVT -- ya conocida por fragmentacion GPS severa (ver FRAGMENTACION_SEVERA)', 'VALOR': SIN_PVT_BRIZA},
    {'INDICADOR': '% de servicios sin PVT EXCLUYENDO a Consorcio Briza (vista sin el outlier, resto de las 71 empresas)', 'VALOR': f'{TOTAL_SERVICIOS_SIN_PVT_SIN_BRIZA/TOTAL_SERVICIOS_3_SIN_BRIZA*100:.2f}%'},
    {'INDICADOR': '--- CASUISTICA 4: INFORMACION GPS INVALIDA (rechazada por el websocket) ---', 'VALOR': ''},
    {'INDICADOR': f'ADVERTENCIA: SICM_RECEPCION_RESUMEN solo tiene datos desde {RECEPCION_MIN_FECHA} (no desde {RANGO_INI}) -- esta casuistica NO cubre los primeros 4 dias del rango pedido', 'VALOR': ''},
    {'INDICADOR': 'Total de tramas recibidas por el websocket (validas + invalidas)', 'VALOR': int(TOTAL_TRAMAS_RECEPCION)},
    {'INDICADOR': 'Tramas rechazadas por informacion GPS invalida (nunca llegan a ser dato GPS)', 'VALOR': int(TOTAL_TRAMAS_INVALIDAS)},
    {'INDICADOR': '% de tramas rechazadas por invalidas', 'VALOR': f'{TOTAL_TRAMAS_INVALIDAS/TOTAL_TRAMAS_RECEPCION*100:.2f}%'},
    {'INDICADOR': 'Empresas con al menos 1 trama invalida', 'VALOR': EMPRESAS_CON_GPS_INVALIDO},
    {'INDICADOR': '--- NOTA METODOLOGICA ---', 'VALOR': ''},
    {'INDICADOR': 'Empresas con fragmentacion GPS severa (<=2 tramas/servicio en promedio) -- en estas, casuisticas 1 y 2 salen en 0 de forma estructural, NO por buen desempeno (no hay 2do punto para evaluar delay/buffer)', 'VALOR': EMPRESAS_FRAGMENTACION_SEVERA},
])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_EJECUTIVO',
    'CAS1_DELAY_POR_EMPRESA', 'CAS1_DELAY_POR_PROVEEDOR',
    'CAS2_FUERA_BUFFER_POR_EMPRESA', 'CAS2_FUERA_BUFFER_POR_PROVEEDOR',
    'CAS3_SIN_PVT_POR_EMPRESA', 'CAS3_SIN_PVT_POR_PROVEEDOR',
    'CAS4_GPS_INVALIDO_POR_EMPRESA', 'CAS4_GPS_INVALIDO_POR_PROVEEDOR', 'CAS4_DETALLE_CODIGOS_RECHAZO',
    'PROVEEDORES_GPS_VIGENTES',
], 'DESCRIPCION': [
    f'KPIs de las 4 casuisticas para el rango {RANGO_INI} a {RANGO_FIN}. Ver advertencia de cobertura de datos para la casuistica 4.',
    'Casuistica 1 (DELAY_REGISTRO > 20 min) por empresa de transporte (RUC_EMPRESA), con % sobre tramas y sobre servicios. FRAGMENTACION_SEVERA=TRUE indica que esta empresa tiene <=2 tramas por servicio en promedio, por lo que el 0/bajo delay no es evidencia de buen desempeno (revisar hoja de fragmentacion GPS aparte).',
    'Mismo indicador de casuistica 1, agregado por PROVEEDOR_GPS (segun token vigente en GPS_EMP_TRANSPORTE_TOKEN).',
    'Casuistica 2 (FUERA_BUFFER, >1km del corredor oficial + desvios) por empresa.',
    'Mismo indicador de casuistica 2, agregado por PROVEEDOR_GPS.',
    'Casuistica 3 (sin programacion PVT vigente ese dia) por empresa: servicios calculados en SICM_KM_SERVICIO_RECALC que la vista V_SICM_KM_SERVICIO_RECALC excluye silenciosamente por no encontrar match en VEHICULOS.PLACAS_OPERATIVAS.',
    'Mismo indicador de casuistica 3, agregado por PROVEEDOR_GPS.',
    f'Casuistica 4 (GPS invalido, rechazado por el websocket antes de convertirse en dato GPS) por empresa, desde SICM_RECEPCION_RESUMEN. ADVERTENCIA: esta tabla solo tiene historico desde {RECEPCION_MIN_FECHA}.',
    'Mismo indicador de casuistica 4, agregado por PROVEEDOR_GPS -- en este caso el proveedor viene directo del campo OPERADOR de SICM_RECEPCION_RESUMEN (quien efectivamente transmitio), no del token vigente.',
    'Desglose de TODOS los codigos de rechazo (TrackErrorCode) que componen la casuistica 4, con su descripcion y cuantas empresas (RUC) los presentan.',
    'Universo de proveedores GPS con token vigente (GPS_EMP_TRANSPORTE_TOKEN.ID_ESTADO=1), tal como se uso para el mapeo RUC->PROVEEDOR_GPS en las casuisticas 1, 2 y 3.',
]})

# ---------- Escribir Excel ----------
dest = '_dbtool/REPORTE_4_CASUISTICAS_GERENCIAL_03jun_02jul.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen_ejecutivo.to_excel(xw, index=False, sheet_name='RESUMEN_EJECUTIVO')
    cas1_empresa.to_excel(xw, index=False, sheet_name='CAS1_DELAY_POR_EMPRESA')
    cas1_proveedor.to_excel(xw, index=False, sheet_name='CAS1_DELAY_POR_PROVEEDOR')
    cas2_empresa.to_excel(xw, index=False, sheet_name='CAS2_FUERA_BUFFER_POR_EMPRESA')
    cas2_proveedor.to_excel(xw, index=False, sheet_name='CAS2_FUERA_BUFFER_POR_PROVEEDOR')
    cas3_empresa.to_excel(xw, index=False, sheet_name='CAS3_SIN_PVT_POR_EMPRESA')
    cas3_proveedor.to_excel(xw, index=False, sheet_name='CAS3_SIN_PVT_POR_PROVEEDOR')
    cas4_empresa.to_excel(xw, index=False, sheet_name='CAS4_GPS_INVALIDO_POR_EMPRESA')
    cas4_proveedor.to_excel(xw, index=False, sheet_name='CAS4_GPS_INVALIDO_POR_PROVEEDOR')
    cod.to_excel(xw, index=False, sheet_name='CAS4_DETALLE_CODIGOS_RECHAZO')
    prov.to_excel(xw, index=False, sheet_name='PROVEEDORES_GPS_VIGENTES')

import openpyxl
wb = openpyxl.load_workbook(dest)
print('Hojas creadas:', wb.sheetnames)

def add_table(name, df):
    ws = wb[name]
    nrows, ncols = df.shape
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=f'TBL_{name}', ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

for name, df in [
    ('CAS1_DELAY_POR_EMPRESA', cas1_empresa), ('CAS1_DELAY_POR_PROVEEDOR', cas1_proveedor),
    ('CAS2_FUERA_BUFFER_POR_EMPRESA', cas2_empresa), ('CAS2_FUERA_BUFFER_POR_PROVEEDOR', cas2_proveedor),
    ('CAS3_SIN_PVT_POR_EMPRESA', cas3_empresa), ('CAS3_SIN_PVT_POR_PROVEEDOR', cas3_proveedor),
    ('CAS4_GPS_INVALIDO_POR_EMPRESA', cas4_empresa), ('CAS4_GPS_INVALIDO_POR_PROVEEDOR', cas4_proveedor),
    ('CAS4_DETALLE_CODIGOS_RECHAZO', cod), ('PROVEEDORES_GPS_VIGENTES', prov),
]:
    add_table(name, df)

# Resaltar fragmentacion severa en las hojas de casuistica 1 y 2
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
for name, df in [('CAS1_DELAY_POR_EMPRESA', cas1_empresa), ('CAS2_FUERA_BUFFER_POR_EMPRESA', cas2_empresa)]:
    ws = wb[name]
    col_frag = list(df.columns).index('FRAGMENTACION_SEVERA') + 1
    for row in range(2, ws.max_row + 1):
        if ws.cell(row=row, column=col_frag).value:
            for c in range(1, df.shape[1] + 1):
                ws.cell(row=row, column=c).fill = red

wb.save(dest)
print('Creado:', dest)
print()
print(resumen_ejecutivo.to_string(index=False))
