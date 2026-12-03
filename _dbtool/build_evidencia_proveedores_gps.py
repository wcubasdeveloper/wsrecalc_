import sys
sys.path.insert(0, '_dbtool')
import numpy as np
import pandas as pd
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from ev_common import parse_blocks

RANGO_INI, RANGO_FIN = '2026-06-03', '2026-07-02'
QUINCENA1_FIN = '2026-06-17'  # primera quincena: 03-17 jun
QUINCENA2_INI = '2026-06-18'  # segunda quincena: 18jun-02jul (post- oportunidad retroactiva)

# ---------- 1. Cargar mapeo RUC -> PROVEEDOR_GPS (ya construido, solo tokens vigentes) ----------
prov = pd.read_excel('src/Presentation.WebSocket/REPORTES_SUBSIDIO/PROVEEDORES_GPS_UNIVERSO.xlsx', sheet_name='DETALLE_EMPRESA')
prov['RUC'] = prov['RUC'].astype(str)
prov_por_ruc = prov.groupby('RUC').agg(PROVEEDOR_GPS=('PROVEEDOR_GPS', lambda s: ' / '.join(sorted(set(s)))),
                                        TRANSMITIO_ALGUNA_VEZ=('TRANSMITIO_ALGUNA_VEZ', 'max'),
                                        TIENE_KM_SUBSIDIO=('TIENE_KM_SUBSIDIO', 'max')).reset_index()

def con_proveedor(df, ruc_col='RUC_EMPRESA'):
    df = df.copy()
    df[ruc_col] = df[ruc_col].astype(str)
    df = df.merge(prov_por_ruc[['RUC', 'PROVEEDOR_GPS']], left_on=ruc_col, right_on='RUC', how='left')
    df['PROVEEDOR_GPS'] = df['PROVEEDOR_GPS'].fillna('SIN_TOKEN_VIGENTE')
    if 'RUC' in df.columns and ruc_col != 'RUC':
        df = df.drop(columns=['RUC'])
    return df

# ---------- 2. Multiviaje (1 despacho = varios viajes) ----------
mv_blocks = parse_blocks('_dbtool/ev_multiviaje_03jun_02jul.out')
mv_emp_ruta, mv_total_servicios, mv_servicios_tope, mv_detalle = mv_blocks
mv_emp_ruta = con_proveedor(mv_emp_ruta)
mv_detalle = con_proveedor(mv_detalle)
TOTAL_SERVICIOS_PERIODO = int(mv_total_servicios['TOTAL_SERVICIOS'].iloc[0])
TOTAL_SERVICIOS_MULTIVIAJE = int(mv_servicios_tope['SERVICIOS_CON_TOPE'].iloc[0])

# ---------- 3. Fragmentacion (tipo Consorcio Briza) ----------
frag_blocks = parse_blocks('_dbtool/ev_fragmentacion_03jun_02jul.out')
frag = con_proveedor(frag_blocks[0])
frag = frag.sort_values('PCT_1_TRAMA', ascending=False)

# ---------- 4. Motivo descarte global (evidencia de reglas objetivas del sistema) ----------
md_blocks = parse_blocks('_dbtool/ev_motivo_descarte_03jun_02jul.out')
motivo_global, tramas_resumen = md_blocks
motivo_global['PCT_POSTEOS'] = (motivo_global['POSTEOS'] / motivo_global['POSTEOS'].sum() * 100).round(3)

# ---------- 5. Bitacora SICM_KM_CARGA (evidencia de disponibilidad del sistema) ----------
bit_blocks = parse_blocks('_dbtool/ev_bitacora_03jun_02jul.out')
bitacora = bit_blocks[0]
DIAS_CON_CARGA_OK = int((bitacora['ESTADO'] == 'OK').sum())
DIAS_TOTAL_RANGO = len(bitacora)

# ---------- 6. Programacion diaria por empresa (reincidencia) ----------
prog_blocks = parse_blocks('_dbtool/ev_prog_empresa_dia_03jun_02jul.out')
prog = prog_blocks[0]
prog['RUC'] = prog['RUC'].astype(str)
prog['PCT_PROGRAMADO'] = pd.to_numeric(prog['PCT_PROGRAMADO'], errors='coerce')
prog['DIA'] = prog['DIA'].astype(str)

