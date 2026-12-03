import re
import sys
sys.path.insert(0, '_dbtool')
import numpy as np
import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

# Normalizacion de nombre de proveedor (texto libre, sin catalogo formal en GPS_EMP_TRANSPORTE_TOKEN
# -- misma regla usada en PROVEEDORES_GPS_UNIVERSO.xlsx, para no fragmentar el mismo proveedor en
# variantes de escritura como ABEXA / abexa / Abexa Cloud).
PROVEEDOR_RULES = [
    (r'ABEXA', 'ABEXA'), (r'TELEMATIX', 'TELEMATIX'),
    (r'STRONG.?TRACK|RONG TRACK', 'STRONG TRACK'), (r'SIT.?EXPRES', 'SIT EXPRESS'),
    (r'TIDY', 'TIDY COMPANY'), (r'GYZ.?TEC', 'GYZTEC'), (r'LECOM', 'LECOMPERU'),
    (r'SOLSATEL|SOLTATEL', 'SOLSATEL'), (r'KOTEXI', 'KOTEXI'),
    (r'MS ?GLOBAL|MSGLOBAL', 'MS GLOBAL'), (r'OVERSIGHT', 'OVERSIGHT'), (r'CHALO', 'CHALO'),
    (r'JM SECURITY|JM Security', 'JM SECURITY GLOBAL'), (r'SIMA ITS', 'SIMA ITS'),
    (r'SMART TRAFFIC', 'SMART TRAFFIC'), (r'SMART INDUSTRY', 'SMART INDUSTRY'),
    (r'TCONTUR', 'TCONTUR'), (r'EDSA', 'EDSA'), (r'SATELITE PERU', 'SATELITE PERU'),
    (r'TUMICRO', 'TUMICRO'), (r'GODSAC', 'GODSAC'), (r'VELSAT', 'VELSAT'),
    (r'SEGURIPER', 'SEGURIPER'), (r'GPS PLUS', 'GPS PLUS'), (r'VIPUSA', 'VIPUSA'),
]


def normaliza_proveedor(raw):
    if not raw or pd.isna(raw):
        return 'SIN_NOMBRE_PROVEEDOR'
    s = str(raw).strip()
    for pattern, canon in PROVEEDOR_RULES:
        if re.search(pattern, s, re.IGNORECASE):
            return canon
    return s.strip().upper()

RANGO_INI, RANGO_FIN = '2026-06-03', '2026-07-02'
DIAS_RANGO = 30
QUINCENA1_FIN = '2026-06-17'
QUINCENA2_INI = '2026-06-18'

# Umbrales documentados (ver LEEME)
UMBRAL_FRAGMENTACION_PCT = 5.0     # % servicios de 1 sola trama
UMBRAL_MALA_SENAL_PCT = 25.0       # % tramas fuera de ruta o descartadas (baseline global ~17%)
UMBRAL_CONTINUIDAD_PCT = 80.0      # % dias del rango con al menos 1 servicio registrado

# ---------- 1. Universo: empresas con token GPS habilitado durante el periodo ----------
# Criterio (corregido): ID_ESTADO=1 Y el periodo de vigencia declarado (FECHA_REG..FECHA_VENCIMIENTO)
# se solapa con el rango 03jun-02jul, SIN exigir que siga vigente HOY (la vigencia actual es un
# acto administrativo de ATU, no evidencia tecnica del proveedor). Empresas sin ningun registro que
# se solape con el rango quedan FUERA de todo este analisis (asi lo pidio el usuario).
universo = parse_blocks('_dbtool/ev2_universo_proveedor_periodo.out')[0]
universo['RUC_EMPRESA'] = universo['RUC_EMPRESA'].astype(str)
universo = universo.rename(columns={'NOMBRE_EMPRESA_TRANSPORTE': 'EMPRESA', 'OPERADOR_TECNOLOGICO': 'PROVEEDOR_GPS_ORIGINAL'})
universo['PROVEEDOR_GPS'] = universo['PROVEEDOR_GPS_ORIGINAL'].apply(normaliza_proveedor)
RUCS_UNIVERSO = set(universo['RUC_EMPRESA'])

