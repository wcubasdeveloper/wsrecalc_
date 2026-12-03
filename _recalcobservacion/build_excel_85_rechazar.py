"""
Excel de detalle de las 85 observaciones candidatas a rechazo (las que quedaron fuera de
la aprobacion de los 502 "limpios"), para revision manual antes de ejecutar el rechazo.

3 subgrupos:
  - AL_TOPE_TRAZA_SUCIA (47): topa en el maximo pero <95% dentro del corredor o con saltos
  - DIVERGENCIA_EXTREMA (7): datos crudos fisicamente imposibles
  - TRAZA_INSUFICIENTE (31): <5 puntos GPS

Fuente: reporte_589.txt. Solo lectura (consulta TM_EMPRESA para nombres), no modifica nada.
"""
import oracledb, os
import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_recalcobservacion/reporte_589.txt'
DEST = '_recalcobservacion/OBSERVACIONES_85_CANDIDATAS_RECHAZO.xlsx'

df = pd.read_csv(SRC, sep='|', encoding='latin-1')
num_cols = ['KM_RUTA_SENTIDO', 'KM_COMERCIALES_ORIGINAL', 'KM_APROBADO_ORIGINAL', 'CANT_PUNTOS_CSV',
            'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO', 'PCT_PUNTOS_DENTRO_BUFFER',
            'CANT_SALTOS_DISTANCIA', 'KM_AJUSTADO_SUGERIDO', 'MONTO_SUGERIDO_SOLES', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL']
for c in num_cols:
    df[c] = pd.to_numeric(df[c], errors='coerce')

def categoriza(r):
    if r['VEREDICTO_SUGERIDO'] == 'REVISAR_TRAZA_INSUFICIENTE':
        return 'TRAZA_INSUFICIENTE'
    if r['VEREDICTO_SUGERIDO'] != 'SUGIERE_APROBAR_AUMENTO':
        return None
    km_ruta = r['KM_RUTA_SENTIDO']
    km_validado = r['KM_COMERCIALES_CSV_VALIDADO']
    km_ingenuo = r['KM_CARGADO_CSV_ACTUAL_INGENUO']
    pct_dentro = r['PCT_PUNTOS_DENTRO_BUFFER']
    saltos = r['CANT_SALTOS_DISTANCIA']
    al_tope = km_validado >= (km_ruta + 2 - 0.05)
    divergencia = km_ruta > 0 and (km_ingenuo / km_ruta) > 3.0
    if divergencia:
        return 'DIVERGENCIA_EXTREMA'
    if al_tope and not (pct_dentro >= 95 and saltos == 0):
        return 'AL_TOPE_TRAZA_SUCIA'
    return None  # ya aprobado en el lote anterior (limpio) o no aplica

df['CATEGORIA'] = df.apply(categoriza, axis=1)
df = df[df['CATEGORIA'].notna()].copy()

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

# Motivo/comentario propuesto por categoria (para referencia -- no se aplica aun)
def motivo_sugerido(cat):
    return {
        'AL_TOPE_TRAZA_SUCIA': 'Motivo 3 (Otros) -- traza con puntos fuera de ruta o saltos de distancia',
        'DIVERGENCIA_EXTREMA': 'Motivo 3 (Otros) -- datos crudos con magnitud fisicamente imposible',
        'TRAZA_INSUFICIENTE': 'Motivo 3 (Otros) -- menos de 5 puntos GPS, sin evidencia suficiente',
    }.get(cat, '')
df['MOTIVO_PROPUESTO'] = df['CATEGORIA'].apply(motivo_sugerido)

cols_orden = ['ID_OBSERVACION', 'ID_SERVICIO', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'SENTIDO', 'PLACA',
              'FECHA_SERVICIO', 'CARROCERIA_SUBSIDIO', 'KM_RUTA_SENTIDO', 'KM_APROBADO_ORIGINAL',
              'KM_AJUSTADO_SUGERIDO', 'CANT_PUNTOS_CSV', 'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO',
              'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL', 'METODO_CALCULO',
              'CATEGORIA', 'MOTIVO_PROPUESTO', 'MOTIVO_OBSERVACION_EMPRESA']
df = df[cols_orden].sort_values(['CATEGORIA', 'KM_AJUSTADO_SUGERIDO'], ascending=[True, False])

# ---------- Resumen ----------
resumen = pd.DataFrame([
    {'INDICADOR': 'Total candidatas a rechazo (revision manual antes de ejecutar)', 'VALOR': len(df)},
])
por_cat = df.groupby('CATEGORIA').agg(
    CANTIDAD=('ID_OBSERVACION', 'count'),
    KM_QUE_NO_SE_RECONOCERIA=('KM_AJUSTADO_SUGERIDO', 'sum'),
    PLACAS_UNICAS=('PLACA', 'nunique'),
    EMPRESAS_UNICAS=('RUC_EMPRESA', 'nunique'),
).reset_index().sort_values('CANTIDAD', ascending=False)
por_cat['KM_QUE_NO_SE_RECONOCERIA'] = por_cat['KM_QUE_NO_SE_RECONOCERIA'].round(2)

por_empresa = df.groupby(['RUC_EMPRESA', 'EMPRESA']).agg(
    CASOS=('ID_OBSERVACION', 'count'),
    KM_INVOLUCRADO=('KM_AJUSTADO_SUGERIDO', 'sum'),
).reset_index().sort_values('CASOS', ascending=False)
por_empresa['KM_INVOLUCRADO'] = por_empresa['KM_INVOLUCRADO'].round(2)

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'POR_CATEGORIA', 'POR_EMPRESA', 'DETALLE'],
    'DESCRIPCION': [
    'Las 85 observaciones que quedaron FUERA de la aprobacion automatica de los 502 "limpios" -- candidatas a rechazo, pendientes de revision manual. SOLO LECTURA, nada se ejecuto todavia.',
    'Cantidad, KM involucrado, placas y empresas unicas por categoria de riesgo.',
    'Mismo agregado por empresa (RUC) -- para priorizar revision por operador.',
    'Detalle fila por fila con el motivo propuesto de rechazo y todas las senales usadas (% dentro del corredor, saltos, solapamiento, metodo de calculo) para que se pueda decidir caso por caso.',
    ]})