def resumen_reincidencia(df, sufijo):
    g = df.groupby('RUC').agg(
        DIAS_EVALUADOS=('DIA', 'count'),
        DIAS_SIN_PROGRAMAR=('PCT_PROGRAMADO', lambda s: int((s.fillna(0) == 0).sum())),
        DIAS_PROGRAMACION_PARCIAL=('PCT_PROGRAMADO', lambda s: int(((s.fillna(0) > 0) & (s.fillna(0) < 100)).sum())),
        DIAS_PROGRAMACION_COMPLETA=('PCT_PROGRAMADO', lambda s: int((s.fillna(0) >= 100).sum())),
        PROM_PCT_PROGRAMADO=('PCT_PROGRAMADO', 'mean'),
    ).reset_index()
    g.columns = ['RUC'] + [f'{c}_{sufijo}' if c != 'RUC' else c for c in g.columns[1:]]
    return g

r_total = resumen_reincidencia(prog, 'TOTAL')
r_q1 = resumen_reincidencia(prog[prog['DIA'] <= QUINCENA1_FIN], 'Q1_03al17jun')
r_q2 = resumen_reincidencia(prog[prog['DIA'] >= QUINCENA2_INI], 'Q2_18jun_al_02jul')

info_emp = prog[['RUC', 'OPERADOR', 'FLOTA_AUTORIDAD']].drop_duplicates('RUC')
reincidencia = info_emp.merge(r_total, on='RUC').merge(r_q1, on='RUC').merge(r_q2, on='RUC')
reincidencia = con_proveedor(reincidencia, ruc_col='RUC')
reincidencia['PROM_PCT_PROGRAMADO_TOTAL'] = reincidencia['PROM_PCT_PROGRAMADO_TOTAL'].round(1)
reincidencia['PROM_PCT_PROGRAMADO_Q1_03al17jun'] = reincidencia['PROM_PCT_PROGRAMADO_Q1_03al17jun'].round(1)
reincidencia['PROM_PCT_PROGRAMADO_Q2_18jun_al_02jul'] = reincidencia['PROM_PCT_PROGRAMADO_Q2_18jun_al_02jul'].round(1)
# Empresas que SIGUEN sin programar en la 2da quincena (tuvieron oportunidad de habilitarse retroactivamente)
reincidencia['SIGUE_FALLANDO_Q2'] = reincidencia['DIAS_SIN_PROGRAMAR_Q2_18jun_al_02jul'] >= (reincidencia['DIAS_EVALUADOS_Q2_18jun_al_02jul'] / 2)
reincidencia = reincidencia.sort_values('DIAS_SIN_PROGRAMAR_TOTAL', ascending=False)

reincidentes_persistentes = reincidencia[reincidencia['SIGUE_FALLANDO_Q2'] & (reincidencia['DIAS_SIN_PROGRAMAR_Q1_03al17jun'] > 0)].copy()
reincidentes_persistentes = reincidentes_persistentes.sort_values('DIAS_SIN_PROGRAMAR_TOTAL', ascending=False)

# ---------- 7. Ranking de proveedores GPS por incidencia en las 3 casuisticas ----------
mv_ruc = mv_emp_ruta.groupby('RUC_EMPRESA').agg(KM_PERDIDO_MULTIVIAJE=('KM_PERDIDO_TOTAL', 'sum'),
                                                 SERVICIOS_MULTIVIAJE=('SERVICIOS_AFECTADOS', 'sum')).reset_index()
mv_ruc['RUC_EMPRESA'] = mv_ruc['RUC_EMPRESA'].astype(str)

