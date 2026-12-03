import re
import pandas as pd

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip() and ' | ' in lines[j]:
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if ' | ' in lines[k]:
                    rows.append([c.strip() for c in lines[k].split(' | ')])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().sum() >= max(1, int(len(df) * 0.8)):
                    df[c] = conv
            blocks.append(df)
            i = k
        i += 1
    return blocks

vb = parse_blocks('_dbtool/bi_gps_vehdia.out')
fact_veh, dim_mon = vb[0], vb[1]
mu = parse_blocks('_dbtool/bi_muestra.out')
muestra = mu[0]
print('FACT_VEHICULO_DIA', fact_veh.shape, '| DIM_MONITOREO', dim_mon.shape, '| MUESTRA', muestra.shape)

for c in ['POSTEOS', 'VIAJES', 'VEL_PROM', 'VEL_MAX', 'DELAY_PROM_MIN']:
    fact_veh[c] = pd.to_numeric(fact_veh[c], errors='coerce')

# Derivar FACT por dia x ruta (vel ponderada por posteos)
fact_veh['_VELxP'] = fact_veh['VEL_PROM'] * fact_veh['POSTEOS']
g = fact_veh.groupby(['DIA', 'RUTA'])
fact_ruta = g.agg(POSTEOS=('POSTEOS', 'sum'), PLACAS=('PLACA', 'nunique'),
                  VIAJES=('VIAJES', 'sum'), _VELxP=('_VELxP', 'sum')).reset_index()
fact_ruta['VEL_PROM'] = (fact_ruta['_VELxP'] / fact_ruta['POSTEOS']).round(1)
fact_ruta = fact_ruta.drop(columns='_VELxP').sort_values(['DIA', 'POSTEOS'], ascending=[True, False])

# Derivar total por dia
gd = fact_veh.groupby('DIA')
fact_dia = gd.agg(POSTEOS=('POSTEOS', 'sum'), PLACAS=('PLACA', 'nunique'),
                  RUTAS=('RUTA', 'nunique'), VIAJES=('VIAJES', 'sum'),
                  _VELxP=('_VELxP', 'sum'),
                  DELAY_PROM_MIN=('DELAY_PROM_MIN', 'mean')).reset_index()
fact_dia['VEL_PROM'] = (fact_dia['_VELxP'] / fact_dia['POSTEOS']).round(1)
fact_dia['DELAY_PROM_MIN'] = fact_dia['DELAY_PROM_MIN'].round(2)
fact_dia = fact_dia.drop(columns='_VELxP')
fact_veh = fact_veh.drop(columns='_VELxP')

# Cobertura: monitoreados activos vs transmitiendo en la semana
activos = int((pd.to_numeric(dim_mon['ID_ESTADO'], errors='coerce') == 1).sum())
transmitieron = fact_veh['PLACA'].nunique()
cobertura = pd.DataFrame({
    'METRICA': ['Vehiculos en catalogo (SICM_VEHICULO_MONITOREO)',
                'Vehiculos activos (ID_ESTADO=1)',
                'Vehiculos que transmitieron 18-24',
                '% cobertura (transmitieron / activos)',
                'Posteos totales 18-24',
                'Rutas con transmision'],
    'VALOR': [dim_mon.shape[0], activos, transmitieron,
              round(transmitieron / activos * 100, 1) if activos else None,
              int(fact_veh['POSTEOS'].sum()), int(fact_veh['RUTA'].nunique())]
})

leeme = pd.DataFrame({
    'HOJA': ['(periodo)', '(fuente)', 'COBERTURA', 'DIM_MONITOREO', 'FACT_TRANSMISION_DIA',
             'FACT_POSTEOS_DIA_RUTA', 'FACT_POSTEOS_DIA_VEHICULO', 'MUESTRA_POSTEOS', '(nota cruda)'],
    'DESCRIPCION': [
        'Data GPS del 2026-06-18 al 2026-06-24 (7 dias).',
        'Tablas SICM_VEHICULO_MONITOREO (catalogo+ultima posicion) y SICM_VEHICULO_TRANSMISIONES (posteos crudos).',
        'KPIs de cobertura: catalogo vs activos vs los que realmente transmitieron.',
        'Catalogo de unidades GPS: PLACA, IMEI, RUC, RUTA, estado, ultimo track, origen. Dimension.',
        'HECHO por DIA: posteos, placas activas, rutas, viajes, velocidad prom, delay prom de registro.',
        'HECHO por DIA x RUTA: posteos, placas, viajes, velocidad prom. (derivado)',
        'HECHO por DIA x PLACA: posteos, viajes, vel prom/max, delay prom. Grano fino por unidad.',
        'Muestra de posteos CRUDOS (lat/lon, velocidad) de un dia y varias rutas, para mapas.',
        'La data cruda completa de la semana son ~180M filas: no entra en Excel. Para mapas a gran escala, conectar Power BI directo a Oracle o exportar CSV por dia/ruta.',
    ]
})
dashboards = pd.DataFrame({
    'DASHBOARD_SUGERIDO': [
        'Volumen de posteos GPS por dia (tendencia de transmision)',
        'Cobertura: vehiculos transmitiendo vs catalogo activo (gauge / %)',
        'Posteos y placas por ruta (que rutas transmiten mas/menos)',
        'Delay de registro por dia/ruta (calidad de transmision; alertar >20 min)',
        'Velocidad promedio/maxima por ruta y vehiculo (deteccion de anomalias)',
        'Mapa de calor de posteos (lat/lon) con la hoja MUESTRA_POSTEOS',
        'Ranking de vehiculos por nro de posteos / viajes',
    ],
    'CAMPOS_CLAVE': [
        'FACT_TRANSMISION_DIA[DIA, POSTEOS]',
        'COBERTURA + FACT_POSTEOS_DIA_VEHICULO[PLACA] vs DIM_MONITOREO',
        'FACT_POSTEOS_DIA_RUTA[RUTA, POSTEOS, PLACAS]',
        'FACT_*_DIA*[DELAY_PROM_MIN]',
        'FACT_POSTEOS_DIA_VEHICULO[VEL_PROM, VEL_MAX] / FACT_POSTEOS_DIA_RUTA[VEL_PROM]',
        'MUESTRA_POSTEOS[LATITUD, LONGITUD, VELOCIDAD]',
        'FACT_POSTEOS_DIA_VEHICULO[PLACA, POSTEOS, VIAJES]',
    ]
})

dest = 'recursos/INSUMO_DASHBOARD_GPS_18al24jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    dashboards.to_excel(xw, index=False, sheet_name='DASHBOARDS_SUGERIDOS')
    cobertura.to_excel(xw, index=False, sheet_name='COBERTURA')
    dim_mon.to_excel(xw, index=False, sheet_name='DIM_MONITOREO')
    fact_dia.to_excel(xw, index=False, sheet_name='FACT_TRANSMISION_DIA')
    fact_ruta.to_excel(xw, index=False, sheet_name='FACT_POSTEOS_DIA_RUTA')
    fact_veh.to_excel(xw, index=False, sheet_name='FACT_POSTEOS_DIA_VEHICULO')
    muestra.to_excel(xw, index=False, sheet_name='MUESTRA_POSTEOS')
print('guardado', dest)
print(cobertura.to_string(index=False))
print('\nfact_dia:\n', fact_dia.to_string(index=False))