empresa_nombre = universo.groupby('RUC_EMPRESA')['EMPRESA'].agg(lambda s: s.mode().iloc[0]).to_dict()
proveedores_por_empresa = universo.groupby('RUC_EMPRESA')['PROVEEDOR_GPS'].agg(lambda s: ' / '.join(sorted(set(s)))).to_dict()

# ---------- 2. Calidad de señal y continuidad de transmisión (SICM_KM_SERVICIO_RECALC, sin tocar TRAZA) ----------
calidad = parse_blocks('_dbtool/ev2_calidad_continuidad_empresa.out')[0]
calidad['RUC_EMPRESA'] = calidad['RUC_EMPRESA'].astype(str)
calidad['PCT_DESCARTE'] = ((calidad['TRAMAS_FUERA_RUTA'] + calidad['TRAMAS_DESCARTADAS']) / calidad['TRAMAS_TOTAL'] * 100).round(2)
calidad['PCT_CONTINUIDAD'] = (calidad['DIAS_CON_ACTIVIDAD'] / DIAS_RANGO * 100).round(1)

# ---------- 3. Multiviaje (reutiliza consulta ya corrida sobre V_SICM_KM_SERVICIO_RECALC) ----------
mv_blocks = parse_blocks('_dbtool/ev_multiviaje_03jun_02jul.out')
mv_emp_ruta, mv_total_servicios, mv_servicios_tope, mv_detalle = mv_blocks
mv_emp_ruta['RUC_EMPRESA'] = mv_emp_ruta['RUC_EMPRESA'].astype(str)
mv_detalle['RUC_EMPRESA'] = mv_detalle['RUC_EMPRESA'].astype(str)
mv_ruc = mv_emp_ruta.groupby('RUC_EMPRESA').agg(
    KM_PERDIDO_MULTIVIAJE=('KM_PERDIDO_TOTAL', 'sum'),
    SERVICIOS_MULTIVIAJE=('SERVICIOS_AFECTADOS', 'sum'),
).reset_index()

# ---------- 4. Fragmentacion (reutiliza consulta ya corrida) ----------
frag = parse_blocks('_dbtool/ev_fragmentacion_03jun_02jul.out')[0]
frag['RUC_EMPRESA'] = frag['RUC_EMPRESA'].astype(str)

# ---------- 5. Motivo descarte global + bitacora (evidencia de que el sistema funciono, sin cambios) ----------
motivo_global, tramas_resumen = parse_blocks('_dbtool/ev_motivo_descarte_03jun_02jul.out')
motivo_global['PCT_POSTEOS'] = (motivo_global['POSTEOS'] / motivo_global['POSTEOS'].sum() * 100).round(3)
bitacora = parse_blocks('_dbtool/ev_bitacora_03jun_02jul.out')[0]
DIAS_CON_CARGA_OK = int((bitacora['ESTADO'] == 'OK').sum())

# ---------- 6. No-programacion (administrativa, se muestra aparte, NO se atribuye al proveedor) ----------
prog = parse_blocks('_dbtool/ev_prog_empresa_dia_03jun_02jul.out')[0]
prog['RUC'] = prog['RUC'].astype(str)
prog['PCT_PROGRAMADO'] = pd.to_numeric(prog['PCT_PROGRAMADO'], errors='coerce')
prog['DIA'] = prog['DIA'].astype(str)

def resumen_reincidencia(df, sufijo):
    g = df.groupby('RUC').agg(
        DIAS_EVALUADOS=('DIA', 'count'),
        DIAS_SIN_PROGRAMAR=('PCT_PROGRAMADO', lambda s: int((s.fillna(0) == 0).sum())),
    ).reset_index()
    g.columns = ['RUC'] + [f'{c}_{sufijo}' if c != 'RUC' else c for c in g.columns[1:]]
    return g