emp_scorecard = prov_por_ruc[['RUC', 'PROVEEDOR_GPS']].copy()
emp_scorecard = emp_scorecard.merge(mv_ruc, left_on='RUC', right_on='RUC_EMPRESA', how='left').drop(columns=['RUC_EMPRESA'])
emp_scorecard = emp_scorecard.merge(frag[['RUC_EMPRESA', 'PCT_1_TRAMA', 'TOTAL_SERVICIOS', 'OPERADOR']], left_on='RUC', right_on='RUC_EMPRESA', how='left').drop(columns=['RUC_EMPRESA'])
emp_scorecard = emp_scorecard.merge(reincidencia[['RUC', 'DIAS_SIN_PROGRAMAR_TOTAL', 'DIAS_EVALUADOS_TOTAL', 'SIGUE_FALLANDO_Q2']], on='RUC', how='left')
emp_scorecard['KM_PERDIDO_MULTIVIAJE'] = emp_scorecard['KM_PERDIDO_MULTIVIAJE'].fillna(0)
emp_scorecard['TIENE_MULTIVIAJE'] = emp_scorecard['KM_PERDIDO_MULTIVIAJE'] > 0
emp_scorecard['TIENE_FRAGMENTACION_ALTA'] = emp_scorecard['PCT_1_TRAMA'].fillna(0) >= 5
emp_scorecard['TIENE_DIAS_SIN_PROGRAMAR'] = emp_scorecard['DIAS_SIN_PROGRAMAR_TOTAL'].fillna(0) > 0

ranking_prov = emp_scorecard.groupby('PROVEEDOR_GPS').agg(
    EMPRESAS=('RUC', 'nunique'),
    EMPRESAS_CON_MULTIVIAJE=('TIENE_MULTIVIAJE', 'sum'),
    KM_PERDIDO_MULTIVIAJE_TOTAL=('KM_PERDIDO_MULTIVIAJE', 'sum'),
    EMPRESAS_CON_FRAGMENTACION_ALTA=('TIENE_FRAGMENTACION_ALTA', 'sum'),
    EMPRESAS_CON_DIAS_SIN_PROGRAMAR=('TIENE_DIAS_SIN_PROGRAMAR', 'sum'),
    EMPRESAS_SIGUEN_FALLANDO_Q2=('SIGUE_FALLANDO_Q2', 'sum'),
).reset_index()
ranking_prov['PCT_EMPRESAS_CON_MULTIVIAJE'] = (ranking_prov['EMPRESAS_CON_MULTIVIAJE'] / ranking_prov['EMPRESAS'] * 100).round(1)
ranking_prov['PCT_EMPRESAS_CON_FRAGMENTACION_ALTA'] = (ranking_prov['EMPRESAS_CON_FRAGMENTACION_ALTA'] / ranking_prov['EMPRESAS'] * 100).round(1)
ranking_prov['PCT_EMPRESAS_CON_DIAS_SIN_PROGRAMAR'] = (ranking_prov['EMPRESAS_CON_DIAS_SIN_PROGRAMAR'] / ranking_prov['EMPRESAS'] * 100).round(1)
ranking_prov['KM_PERDIDO_MULTIVIAJE_TOTAL'] = ranking_prov['KM_PERDIDO_MULTIVIAJE_TOTAL'].round(2)
ranking_prov = ranking_prov[ranking_prov['EMPRESAS'] >= 2].sort_values('KM_PERDIDO_MULTIVIAJE_TOTAL', ascending=False)

# ---------- 8. Resumen ejecutivo (KPIs) ----------
KM_PERDIDO_TOTAL = round(mv_emp_ruta['KM_PERDIDO_TOTAL'].sum(), 2)
EMPRESAS_CON_MULTIVIAJE = mv_emp_ruta['RUC_EMPRESA'].nunique()
EMPRESAS_FRAGMENTACION_ALTA = int((frag['PCT_1_TRAMA'] >= 5).sum())
EMPRESAS_SIN_PROGRAMAR_ALGUNA_VEZ = int((reincidencia['DIAS_SIN_PROGRAMAR_TOTAL'] > 0).sum())
EMPRESAS_SIGUEN_FALLANDO_Q2 = int(reincidencia['SIGUE_FALLANDO_Q2'].sum())
PCT_CONTABILIZADO_TRAMAS = tramas_resumen['TRAMAS_EN_RUTA'].iloc[0] / tramas_resumen['TRAMAS_TOTAL'].iloc[0] * 100

