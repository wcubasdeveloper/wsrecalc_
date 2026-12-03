import pandas as pd, re

def norm(p):
    return re.sub(r'[^A-Za-z0-9]', '', str(p)).upper()

# 1) Excel original (encabezado en fila 4 -> header=3)
df = pd.read_excel('recursos/ABEXA_INFO.xlsx', sheet_name='Hoja2', header=3)
df = df[df['PLACA'].notna()].copy()
df['_PLACA_N'] = df['PLACA'].map(norm)

# 2) Parsear salida del dbtool
lines = open('_dbtool/abexa_autoridad.out', encoding='utf-8', errors='replace').read().splitlines()
start = None
for i, ln in enumerate(lines):
    if ln.startswith('PLACA | RUTA_AUT'):
        start = i + 2  # saltar header + linea de guiones
        break
rows = []
for ln in lines[start:]:
    if ln.strip().startswith('(') and 'filas' in ln:
        break
    if ' | ' not in ln:
        continue
    parts = [x.strip() for x in ln.split(' | ')]
    parts = [None if x == '<null>' else x for x in parts]
    while len(parts) < 5:
        parts.append(None)
    rows.append(parts[:5])
aut = pd.DataFrame(rows, columns=['_PLACA_N', 'RUTA_AUTORIDAD', 'RUC_AUTORIDAD', 'RAZON_SOCIAL_AUTORIDAD', 'IMEI_MONITOREO'])
print('placas autoridad parseadas:', len(aut))

# 3) Merge
out = df.merge(aut, on='_PLACA_N', how='left')

# 4) Bandera de coincidencia de ruta (ABEXA declara 'RUTA')
def coincide(r):
    av = r.get('RUTA_AUTORIDAD')
    dv = r.get('RUTA')
    if av is None or (isinstance(av, float)) or str(av).strip() == '':
        return 'SIN PADRON'
    rutas_aut = [x.strip() for x in str(av).split(',')]
    return 'OK' if str(dv).strip() in rutas_aut else 'NO COINCIDE'
out['COINCIDE_RUTA'] = out.apply(coincide, axis=1)

out = out.drop(columns=['_PLACA_N'])

# 5) Guardar nuevo archivo (hoja completa + hoja solo equivocados)
dest = 'recursos/ABEXA_INFO_enriquecido.xlsx'
equiv = out[out['COINCIDE_RUTA'] != 'OK'].copy()
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    out.to_excel(xw, index=False, sheet_name='COMPLETO')
    equiv.to_excel(xw, index=False, sheet_name='EQUIVOCADOS')
print('guardado', dest, 'filas', len(out), '| equivocados', len(equiv))

# 5b) Desglose declarado vs real (los equivocados)
print('\n--- DECLARADO(ABEXA) -> REAL(autoridad) [equivocados] ---')
br = (equiv.assign(n=1)
      .groupby(['RUTA', 'RUTA_AUTORIDAD', 'RAZON_SOCIAL_AUTORIDAD'])['n'].sum()
      .sort_values(ascending=False))
print(br.head(25).to_string())

# 6) Resumen
print('\n--- RESUMEN COINCIDENCIA DE RUTA ---')
print(out['COINCIDE_RUTA'].value_counts().to_string())
print('\n--- TOP rutas autoritativas reales (a donde pertenecen de verdad) ---')
print(out['RUTA_AUTORIDAD'].value_counts().head(15).to_string())
print('\n--- sin IMEI en monitoreo:', out['IMEI_MONITOREO'].isna().sum())