r_total = resumen_reincidencia(prog, 'TOTAL')
r_q1 = resumen_reincidencia(prog[prog['DIA'] <= QUINCENA1_FIN], 'Q1_03al17jun')
r_q2 = resumen_reincidencia(prog[prog['DIA'] >= QUINCENA2_INI], 'Q2_18jun_al_02jul')
info_emp = prog[['RUC', 'OPERADOR', 'FLOTA_AUTORIDAD']].drop_duplicates('RUC')
reincidencia = info_emp.merge(r_total, on='RUC').merge(r_q1, on='RUC').merge(r_q2, on='RUC')
reincidencia['SIGUE_FALLANDO_Q2'] = reincidencia['DIAS_SIN_PROGRAMAR_Q2_18jun_al_02jul'] >= (reincidencia['DIAS_EVALUADOS_Q2_18jun_al_02jul'] / 2)
reincidentes_persistentes = reincidencia[reincidencia['SIGUE_FALLANDO_Q2'] & (reincidencia['DIAS_SIN_PROGRAMAR_Q1_03al17jun'] > 0)].copy()
reincidentes_persistentes = reincidentes_persistentes.sort_values('DIAS_SIN_PROGRAMAR_TOTAL', ascending=False)

# =====================================================================================
# PARTE 1 -- EMPRESA_SCORECARD: evidencia primordial, 1 fila por empresa del universo
# =====================================================================================
sc = pd.DataFrame({'RUC_EMPRESA': sorted(RUCS_UNIVERSO)})
sc['EMPRESA'] = sc['RUC_EMPRESA'].map(empresa_nombre)
sc['PROVEEDOR_GPS'] = sc['RUC_EMPRESA'].map(proveedores_por_empresa)
sc = sc.merge(calidad[['RUC_EMPRESA', 'SERVICIOS_TOTAL', 'DIAS_CON_ACTIVIDAD', 'KM_TOTAL', 'PCT_DESCARTE', 'PCT_CONTINUIDAD']], on='RUC_EMPRESA', how='left')
sc = sc.merge(mv_ruc, on='RUC_EMPRESA', how='left')
sc = sc.merge(frag[['RUC_EMPRESA', 'PCT_1_TRAMA']], on='RUC_EMPRESA', how='left')
sc = sc.merge(reincidencia[['RUC', 'DIAS_SIN_PROGRAMAR_TOTAL', 'DIAS_EVALUADOS_TOTAL', 'SIGUE_FALLANDO_Q2']], left_on='RUC_EMPRESA', right_on='RUC', how='left').drop(columns=['RUC'])

for c in ['DIAS_CON_ACTIVIDAD', 'KM_TOTAL', 'KM_PERDIDO_MULTIVIAJE', 'SERVICIOS_MULTIVIAJE', 'PCT_1_TRAMA', 'DIAS_SIN_PROGRAMAR_TOTAL']:
    sc[c] = sc[c].fillna(0)
sc['PCT_CONTINUIDAD'] = sc['PCT_CONTINUIDAD'].fillna(0)
sc['PCT_DESCARTE'] = sc['PCT_DESCARTE']  # NaN si nunca transmitio -> se deja en blanco, no se puede medir calidad de señal sin tramas

sc['TIENE_MULTIVIAJE'] = sc['KM_PERDIDO_MULTIVIAJE'] > 0
sc['TIENE_FRAGMENTACION_ALTA'] = sc['PCT_1_TRAMA'] >= UMBRAL_FRAGMENTACION_PCT
sc['TIENE_MALA_SENAL'] = sc['PCT_DESCARTE'] >= UMBRAL_MALA_SENAL_PCT
sc['TIENE_BAJA_CONTINUIDAD'] = sc['PCT_CONTINUIDAD'] < UMBRAL_CONTINUIDAD_PCT
sc['TIENE_NO_PROGRAMACION'] = sc['DIAS_SIN_PROGRAMAR_TOTAL'] > 0
sc['CANT_PROBLEMAS_TECNICOS'] = sc[['TIENE_MULTIVIAJE', 'TIENE_FRAGMENTACION_ALTA', 'TIENE_MALA_SENAL', 'TIENE_BAJA_CONTINUIDAD']].sum(axis=1)

