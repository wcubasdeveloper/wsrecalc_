import re
import pandas as pd

lines = open('_dbtool/rechazos_cod19.out', encoding='utf-8', errors='replace').read().splitlines()
start = None
for i, ln in enumerate(lines):
    if ln.startswith('PLACA | RUTA_DECLARADA'):
        start = i + 2
        break
rows = []
for ln in lines[start:]:
    if re.match(r'^\(\d+ filas\)', ln.strip()):
        break
    if ' | ' not in ln:
        continue
    p = [x.strip() for x in ln.split(' | ')]
    if len(p) < 6:
        continue
    placa, rdecl, raut, razon, op, tramas = p[0], p[1], p[2], p[3], p[4], p[5]
    raut = None if raut in ('<null>', '') else raut
    razon = None if razon in ('<null>', '') else razon
    try:
        tramas = int(tramas)
    except ValueError:
        continue
    rows.append([placa, rdecl, raut, razon, op, tramas])

df = pd.DataFrame(rows, columns=['PLACA', 'RUTA_DECLARADA', 'RUTA_AUTORIDAD', 'RAZON_AUTORIDAD', 'OPERADOR', 'TRAMAS_RECHAZADAS'])

def clasifica(r):
    if not r['RUTA_AUTORIDAD']:
        return 'SIN_PADRON'                      # placa no registrada/activa en autoridad
    rutas = [x.strip() for x in str(r['RUTA_AUTORIDAD']).split(',')]
    if str(r['RUTA_DECLARADA']).strip() in rutas:
        return 'RUTA_OK_REVISAR_IMEI'            # ruta correcta -> rechazo por IMEI/placa ajeno
    return 'RUTA_DISTINTA'                        # ruta declarada != autoridad -> contaminacion de ruta
df['CASO'] = df.apply(clasifica, axis=1)
df['OPERADOR_NOMBRE'] = df['OPERADOR'].str.split('|').str[0]

dest = 'recursos/RECHAZOS_COD19_25al27jun.xlsx'
resumen = (df.groupby('CASO').agg(PLACAS=('PLACA', 'nunique'),
                                  TRAMAS=('TRAMAS_RECHAZADAS', 'sum')).reset_index()
           .sort_values('TRAMAS', ascending=False))
ruta_distinta = df[df['CASO'] == 'RUTA_DISTINTA'].sort_values('TRAMAS_RECHAZADAS', ascending=False)
por_operador = (df.groupby('OPERADOR_NOMBRE').agg(PLACAS=('PLACA', 'nunique'),
                                                  TRAMAS=('TRAMAS_RECHAZADAS', 'sum')).reset_index()
                .sort_values('TRAMAS', ascending=False))
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    resumen.to_excel(xw, index=False, sheet_name='RESUMEN_CASO')
    por_operador.to_excel(xw, index=False, sheet_name='RESUMEN_PROVEEDOR')
    ruta_distinta.to_excel(xw, index=False, sheet_name='RUTA_DISTINTA')
    df.sort_values('TRAMAS_RECHAZADAS', ascending=False).to_excel(xw, index=False, sheet_name='DETALLE_TODOS')
print('guardado', dest, '| placas:', df['PLACA'].nunique(), '| total tramas:', df['TRAMAS_RECHAZADAS'].sum())
print('\n--- RESUMEN POR CASO ---')
print(resumen.to_string(index=False))
print('\n--- RUTA_DISTINTA (contaminacion de ruta real) ---')
print(ruta_distinta[['PLACA','RUTA_DECLARADA','RUTA_AUTORIDAD','RAZON_AUTORIDAD','TRAMAS_RECHAZADAS']].head(30).to_string(index=False))