resumen_ejecutivo = pd.DataFrame([
    {'INDICADOR': 'Rango analizado (primera armada del subsidio)', 'VALOR': f'{RANGO_INI} a {RANGO_FIN}'},
    {'INDICADOR': 'Dias del rango con carga _recalc en estado OK (bitacora SICM_KM_CARGA)', 'VALOR': f'{DIAS_CON_CARGA_OK} de {DIAS_TOTAL_RANGO}'},
    {'INDICADOR': 'Total de servicios (viajes) calculados en el rango (V_SICM_KM_SERVICIO_RECALC)', 'VALOR': TOTAL_SERVICIOS_PERIODO},
    {'INDICADOR': '% de tramas GPS contabilizadas (dentro de corredor/desvio) sobre el total recibido', 'VALOR': f'{PCT_CONTABILIZADO_TRAMAS:.1f}%'},
    {'INDICADOR': 'Servicios con casuistica "1 despacho = varios viajes" (mal despacho/multiviaje)', 'VALOR': TOTAL_SERVICIOS_MULTIVIAJE},
    {'INDICADOR': 'KM perdido (no aprobado) por la casuistica multiviaje en todo el rango', 'VALOR': KM_PERDIDO_TOTAL},
    {'INDICADOR': 'Empresas de transporte con al menos 1 caso de multiviaje', 'VALOR': EMPRESAS_CON_MULTIVIAJE},
    {'INDICADOR': 'Empresas con fragmentacion GPS alta (>=5% de servicios de 1 sola trama, tipo Consorcio Briza)', 'VALOR': EMPRESAS_FRAGMENTACION_ALTA},
    {'INDICADOR': 'Empresas con al menos 1 dia sin programar su flota autorizada en el rango', 'VALOR': EMPRESAS_SIN_PROGRAMAR_ALGUNA_VEZ},
    {'INDICADOR': 'Empresas que SIGUEN sin programar en la 2da quincena (18jun-02jul) pese a la oportunidad de habilitacion retroactiva', 'VALOR': EMPRESAS_SIGUEN_FALLANDO_Q2},
    {'INDICADOR': 'Proveedores GPS identificados (tokens vigentes) evaluados en el ranking', 'VALOR': len(ranking_prov)},
])

leeme = pd.DataFrame({'HOJA': [
    'RESUMEN_EJECUTIVO', 'BITACORA_SISTEMA_DIARIA', 'MOTIVO_DESCARTE_GLOBAL',
    'CASUISTICA_MULTIVIAJE_EMP_RUTA', 'CASUISTICA_MULTIVIAJE_DETALLE',
    'FRAGMENTACION_GPS_EMPRESA', 'REINCIDENCIA_NO_PROGRAMACION',
    'REINCIDENTES_PERSISTENTES_Q2', 'RANKING_PROVEEDORES_GPS', 'RESUMEN_EMPRESA_SCORECARD',
], 'DESCRIPCION': [
    'Indicadores clave de todo el rango 03jun-02jul 2026 ("primera armada" del subsidio): disponibilidad del sistema, magnitud de cada casuistica y empresas afectadas.',
    'Bitacora diaria de SICM_KM_CARGA para el rango. Evidencia objetiva de que el motor _recalc proceso TODOS los dias sin caidas (ESTADO=OK, CUADRA=S en todos los dias).',
    'Distribucion agregada de MOTIVO_DESCARTE sobre TODAS las tramas GPS recibidas en el rango (tabla SICM_KM_TRAZA_RECALC), mas el resumen de tramas en ruta/fuera de ruta/descartadas a nivel de servicio (SICM_KM_SERVICIO_RECALC). Evidencia de que el sistema aplica reglas objetivas y documentadas para descartar tramas (saltos de distancia, velocidad cero, fuera de buffer, etc.), no arbitrarias.',
    'Casuistica "1 despacho = varios viajes" (mal despacho): resumen por empresa+ruta con KM real, KM aprobado (tope KM_RUTA_SENTIDO+2) y KM perdido, mas la columna PROVEEDOR_GPS (proveedor de tecnologia GPS con token vigente).',
    'Detalle viaje por viaje de la casuistica multiviaje (82,459 filas), con monto en soles perdido segun CARROCERIA_SUBSIDIO, y PROVEEDOR_GPS.',
    'Ranking de TODAS las empresas (>=20 servicios en el rango) por % de servicios de 1 sola trama (fragmentacion GPS, patron tipo Consorcio Briza), con PROVEEDOR_GPS. Un % alto indica que el proveedor GPS esta fragmentando cada posteo en un "viaje" distinto en vez de agrupar por despacho real.',
    'Por empresa: dias sin programar su flota autorizada (0% programado), dias con programacion parcial, dias con programacion completa -- para el rango TOTAL y desglosado en 2 quincenas (Q1: 03-17jun: antes/durante la habilitacion retroactiva; Q2: 18jun-02jul: despues). SIGUE_FALLANDO_Q2=TRUE si en la 2da quincena la empresa sigue sin programar la mitad o mas de los dias evaluados.',
    'Subconjunto de REINCIDENCIA_NO_PROGRAMACION: empresas que fallaban en la 1ra quincena Y siguen fallando en la 2da pese a la oportunidad de habilitarse retroactivamente -- evidencia de reincidencia real, no solo de un problema de arranque.',
    'Por PROVEEDOR_GPS (normalizado, solo tokens vigentes): cuantas de sus empresas clientes presentan cada casuistica (multiviaje, fragmentacion alta, dias sin programar, reincidencia en Q2). Filtrado a proveedores con 2+ empresas para evitar ruido de muestra chica.',
    'Ficha resumen por empresa: proveedor GPS, KM perdido por multiviaje, % fragmentacion, dias sin programar y si sigue fallando en la 2da quincena -- vista unica para evaluar el desempeno de cada empresa de transporte en el rango.',
]})