sc = sc.sort_values(['CANT_PROBLEMAS_TECNICOS', 'KM_PERDIDO_MULTIVIAJE'], ascending=[False, False])
sc = sc[['RUC_EMPRESA', 'EMPRESA', 'PROVEEDOR_GPS', 'SERVICIOS_TOTAL', 'DIAS_CON_ACTIVIDAD', 'PCT_CONTINUIDAD',
         'KM_TOTAL', 'KM_PERDIDO_MULTIVIAJE', 'SERVICIOS_MULTIVIAJE', 'PCT_1_TRAMA', 'PCT_DESCARTE',
         'DIAS_SIN_PROGRAMAR_TOTAL', 'SIGUE_FALLANDO_Q2',
         'TIENE_MULTIVIAJE', 'TIENE_FRAGMENTACION_ALTA', 'TIENE_MALA_SENAL', 'TIENE_BAJA_CONTINUIDAD',
         'TIENE_NO_PROGRAMACION', 'CANT_PROBLEMAS_TECNICOS']]

# =====================================================================================
# PARTE 2 -- EMPRESA_PROVEEDOR_VINCULO: tabla informativa (todas las filas de token del periodo)
# =====================================================================================
vinculo = universo[['RUC_EMPRESA', 'EMPRESA', 'PROVEEDOR_GPS', 'PROVEEDOR_GPS_ORIGINAL', 'ID_ESTADO', 'FECHA_REG', 'FECHA_VENCIMIENTO']].copy()
vinculo = vinculo.sort_values(['PROVEEDOR_GPS', 'RUC_EMPRESA'])

# =====================================================================================
# PARTE 3 -- RANKING_PROVEEDORES_GPS: se explota cada empresa a TODOS sus proveedores del periodo
# =====================================================================================
explode = universo[['RUC_EMPRESA', 'PROVEEDOR_GPS']].drop_duplicates()
explode = explode.merge(sc.drop(columns=['PROVEEDOR_GPS']), on='RUC_EMPRESA', how='left')

ranking_prov = explode.groupby('PROVEEDOR_GPS').agg(
    EMPRESAS=('RUC_EMPRESA', 'nunique'),
    EMPRESAS_CON_MULTIVIAJE=('TIENE_MULTIVIAJE', 'sum'),
    KM_PERDIDO_MULTIVIAJE_TOTAL=('KM_PERDIDO_MULTIVIAJE', 'sum'),
    KM_PERDIDO_MULTIVIAJE_PROM_EMPRESA=('KM_PERDIDO_MULTIVIAJE', 'mean'),
    EMPRESAS_CON_FRAGMENTACION_ALTA=('TIENE_FRAGMENTACION_ALTA', 'sum'),
    EMPRESAS_CON_MALA_SENAL=('TIENE_MALA_SENAL', 'sum'),
    EMPRESAS_CON_BAJA_CONTINUIDAD=('TIENE_BAJA_CONTINUIDAD', 'sum'),
    PROM_PCT_CONTINUIDAD=('PCT_CONTINUIDAD', 'mean'),
    PROM_PCT_DESCARTE=('PCT_DESCARTE', 'mean'),
).reset_index()

for base, num in [('PCT_EMPRESAS_CON_MULTIVIAJE', 'EMPRESAS_CON_MULTIVIAJE'),
                   ('PCT_EMPRESAS_CON_FRAGMENTACION_ALTA', 'EMPRESAS_CON_FRAGMENTACION_ALTA'),
                   ('PCT_EMPRESAS_CON_MALA_SENAL', 'EMPRESAS_CON_MALA_SENAL'),
                   ('PCT_EMPRESAS_CON_BAJA_CONTINUIDAD', 'EMPRESAS_CON_BAJA_CONTINUIDAD')]:
    ranking_prov[base] = (ranking_prov[num] / ranking_prov['EMPRESAS'] * 100).round(1)

