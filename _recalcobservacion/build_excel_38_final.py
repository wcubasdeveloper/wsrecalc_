"""
Excel de detalle de las 38 observaciones finales pendientes bajo DO (7 DIVERGENCIA_EXTREMA
+ 31 TRAZA_INSUFICIENTE), con la decision propuesta (APROBAR/RECHAZAR) segun la regla
confirmada: pasan el motor de validacion punto por punto y si diff = validado - aprobado > 0
se aprueba sumando ese diff; si diff <= 0 se rechaza. Fuente: reporte_38.txt. Solo lectura
(consulta TM_EMPRESA para nombres), no modifica nada -- para revision manual antes de ejecutar.
"""
import oracledb, os
import pandas as pd
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC = '_recalcobservacion/reporte_38.txt'
DEST = '_recalcobservacion/OBSERVACIONES_38_FINAL_DECISION.xlsx'

df = pd.read_csv(SRC, sep='|', encoding='latin-1')
num_cols = ['KM_RUTA_SENTIDO', 'KM_COMERCIALES_ORIGINAL', 'KM_APROBADO_ORIGINAL', 'CANT_PUNTOS_CSV',
            'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO', 'PCT_PUNTOS_DENTRO_BUFFER',
            'CANT_SALTOS_DISTANCIA', 'KM_AJUSTADO_SUGERIDO', 'MONTO_SUGERIDO_SOLES', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL']
for c in num_cols:
    df[c] = pd.to_numeric(df[c], errors='coerce')

def categoriza(r):
    if r['VEREDICTO_SUGERIDO'] == 'REVISAR_TRAZA_INSUFICIENTE':
        return 'TRAZA_INSUFICIENTE'
    km_ruta = r['KM_RUTA_SENTIDO']
    km_ingenuo = r['KM_CARGADO_CSV_ACTUAL_INGENUO']
    divergencia = km_ruta > 0 and (km_ingenuo / km_ruta) > 3.0
    if divergencia:
        return 'DIVERGENCIA_EXTREMA'
    return 'OTRO'  # no deberia ocurrir en este universo de 38

df['CATEGORIA'] = df.apply(categoriza, axis=1)

df['DIFF_KM'] = (df['KM_COMERCIALES_CSV_VALIDADO'] - df['KM_APROBADO_ORIGINAL']).round(2)
df['DECISION'] = df['DIFF_KM'].apply(lambda d: 'APROBAR' if d > 0 else 'RECHAZAR')
df['KM_A_SUMAR'] = df.apply(lambda r: r['DIFF_KM'] if r['DECISION'] == 'APROBAR' else 0.0, axis=1)

def motivo_sugerido(r):
    if r['DECISION'] == 'APROBAR':
        return f"Se aprueba el aumento solicitado: kilometraje adicional de {r['DIFF_KM']:.2f} km sobre lo ya aprobado."
    if r['DIFF_KM'] == 0:
        return (f"Se rechaza: al validar la informacion GPS enviada, se confirma que el kilometraje recorrido "
                 f"corresponde al mismo monto ya aprobado ({r['KM_APROBADO_ORIGINAL']:.2f} km). "
                 f"No se evidencia kilometraje adicional que sustente el aumento solicitado.")
    return (f"Se rechaza: al validar la informacion GPS enviada, se determina un kilometraje "
             f"({r['KM_COMERCIALES_CSV_VALIDADO']:.2f} km) menor al ya aprobado ({r['KM_APROBADO_ORIGINAL']:.2f} km), "
             f"es decir {abs(r['DIFF_KM']):.2f} km menos. La informacion presentada no sustenta el aumento solicitado.")
df['COMENTARIO_PROPUESTO'] = df.apply(motivo_sugerido, axis=1)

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

cols_orden = ['ID_OBSERVACION', 'ID_SERVICIO', 'RUC_EMPRESA', 'EMPRESA', 'CODIGO_RUTA', 'SENTIDO', 'PLACA',
              'FECHA_SERVICIO', 'CARROCERIA_SUBSIDIO', 'KM_RUTA_SENTIDO', 'KM_APROBADO_ORIGINAL',
              'CANT_PUNTOS_CSV', 'KM_CARGADO_CSV_ACTUAL_INGENUO', 'KM_COMERCIALES_CSV_VALIDADO',
              'PCT_PUNTOS_DENTRO_BUFFER', 'CANT_SALTOS_DISTANCIA', 'PCT_SOLAPAMIENTO_CSV_VS_OFICIAL',
              'METODO_CALCULO', 'CATEGORIA', 'DIFF_KM', 'DECISION', 'KM_A_SUMAR', 'COMENTARIO_PROPUESTO',
              'MOTIVO_OBSERVACION_EMPRESA']
df = df[cols_orden].sort_values(['CATEGORIA', 'DECISION', 'DIFF_KM'], ascending=[True, True, False])

# ---------- Resumen ----------
resumen = pd.DataFrame([
    {'INDICADOR': 'Total observaciones finales pendientes (universo)', 'VALOR': len(df)},
    {'INDICADOR': 'A APROBAR', 'VALOR': (df['DECISION'] == 'APROBAR').sum()},
    {'INDICADOR': 'KM total a sumar (aprobados)', 'VALOR': round(df['KM_A_SUMAR'].sum(), 2)},
    {'INDICADOR': 'A RECHAZAR', 'VALOR': (df['DECISION'] == 'RECHAZAR').sum()},
])

por_cat = df.groupby(['CATEGORIA', 'DECISION']).agg(
    CANTIDAD=('ID_OBSERVACION', 'count'),
    KM_A_SUMAR=('KM_A_SUMAR', 'sum'),
    PLACAS_UNICAS=('PLACA', 'nunique'),
    EMPRESAS_UNICAS=('RUC_EMPRESA', 'nunique'),
).reset_index().sort_values(['CATEGORIA', 'DECISION'])
por_cat['KM_A_SUMAR'] = por_cat['KM_A_SUMAR'].round(2)

por_empresa = df.groupby(['RUC_EMPRESA', 'EMPRESA', 'DECISION']).agg(
    CASOS=('ID_OBSERVACION', 'count'),
    KM_A_SUMAR=('KM_A_SUMAR', 'sum'),
).reset_index().sort_values('CASOS', ascending=False)
por_empresa['KM_A_SUMAR'] = por_empresa['KM_A_SUMAR'].round(2)

leeme = pd.DataFrame({'HOJA': ['RESUMEN', 'POR_CATEGORIA', 'POR_EMPRESA', 'DETALLE'],
    'DESCRIPCION': [
    'Las 38 observaciones finales pendientes bajo DO -- decision propuesta segun regla confirmada '
    '(pasan reglas de verificacion + si diff=validado-aprobado>0 se aprueba sumando ese diff; si <=0 se rechaza). '
    'SOLO LECTURA, nada se ejecuto todavia.',
    'Cantidad, KM a sumar, placas y empresas unicas por categoria (DIVERGENCIA_EXTREMA / TRAZA_INSUFICIENTE) y decision.',
    'Mismo agregado por empresa (RUC) y decision -- para priorizar revision por operador.',
    'Detalle fila por fila con la categoria, el diff calculado, la decision propuesta y el comentario que se '
    'usaria en la aprobacion/rechazo, para revisar caso por caso antes de ejecutar.',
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

verde = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')   # aprobar
rojo = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')    # rechazar

ws = wb['DETALLE']
col = list(df.columns).index('DECISION') + 1
for row in range(2, ws.max_row + 1):
    v = ws.cell(row=row, column=col).value
    ws.cell(row=row, column=col).fill = verde if v == 'APROBAR' else rojo

wb.save(DEST)
print('Creado:', DEST)
print()
print(resumen.to_string(index=False))
print()
print(por_cat.to_string(index=False))
print()
print('Top empresas involucradas:')
print(por_empresa.head(15).to_string(index=False))