# ---------- Escribir Excel ----------
dest = 'DOCUMENTOS_GENERADOS_09_07_2026/EVIDENCIA_PROVEEDORES_GPS_03jun_02jul.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen_ejecutivo.to_excel(xw, index=False, sheet_name='RESUMEN_EJECUTIVO')
    bitacora.to_excel(xw, index=False, sheet_name='BITACORA_SISTEMA_DIARIA')
    motivo_global.to_excel(xw, index=False, sheet_name='MOTIVO_DESCARTE_GLOBAL')
    tramas_resumen.to_excel(xw, index=False, sheet_name='MOTIVO_DESCARTE_GLOBAL', startrow=len(motivo_global) + 3)
    mv_emp_ruta.to_excel(xw, index=False, sheet_name='CASUISTICA_MULTIVIAJE_EMP_RUTA')
    mv_detalle.to_excel(xw, index=False, sheet_name='CASUISTICA_MULTIVIAJE_DETALLE')
    frag.to_excel(xw, index=False, sheet_name='FRAGMENTACION_GPS_EMPRESA')
    reincidencia.to_excel(xw, index=False, sheet_name='REINCIDENCIA_NO_PROGRAMACION')
    reincidentes_persistentes.to_excel(xw, index=False, sheet_name='REINCIDENTES_PERSISTENTES_Q2')
    ranking_prov.to_excel(xw, index=False, sheet_name='RANKING_PROVEEDORES_GPS')
    emp_scorecard.to_excel(xw, index=False, sheet_name='RESUMEN_EMPRESA_SCORECARD')

import openpyxl
wb = openpyxl.load_workbook(dest)
print('Hojas creadas:', wb.sheetnames)
assert len(wb.sheetnames) == 11, f'Se esperaban 11 hojas, hay {len(wb.sheetnames)}'

green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
yellow = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['CASUISTICA_MULTIVIAJE_EMP_RUTA'], *mv_emp_ruta.shape, 'TBL_MV_EMP_RUTA')
add_table(wb['CASUISTICA_MULTIVIAJE_DETALLE'], *mv_detalle.shape, 'TBL_MV_DETALLE')
add_table(wb['FRAGMENTACION_GPS_EMPRESA'], *frag.shape, 'TBL_FRAG')
add_table(wb['REINCIDENCIA_NO_PROGRAMACION'], *reincidencia.shape, 'TBL_REINCIDENCIA')
if len(reincidentes_persistentes):
    add_table(wb['REINCIDENTES_PERSISTENTES_Q2'], *reincidentes_persistentes.shape, 'TBL_REINCIDENTES_PERSIST')
add_table(wb['RANKING_PROVEEDORES_GPS'], *ranking_prov.shape, 'TBL_RANKING_PROV')
add_table(wb['RESUMEN_EMPRESA_SCORECARD'], *emp_scorecard.shape, 'TBL_SCORECARD')
add_table(wb['BITACORA_SISTEMA_DIARIA'], *bitacora.shape, 'TBL_BITACORA')
add_table(wb['MOTIVO_DESCARTE_GLOBAL'], *motivo_global.shape, 'TBL_MOTIVO')