ranking_prov['TASA_PROBLEMAS_PROMEDIO'] = ranking_prov[[
    'PCT_EMPRESAS_CON_MULTIVIAJE', 'PCT_EMPRESAS_CON_FRAGMENTACION_ALTA',
    'PCT_EMPRESAS_CON_MALA_SENAL', 'PCT_EMPRESAS_CON_BAJA_CONTINUIDAD']].mean(axis=1).round(1)
ranking_prov['KM_PERDIDO_MULTIVIAJE_TOTAL'] = ranking_prov['KM_PERDIDO_MULTIVIAJE_TOTAL'].round(2)
ranking_prov['KM_PERDIDO_MULTIVIAJE_PROM_EMPRESA'] = ranking_prov['KM_PERDIDO_MULTIVIAJE_PROM_EMPRESA'].round(2)
ranking_prov['PROM_PCT_CONTINUIDAD'] = ranking_prov['PROM_PCT_CONTINUIDAD'].round(1)
ranking_prov['PROM_PCT_DESCARTE'] = ranking_prov['PROM_PCT_DESCARTE'].round(1)

MIN_EMPRESAS_RANKING = 2
ranking_prov_full = ranking_prov[ranking_prov['EMPRESAS'] >= MIN_EMPRESAS_RANKING].copy()
ranking_prov_full = ranking_prov_full.sort_values('TASA_PROBLEMAS_PROMEDIO', ascending=False)
ranking_prov_excluidos = ranking_prov[ranking_prov['EMPRESAS'] < MIN_EMPRESAS_RANKING]['PROVEEDOR_GPS'].tolist()

ranking_prov_full = ranking_prov_full[['PROVEEDOR_GPS', 'EMPRESAS', 'TASA_PROBLEMAS_PROMEDIO',
    'EMPRESAS_CON_MULTIVIAJE', 'PCT_EMPRESAS_CON_MULTIVIAJE', 'KM_PERDIDO_MULTIVIAJE_TOTAL', 'KM_PERDIDO_MULTIVIAJE_PROM_EMPRESA',
    'EMPRESAS_CON_FRAGMENTACION_ALTA', 'PCT_EMPRESAS_CON_FRAGMENTACION_ALTA',
    'EMPRESAS_CON_MALA_SENAL', 'PCT_EMPRESAS_CON_MALA_SENAL', 'PROM_PCT_DESCARTE',
    'EMPRESAS_CON_BAJA_CONTINUIDAD', 'PCT_EMPRESAS_CON_BAJA_CONTINUIDAD', 'PROM_PCT_CONTINUIDAD']]

