"""
Excel de detalle para el universo definido por el query del usuario:
  SICM_KM_OBSERVACION JOIN SICM_KM_SERVICIO_RECALC (base, no vista)
  WHERE CARGO_VIAJE_OBSERVADO=1 AND AREA_RESPONSABLE='DO' AND FECHA_SERVICIO >= 03-jul-2026
(verificado: universo identico al que usa por defecto _recalcobservacion -- FLAG_ESTADO='PENDIENTE'
AND ID_MOTIVO_RECHAZO IS NULL ya coincide 1:1 con AREA_RESPONSABLE='DO' en este dataset).

Foco especifico de este pedido: cuales SI se aprobarian automaticamente y cuanto aumentaria el KM
(hoja APROBACION_AUTOMATICA primero), ademas del detalle completo con las 4 categorias y colores.

Solo lectura contra PROD (una consulta a TM_EMPRESA para nombres), no modifica nada.
"""
import oracledb, os
import pandas as pd
from openpyxl.styles import PatternFill, Font
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_recalcobservacion/reporte_periodo2_actualizado.txt'
DEST = '_recalcobservacion/OBSERVACIONES_DO_APROBACION_AUTOMATICA.xlsx'

print("Leyendo reporte...")
df = pd.read_csv(SRC, sep='|', encoding='latin-1')
num_cols = ['KM_RUTA_SENTIDO', 'KM_COMERCIALES_ORIGINAL', 'KM_APROBADO_ORIGINAL', 'CANT_PUNTOS_CSV',
            'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO', 'PCT_PUNTOS_DENTRO_BUFFER',
            'CANT_SALTOS_DISTANCIA', 'KM_AJUSTADO_SUGERIDO', 'MONTO_SUGERIDO_SOLES', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL']
for c in num_cols:
    df[c] = pd.to_numeric(df[c], errors='coerce')

print("Consultando nombres de empresa...")
cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()
rucs = df['RUC_EMPRESA'].astype(str).unique().tolist()
inclause = ",".join(f"'{r}'" for r in rucs)
cur.execute(f"SELECT SRUCEMPRESA, SNOMBREEMPRESA FROM TM_EMPRESA WHERE SRUCEMPRESA IN ({inclause})")
ruc_emp = {r: n for r, n in cur.fetchall()}
cur.close(); con.close()
df['RUC_EMPRESA'] = df['RUC_EMPRESA'].astype(str)
df['EMPRESA'] = df['RUC_EMPRESA'].map(ruc_emp).fillna('(no encontrado en TM_EMPRESA)')

df['DIFERENCIA_INGENUO_VS_VALIDADO'] = (df['KM_CARGADO_CSV_ACTUAL_INGENUO'] - df['KM_COMERCIALES_CSV_VALIDADO']).round(2)
df['KM_FINAL_SI_SE_APRUEBA'] = (df['KM_APROBADO_ORIGINAL'] + df['KM_AJUSTADO_SUGERIDO']).round(2)

def clasifica(r):
    if r['VEREDICTO_SUGERIDO'] != 'SUGIERE_APROBAR_AUMENTO':
        return r['VEREDICTO_SUGERIDO'], ''
    al_tope = r['KM_COMERCIALES_CSV_VALIDADO'] >= (r['KM_RUTA_SENTIDO'] + 2 - 0.05)
    divergencia = r['KM_RUTA_SENTIDO'] > 0 and (r['KM_CARGADO_CSV_ACTUAL_INGENUO'] / r['KM_RUTA_SENTIDO']) > 3.0
    if al_tope and divergencia:
        return 'RIESGOSA_REVISAR_MANUAL', 'AL_TOPE+DIVERGENCIA_EXTREMA'
    if al_tope:
        return 'RIESGOSA_REVISAR_MANUAL', 'AL_TOPE'
    if divergencia:
        return 'RIESGOSA_REVISAR_MANUAL', 'DIVERGENCIA_EXTREMA_METODO_CRUDO'
    return 'ELEGIBLE_AUTOMATICA', ''

cat = df.apply(clasifica, axis=1, result_type='expand')
df['CATEGORIA_APROBACION'] = cat[0]
df['MOTIVO_RIESGO'] = cat[1]

cols_orden = ['ID_OBSERVACION', 'ID_SERVICIO', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'SENTIDO', 'PLACA',
              'FECHA_SERVICIO', 'CARROCERIA_SUBSIDIO', 'KM_RUTA_SENTIDO',
              'KM_APROBADO_ORIGINAL', 'KM_AJUSTADO_SUGERIDO', 'KM_FINAL_SI_SE_APRUEBA', 'MONTO_SUGERIDO_SOLES',
              'KM_COMERCIALES_ORIGINAL', 'CANT_PUNTOS_CSV', 'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO',
              'DIFERENCIA_INGENUO_VS_VALIDADO', 'METODO_CALCULO', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL',
              'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA',
              'VEREDICTO_SUGERIDO', 'CATEGORIA_APROBACION', 'MOTIVO_RIESGO', 'MOTIVO_OBSERVACION_EMPRESA']
df = df[cols_orden].sort_values('KM_AJUSTADO_SUGERIDO', ascending=False)

# ---------- Hoja principal: solo las que SI se aprobarian ----------
aprobadas = df[df['CATEGORIA_APROBACION'] == 'ELEGIBLE_AUTOMATICA'].copy()
aprobadas = aprobadas.drop(columns=['CATEGORIA_APROBACION', 'MOTIVO_RIESGO'])

# ---------- Resumen ----------
n_total = len(df)
n_elegible = len(aprobadas)
n_riesgosa = int((df['CATEGORIA_APROBACION'] == 'RIESGOSA_REVISAR_MANUAL').sum())
n_sin_sustento = int((df['VEREDICTO_SUGERIDO'] == 'SIN_SUSTENTO_SUFICIENTE').sum())
n_insuf = int((df['VEREDICTO_SUGERIDO'] == 'REVISAR_TRAZA_INSUFICIENTE').sum())
km_elegible = round(aprobadas['KM_AJUSTADO_SUGERIDO'].sum(), 2)
monto_elegible = round(aprobadas['MONTO_SUGERIDO_SOLES'].sum(), 2)
monto_riesgosa = round(df.loc[df['CATEGORIA_APROBACION'] == 'RIESGOSA_REVISAR_MANUAL', 'MONTO_SUGERIDO_SOLES'].sum(), 2)

resumen = pd.DataFrame([
    {'INDICADOR': 'Universo evaluado (SICM_KM_OBSERVACION x SICM_KM_SERVICIO_RECALC, CARGO_VIAJE_OBSERVADO=1, AREA_RESPONSABLE=DO, FECHA_SERVICIO >= 03-jul-2026)', 'VALOR': n_total},
    {'INDICADOR': 'SI SE APROBARIAN (ELEGIBLE_AUTOMATICA) -- ver hoja APROBACION_AUTOMATICA', 'VALOR': n_elegible},
    {'INDICADOR': '  KM total que aumentaria', 'VALOR': km_elegible},
    {'INDICADOR': '  Monto total que aumentaria (S/)', 'VALOR': monto_elegible},
    {'INDICADOR': 'RIESGOSAS -- sugieren aumento pero quedan para revision manual (al tope o divergencia extrema)', 'VALOR': n_riesgosa},
    {'INDICADOR': '  Monto que representan si se revisaran y aprobaran (S/)', 'VALOR': monto_riesgosa},
    {'INDICADOR': 'SIN_SUSTENTO_SUFICIENTE (no pasan)', 'VALOR': n_sin_sustento},
    {'INDICADOR': 'REVISAR_TRAZA_INSUFICIENTE (< 5 puntos CSV, no se puede confiar)', 'VALOR': n_insuf},
])

por_empresa = aprobadas.groupby(['RUC_EMPRESA', 'EMPRESA']).agg(
    OBSERVACIONES_APROBADAS=('ID_OBSERVACION', 'count'),
    KM_AUMENTO_TOTAL=('KM_AJUSTADO_SUGERIDO', 'sum'),
    MONTO_AUMENTO_TOTAL=('MONTO_SUGERIDO_SOLES', 'sum'),
).reset_index().sort_values('KM_AUMENTO_TOTAL', ascending=False)
por_empresa['KM_AUMENTO_TOTAL'] = por_empresa['KM_AUMENTO_TOTAL'].round(2)
por_empresa['MONTO_AUMENTO_TOTAL'] = por_empresa['MONTO_AUMENTO_TOTAL'].round(2)

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'APROBACION_AUTOMATICA', 'POR_EMPRESA_APROBADAS', 'DETALLE_COMPLETO_TODAS'],
    'DESCRIPCION': [
    'Indicadores generales sobre el universo del query (observaciones a cargo de Direccion de Operaciones, viajes >= 03-jul-2026). SOLO LECTURA -- no se modifico ninguna tabla ni se llamo a SP_ACTUALIZAR_OBSERVACION.',
    f'Las {n_elegible} observaciones que SI se aprobarian automaticamente (motor _recalc aplicado a la traza CSV, sin riesgo de "al tope" ni "divergencia extrema"). Columnas clave: KM_APROBADO_ORIGINAL (lo que tiene hoy), KM_AJUSTADO_SUGERIDO (cuanto aumentaria), KM_FINAL_SI_SE_APRUEBA (el nuevo total), MONTO_SUGERIDO_SOLES.',
    'Mismo agregado de la hoja anterior, por empresa (RUC) -- para priorizar comunicacion/revision por operador.',
    'Las 10,294 observaciones del universo completo, con las 4 categorias (ELEGIBLE_AUTOMATICA / RIESGOSA_REVISAR_MANUAL / SIN_SUSTENTO_SUFICIENTE / REVISAR_TRAZA_INSUFICIENTE) coloreadas, para contexto.',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    aprobadas.to_excel(xw, index=False, sheet_name='APROBACION_AUTOMATICA')
    por_empresa.to_excel(xw, index=False, sheet_name='POR_EMPRESA_APROBADAS')
    df.to_excel(xw, index=False, sheet_name='DETALLE_COMPLETO_TODAS')

import openpyxl
wb = openpyxl.load_workbook(DEST)
assert len(wb.sheetnames) == 5

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['APROBACION_AUTOMATICA'], *aprobadas.shape, 'TBL_APROBADAS')
add_table(wb['POR_EMPRESA_APROBADAS'], *por_empresa.shape, 'TBL_EMPRESA')
add_table(wb['DETALLE_COMPLETO_TODAS'], *df.shape, 'TBL_DETALLE')

green = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
orange = PatternFill(start_color='FFCC99', end_color='FFCC99', fill_type='solid')
yellow = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
red = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
fills = {'ELEGIBLE_AUTOMATICA': green, 'RIESGOSA_REVISAR_MANUAL': orange,
         'REVISAR_TRAZA_INSUFICIENTE': yellow, 'SIN_SUSTENTO_SUFICIENTE': red}

# Colorea toda la fila de APROBACION_AUTOMATICA en verde (son todas elegibles, hoja dedicada)
ws_a = wb['APROBACION_AUTOMATICA']
for row in range(2, ws_a.max_row + 1):
    for col in range(1, aprobadas.shape[1] + 1):
        ws_a.cell(row=row, column=col).fill = green

# Colorea la columna CATEGORIA_APROBACION en DETALLE_COMPLETO_TODAS (las 4 categorias)
ws_d = wb['DETALLE_COMPLETO_TODAS']
col_cat = list(df.columns).index('CATEGORIA_APROBACION') + 1
for row in range(2, ws_d.max_row + 1):
    v = ws_d.cell(row=row, column=col_cat).value
    ws_d.cell(row=row, column=col_cat).fill = fills.get(v, red)

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print('Top 10 empresas (aprobadas) por KM de aumento:')
print(por_empresa.head(10).to_string(index=False))