# Colorear bitacora ESTADO
ws = wb['BITACORA_SISTEMA_DIARIA']
col_estado = list(bitacora.columns).index('ESTADO') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col_estado).value
    ws.cell(row=row, column=col_estado).fill = green if v == 'OK' else red

# Colorear SIGUE_FALLANDO_Q2 en reincidencia
ws = wb['REINCIDENCIA_NO_PROGRAMACION']
col_sigue = list(reincidencia.columns).index('SIGUE_FALLANDO_Q2') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col_sigue).value
    ws.cell(row=row, column=col_sigue).fill = red if v else green

wb.save(dest)
print('Creado:', dest)
print()
print(resumen_ejecutivo.to_string(index=False))
print()
print('Top 10 proveedores por KM perdido en multiviaje:')
print(ranking_prov.head(10).to_string(index=False))
print()
print('Empresas reincidentes persistentes (fallan Q1 y Q2):', len(reincidentes_persistentes))

# ---------- 9. Export JSON para el dashboard HTML ----------
import json

dashboard_data = {
    'rango': f'{RANGO_INI} al {RANGO_FIN}',
    'kpis': {k: (v if not isinstance(v, (np.integer, np.floating)) else float(v)) for k, v in {
        'dias_ok': DIAS_CON_CARGA_OK, 'dias_total': DIAS_TOTAL_RANGO,
        'total_servicios': TOTAL_SERVICIOS_PERIODO,
        'pct_contabilizado': round(PCT_CONTABILIZADO_TRAMAS, 1),
        'servicios_multiviaje': TOTAL_SERVICIOS_MULTIVIAJE,
        'km_perdido_total': KM_PERDIDO_TOTAL,
        'empresas_multiviaje': int(EMPRESAS_CON_MULTIVIAJE),
        'empresas_fragmentacion_alta': EMPRESAS_FRAGMENTACION_ALTA,
        'empresas_sin_programar_algunavez': EMPRESAS_SIN_PROGRAMAR_ALGUNA_VEZ,
        'empresas_siguen_fallando_q2': EMPRESAS_SIGUEN_FALLANDO_Q2,
        'total_proveedores': len(ranking_prov),
    }.items()},
    'bitacora': bitacora[['DIA', 'ESTADO', 'SERVICIOS', 'KM']].to_dict('records'),
    'motivo_descarte': motivo_global[['MOTIVO', 'PCT_POSTEOS', 'POSTEOS']].to_dict('records'),
    'top_proveedores_km': ranking_prov.head(10)[['PROVEEDOR_GPS', 'KM_PERDIDO_MULTIVIAJE_TOTAL', 'EMPRESAS', 'PCT_EMPRESAS_CON_MULTIVIAJE']].to_dict('records'),
    'fragmentacion_top': frag.head(15)[['OPERADOR', 'PROVEEDOR_GPS', 'PCT_1_TRAMA', 'TOTAL_SERVICIOS']].to_dict('records'),
    'reincidentes_top': reincidentes_persistentes.head(15)[['OPERADOR', 'PROVEEDOR_GPS', 'DIAS_SIN_PROGRAMAR_TOTAL', 'DIAS_SIN_PROGRAMAR_Q1_03al17jun', 'DIAS_SIN_PROGRAMAR_Q2_18jun_al_02jul']].to_dict('records'),
    'ranking_proveedores_full': ranking_prov[['PROVEEDOR_GPS', 'EMPRESAS', 'EMPRESAS_CON_MULTIVIAJE', 'PCT_EMPRESAS_CON_MULTIVIAJE', 'KM_PERDIDO_MULTIVIAJE_TOTAL', 'EMPRESAS_CON_DIAS_SIN_PROGRAMAR', 'PCT_EMPRESAS_CON_DIAS_SIN_PROGRAMAR', 'EMPRESAS_SIGUEN_FALLANDO_Q2']].to_dict('records'),
}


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
    if pd.isna(o) if not isinstance(o, (list, dict)) else False:
        return None
    return o


with open('DOCUMENTOS_GENERADOS_09_07_2026/dashboard_data.json', 'w', encoding='utf-8') as f:
    json.dump(clean(dashboard_data), f, ensure_ascii=False, indent=2)
print('Creado: DOCUMENTOS_GENERADOS_09_07_2026/dashboard_data.json')