# ---------- Resumen ejecutivo ----------
resumen_ejecutivo = pd.DataFrame([
    {'INDICADOR': 'Rango analizado (primera armada del subsidio)', 'VALOR': f'{RANGO_INI} a {RANGO_FIN}'},
    {'INDICADOR': 'Criterio de universo (CORREGIDO)', 'VALOR': 'Empresas con token GPS habilitado (ID_ESTADO=1) cuyo periodo de vigencia (FECHA_REG..FECHA_VENCIMIENTO) se solapa con el rango -- sin exigir que siga vigente hoy'},
    {'INDICADOR': 'Empresas en el universo del analisis', 'VALOR': len(sc)},
    {'INDICADOR': 'Empresas excluidas por no tener NINGUN token registrado en el periodo', 'VALOR': 'No aplica a este informe (fuera de alcance, segun definicion del usuario)'},
    {'INDICADOR': 'Dias del rango con carga _recalc en estado OK (bitacora SICM_KM_CARGA)', 'VALOR': f'{DIAS_CON_CARGA_OK} de {DIAS_RANGO}'},
    {'INDICADOR': 'Empresas del universo con multiviaje (KM perdido > 0)', 'VALOR': int(sc['TIENE_MULTIVIAJE'].sum())},
    {'INDICADOR': f'Empresas del universo con fragmentacion alta (>={UMBRAL_FRAGMENTACION_PCT}% servicios 1 trama)', 'VALOR': int(sc['TIENE_FRAGMENTACION_ALTA'].sum())},
    {'INDICADOR': f'Empresas del universo con mala señal (>={UMBRAL_MALA_SENAL_PCT}% tramas fuera de ruta/descartadas)', 'VALOR': int(sc['TIENE_MALA_SENAL'].sum())},
    {'INDICADOR': f'Empresas del universo con baja continuidad (<{UMBRAL_CONTINUIDAD_PCT}% de dias con actividad)', 'VALOR': int(sc['TIENE_BAJA_CONTINUIDAD'].sum())},
    {'INDICADOR': 'Empresas del universo sin NINGUN problema tecnico detectado', 'VALOR': int((sc['CANT_PROBLEMAS_TECNICOS'] == 0).sum())},
    {'INDICADOR': 'Empresas del universo con dias sin programar (falla administrativa, no atribuible al proveedor)', 'VALOR': int(sc['TIENE_NO_PROGRAMACION'].sum())},
    {'INDICADOR': 'Proveedores GPS evaluados en el ranking (2+ empresas clientes en el universo)', 'VALOR': len(ranking_prov_full)},
])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_EJECUTIVO', 'BITACORA_SISTEMA_DIARIA', 'MOTIVO_DESCARTE_GLOBAL',
    'EMPRESA_SCORECARD', 'EMPRESA_PROVEEDOR_VINCULO', 'RANKING_PROVEEDORES_GPS',
    'REINCIDENCIA_NO_PROGRAMACION', 'REINCIDENTES_PERSISTENTES_Q2',
    'CASUISTICA_MULTIVIAJE_EMP_RUTA', 'CASUISTICA_MULTIVIAJE_DETALLE', 'FRAGMENTACION_GPS_EMPRESA',
], 'DESCRIPCION': [
    'Indicadores clave. IMPORTANTE: el universo de este informe son las empresas que tuvieron un token GPS HABILITADO en algun momento del rango 03jun-02jul (segun FECHA_REG/FECHA_VENCIMIENTO declaradas), sin exigir que el token siga vigente hoy -- la vigencia actual es un acto administrativo de ATU, no evidencia tecnica del proveedor. Empresas sin ningun token registrado en el periodo quedan fuera de todo el analisis.',
    'Bitacora diaria de SICM_KM_CARGA. Evidencia de que _recalc proceso TODOS los dias del rango sin caidas (ESTADO=OK, CUADRA=S).',
    'Distribucion agregada de MOTIVO_DESCARTE sobre las tramas GPS del rango. Evidencia de que el sistema aplica reglas objetivas y documentadas de descarte, iguales para todos.',
    'PARTE 1 (evidencia primordial): 1 fila por empresa del universo, con sus 4 metricas tecnicas atribuibles al proveedor GPS (multiviaje, fragmentacion, calidad de señal, continuidad de transmision) + no-programacion aparte (esta ultima es una falla administrativa de la empresa -- no declarar su flota operativa -- y por eso NO se usa para calificar al proveedor). Umbrales de cada bandera documentados en RESUMEN_EJECUTIVO.',
    'PARTE 2: vinculo empresa-proveedor tal como esta registrado en GPS_EMP_TRANSPORTE_TOKEN para el periodo (todas las filas que se solapan con el rango, incluye fecha de registro y vencimiento como dato informativo). Una empresa con 2 proveedores en el periodo aparece 2 veces.',
    'PARTE 3 (consecuencia): ranking de proveedores GPS ordenado por TASA_PROBLEMAS_PROMEDIO (promedio de los 4 % normalizados: empresas con multiviaje, fragmentacion alta, mala señal y baja continuidad, sobre el total de sus empresas clientes en el universo). Empresas con mas de 1 proveedor en el periodo se cuentan para TODOS sus proveedores. Filtrado a proveedores con 2+ empresas clientes para evitar ruido de muestra chica' + (f' (excluidos por muestra chica: {", ".join(ranking_prov_excluidos)})' if ranking_prov_excluidos else '') + '.',
    'Por empresa (padron TM_VEHICULO/TR_EMPRESA_RUTA/TUC, no depende del token): dias sin programar su flota autorizada, total y por quincena (Q1: 03-17jun antes/durante habilitacion retroactiva; Q2: 18jun-02jul despues).',
    'Empresas que fallaban en Q1 Y siguen fallando en Q2 pese a la oportunidad de habilitacion retroactiva -- evidencia de reincidencia real.',
    'Casuistica "1 despacho = varios viajes": resumen por empresa+ruta con KM real/aprobado/perdido. Evidencia de respaldo SIN filtrar por universo de token (incluye TODAS las empresas con esta casuistica en V_SICM_KM_SERVICIO_RECALC).',
    'Detalle viaje por viaje de la casuistica multiviaje (82,459 filas), con monto en soles perdido segun CARROCERIA_SUBSIDIO. Evidencia de respaldo sin filtrar por universo de token.',
    'Ranking de empresas (>=20 servicios) por % de servicios de 1 sola trama (fragmentacion, patron tipo Consorcio Briza). Evidencia de respaldo sin filtrar por universo de token.',
]})

