import re
import pandas as pd

lines = open('_dbtool/casuisticas_global.out', encoding='utf-8', errors='replace').read().splitlines()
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
    if len(p) < 9:
        continue
    rows.append(p[:9])
df = pd.DataFrame(rows, columns=['PLACA','RUTA_DECLARADA','RUC_COBRO','EMPRESA_COBRO',
                                 'RUTA_REAL','RUC_REAL','EMPRESA_REAL','SERVICIOS','KM'])
df['SERVICIOS'] = pd.to_numeric(df['SERVICIOS'], errors='coerce').fillna(0).astype(int)
df['KM'] = pd.to_numeric(df['KM'], errors='coerce').fillna(0)
print('casos (placa x ruta):', len(df), '| KM total mal acreditado:', round(df['KM'].sum(),2))

# 1) Empresa que debe RECUPERAR (real) -> resumen
recup = (df.groupby(['RUC_REAL','EMPRESA_REAL'])
         .agg(PLACAS=('PLACA','nunique'), KM_A_RECUPERAR=('KM','sum'))
         .reset_index().sort_values('KM_A_RECUPERAR', ascending=False))
recup['KM_A_RECUPERAR'] = recup['KM_A_RECUPERAR'].round(2)

# 2) Empresa que cobró DE MÁS -> resumen
cobro = (df.groupby(['RUC_COBRO','EMPRESA_COBRO'])
         .agg(PLACAS_AJENAS=('PLACA','nunique'), KM_DE_MAS=('KM','sum'))
         .reset_index().sort_values('KM_DE_MAS', ascending=False))
cobro['KM_DE_MAS'] = cobro['KM_DE_MAS'].round(2)

# 3) Par de empresas: real <- cobro (flujo entre RUCs)
par = (df.groupby(['EMPRESA_REAL','RUC_REAL','EMPRESA_COBRO','RUC_COBRO'])
       .agg(PLACAS=('PLACA','nunique'), SERVICIOS=('SERVICIOS','sum'), KM=('KM','sum'))
       .reset_index().sort_values('KM', ascending=False))
par['KM'] = par['KM'].round(2)

# 4) Mismo RUC real == cobro? (casos donde la empresa es la misma -> no afecta pago)
df['MISMO_RUC'] = (df['RUC_REAL'] == df['RUC_COBRO'])
resumen_global = pd.DataFrame({
    'METRICA': ['Casos (placa x ruta ajena)','Placas involucradas','KM total mal acreditado',
                'Empresas que deben recuperar','Empresas que cobraron de mas',
                'KM entre RUCs DISTINTOS (afecta pago)','KM mismo RUC (no afecta pago)'],
    'VALOR': [len(df), df['PLACA'].nunique(), round(df['KM'].sum(),2),
              recup.shape[0], cobro.shape[0],
              round(df[~df['MISMO_RUC']]['KM'].sum(),2), round(df[df['MISMO_RUC']]['KM'].sum(),2)]
})

dest = 'recursos/CASUISTICAS_RUTA_AJENA_03al26jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    resumen_global.to_excel(xw, index=False, sheet_name='RESUMEN_GLOBAL')
    par.to_excel(xw, index=False, sheet_name='PAR_EMPRESAS')
    recup.to_excel(xw, index=False, sheet_name='EMPRESA_A_RECUPERAR')
    cobro.to_excel(xw, index=False, sheet_name='EMPRESA_COBRO_DEMAS')
    df.drop(columns='MISMO_RUC').sort_values('KM', ascending=False).to_excel(xw, index=False, sheet_name='DETALLE_PLACAS')
print('guardado', dest)
print('\n--- RESUMEN GLOBAL ---'); print(resumen_global.to_string(index=False))
print('\n--- TOP empresas a RECUPERAR ---'); print(recup.head(12).to_string(index=False))
print('\n--- TOP empresas que COBRARON de mas ---'); print(cobro.head(12).to_string(index=False))