with pd.ExcelWriter(DEST, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN')
    por_cat.to_excel(xw, index=False, sheet_name='POR_CATEGORIA')
    por_empresa.to_excel(xw, index=False, sheet_name='POR_EMPRESA')
    df.to_excel(xw, index=False, sheet_name='DETALLE')

import openpyxl
wb = openpyxl.load_workbook(DEST)
assert len(wb.sheetnames) == 5

def add_table(ws, nrows, ncols, name):
    last_col = get_column_letter(ncols)
    tbl = Table(displayName=name, ref=f'A1:{last_col}{nrows + 1}')
    tbl.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
    ws.add_table(tbl)

add_table(wb['POR_CATEGORIA'], *por_cat.shape, 'TBL_CAT')
add_table(wb['POR_EMPRESA'], *por_empresa.shape, 'TBL_EMPRESA')
add_table(wb['DETALLE'], *df.shape, 'TBL_DETALLE')

naranja = PatternFill(start_color='FFCC99', end_color='FFCC99', fill_type='solid')  # al tope traza sucia
rojo = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')     # divergencia extrema
amarillo = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid') # traza insuficiente
fills = {'AL_TOPE_TRAZA_SUCIA': naranja, 'DIVERGENCIA_EXTREMA': rojo, 'TRAZA_INSUFICIENTE': amarillo}

ws = wb['DETALLE']
col = list(df.columns).index('CATEGORIA') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    ws.cell(row=row, column=col).fill = fills.get(v, rojo)

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print(por_cat.to_string(index=False))
print()
print('Top empresas involucradas:')
print(por_empresa.head(10).to_string(index=False))