# ---------- Escribir Excel ----------
dest = 'DOCUMENTOS_GENERADOS_09_07_2026/EVIDENCIA_EMPRESAS_PROVEEDORES_GPS_03jun_02jul.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen_ejecutivo.to_excel(xw, index=False, sheet_name='RESUMEN_EJECUTIVO')
    bitacora.to_excel(xw, index=False, sheet_name='BITACORA_SISTEMA_DIARIA')
    motivo_global.to_excel(xw, index=False, sheet_name='MOTIVO_DESCARTE_GLOBAL')
    tramas_resumen.to_excel(xw, index=False, sheet_name='MOTIVO_DESCARTE_GLOBAL', startrow=len(motivo_global) + 3)
    sc.to_excel(xw, index=False, sheet_name='EMPRESA_SCORECARD')
    vinculo.to_excel(xw, index=False, sheet_name='EMPRESA_PROVEEDOR_VINCULO')
    ranking_prov_full.to_excel(xw, index=False, sheet_name='RANKING_PROVEEDORES_GPS')
    reincidencia.to_excel(xw, index=False, sheet_name='REINCIDENCIA_NO_PROGRAMACION')
    reincidentes_persistentes.to_excel(xw, index=False, sheet_name='REINCIDENTES_PERSISTENTES_Q2')
    mv_emp_ruta.to_excel(xw, index=False, sheet_name='CASUISTICA_MULTIVIAJE_EMP_RUTA')
    mv_detalle.to_excel(xw, index=False, sheet_name='CASUISTICA_MULTIVIAJE_DETALLE')
    frag.to_excel(xw, index=False, sheet_name='FRAGMENTACION_GPS_EMPRESA')

import openpyxl
wb = openpyxl.load_workbook(dest)
print('Hojas creadas:', wb.sheetnames)
assert len(wb.sheetnames) == 12, f'Se esperaban 12 hojas, hay {len(wb.sheetnames)}'

green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['EMPRESA_SCORECARD'], *sc.shape, 'TBL_SCORECARD')
add_table(wb['EMPRESA_PROVEEDOR_VINCULO'], *vinculo.shape, 'TBL_VINCULO')
add_table(wb['RANKING_PROVEEDORES_GPS'], *ranking_prov_full.shape, 'TBL_RANKING')
add_table(wb['REINCIDENCIA_NO_PROGRAMACION'], *reincidencia.shape, 'TBL_REINCIDENCIA')
if len(reincidentes_persistentes):
    add_table(wb['REINCIDENTES_PERSISTENTES_Q2'], *reincidentes_persistentes.shape, 'TBL_REINC_PERSIST')
add_table(wb['CASUISTICA_MULTIVIAJE_EMP_RUTA'], *mv_emp_ruta.shape, 'TBL_MV_EMP_RUTA')
add_table(wb['CASUISTICA_MULTIVIAJE_DETALLE'], *mv_detalle.shape, 'TBL_MV_DETALLE')
add_table(wb['FRAGMENTACION_GPS_EMPRESA'], *frag.shape, 'TBL_FRAG')
add_table(wb['BITACORA_SISTEMA_DIARIA'], *bitacora.shape, 'TBL_BITACORA')
add_table(wb['MOTIVO_DESCARTE_GLOBAL'], *motivo_global.shape, 'TBL_MOTIVO')

ws = wb['BITACORA_SISTEMA_DIARIA']
col = list(bitacora.columns).index('ESTADO') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    ws.cell(row=row, column=col).fill = green if v == 'OK' else red

ws = wb['EMPRESA_SCORECARD']
for flag in ['TIENE_MULTIVIAJE', 'TIENE_FRAGMENTACION_ALTA', 'TIENE_MALA_SENAL', 'TIENE_BAJA_CONTINUIDAD', 'TIENE_NO_PROGRAMACION']:
    col = list(sc.columns).index(flag) + 1
    for row in range(2, ws.max_row + 1):
        v = ws.cell(row=row, column=col).value
        ws.cell(row=row, column=col).fill = red if v else green

wb.save(dest)
print('Creado:', dest)
print()
print(resumen_ejecutivo.to_string(index=False))
print()
print('Ranking proveedores (peor a mejor por TASA_PROBLEMAS_PROMEDIO):')
print(ranking_prov_full.to_string(index=False))

# ---------- JSON para el dashboard ----------
import json

def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    try:
        if pd.isna(o):
            return None
    except (TypeError, ValueError):
        pass
    return o

dashboard_data = {
    'rango': f'{RANGO_INI} al {RANGO_FIN}',
    'umbrales': {'fragmentacion_pct': UMBRAL_FRAGMENTACION_PCT, 'mala_senal_pct': UMBRAL_MALA_SENAL_PCT, 'continuidad_pct': UMBRAL_CONTINUIDAD_PCT},
    'kpis': {
        'dias_ok': DIAS_CON_CARGA_OK, 'dias_total': DIAS_RANGO,
        'empresas_universo': len(sc),
        'empresas_multiviaje': int(sc['TIENE_MULTIVIAJE'].sum()),
        'empresas_fragmentacion_alta': int(sc['TIENE_FRAGMENTACION_ALTA'].sum()),
        'empresas_mala_senal': int(sc['TIENE_MALA_SENAL'].sum()),
        'empresas_baja_continuidad': int(sc['TIENE_BAJA_CONTINUIDAD'].sum()),
        'empresas_sin_problemas': int((sc['CANT_PROBLEMAS_TECNICOS'] == 0).sum()),
        'empresas_no_programacion': int(sc['TIENE_NO_PROGRAMACION'].sum()),
        'total_proveedores_ranking': len(ranking_prov_full),
        'km_perdido_total_universo': float(sc['KM_PERDIDO_MULTIVIAJE'].sum()),
    },
    'bitacora': bitacora[['DIA', 'ESTADO', 'SERVICIOS', 'KM']].to_dict('records'),
    'motivo_descarte': motivo_global[['MOTIVO', 'PCT_POSTEOS', 'POSTEOS']].to_dict('records'),
    'ranking_proveedores': ranking_prov_full.to_dict('records'),
    'empresa_scorecard_top': sc.head(25).to_dict('records'),
    'reincidentes_top': reincidentes_persistentes.head(15)[['OPERADOR', 'DIAS_SIN_PROGRAMAR_TOTAL', 'DIAS_SIN_PROGRAMAR_Q1_03al17jun', 'DIAS_SIN_PROGRAMAR_Q2_18jun_al_02jul']].to_dict('records'),
}
with open('DOCUMENTOS_GENERADOS_09_07_2026/dashboard_data_v2.json', 'w', encoding='utf-8') as f:
    json.dump(clean(dashboard_data), f, ensure_ascii=False, indent=2)
print()
print('Creado: DOCUMENTOS_GENERADOS_09_07_2026/dashboard_data_v2.json')
