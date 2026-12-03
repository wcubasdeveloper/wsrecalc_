import re
import pandas as pd

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if set(ln.strip()) == {'-'} and len(ln.strip()) >= 20:
            # header = ultima linea no vacia previa con ' | '
            hdr = None
            j = i - 1
            while j >= 0:
                if lines[j].strip() and ' | ' in lines[j]:
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')]
            rows = []
            k = i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if ' | ' in lines[k]:
                    rows.append([c.strip() for c in lines[k].split(' | ')])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                df[c] = pd.to_numeric(df[c], errors='ignore')
            blocks.append(df)
            i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/bi_dims_facts.out')
dim_emp, dim_ruta, fact_km, fact_veh = b[0], b[1], b[2], b[3]
print('DIM_EMPRESA', dim_emp.shape, '| DIM_RUTA', dim_ruta.shape,
      '| FACT_KM', fact_km.shape, '| FACT_VEHICULO', fact_veh.shape)

leeme = pd.DataFrame({
    'HOJA': ['(periodo)', 'DIM_EMPRESA', 'DIM_RUTA', 'FACT_KM_DIA_EMP_RUTA',
             'FACT_VEHICULO_DIA', '(fuente)', '(nota KM)', '(modelo)'],
    'DESCRIPCION': [
        'Datos de subsidio del 2026-06-18 al 2026-06-24 (7 dias). Granos listos para Power BI.',
        'Catalogo de empresas: RUC + razon social. Relacion 1:N con los hechos por RUC_EMPRESA.',
        'Catalogo de rutas: CODIGO_RUTA, RUC dueño y largo de ruta (km). Relacion por CODIGO_RUTA.',
        'HECHO principal: KM de subsidio por DIA x EMPRESA x RUTA. Servicios, KM, tramas, % en ruta.',
        'HECHO por vehiculo: por DIA x PLACA. Viajes, posteos, KM, % en ruta. Para detalle por unidad.',
        'Tabla SICM_KM_SERVICIO_RECALC (motor _recalc de KM Comercial). Cuadre cabecera=detalle validado.',
        'KM_COMERCIAL = KM calculado por el motor. El KM "pagable" oficial (con tope por largo de ruta y solo vehiculos programados) sale de la vista V_SICM_KM_SERVICIO_RECALC; se puede agregar si se requiere.',
        'Modelo estrella sugerido: DIM_EMPRESA[RUC]->FACT[RUC_EMPRESA]; DIM_RUTA[CODIGO_RUTA]->FACT[CODIGO_RUTA]. Crear tabla calendario por DIA.',
    ]
})

dashboards = pd.DataFrame({
    'DASHBOARD_SUGERIDO': [
        'KM de subsidio por dia (tendencia) y por empresa (ranking / Top N)',
        'KM por ruta y por empresa-ruta (treemap / barras)',
        '% en ruta (calidad de adherencia) por empresa y por dia (semaforo)',
        'Tramas descartadas vs contabilizadas (eficiencia de la transmision)',
        'Detalle por vehiculo: KM y viajes por placa (tabla drill-down)',
        'Participacion % de cada empresa en el KM total del periodo',
    ],
    'CAMPOS_CLAVE': [
        'FACT_KM_DIA_EMP_RUTA[DIA, KM_COMERCIAL, RUC_EMPRESA] + DIM_EMPRESA[RAZON_SOCIAL]',
        'FACT_KM_DIA_EMP_RUTA[CODIGO_RUTA, KM_COMERCIAL] + DIM_RUTA',
        'FACT_KM_DIA_EMP_RUTA[PCT_EN_RUTA, DIA, RUC_EMPRESA]',
        'FACT_KM_DIA_EMP_RUTA[EN_RUTA, DESCARTADAS, TRAMAS]',
        'FACT_VEHICULO_DIA[PLACA, KM_COMERCIAL, VIAJES, PCT_EN_RUTA]',
        'FACT_KM_DIA_EMP_RUTA[KM_COMERCIAL] medida % del total',
    ]
})

dest = 'recursos/INSUMO_DASHBOARD_SUBSIDIO_18al24jun.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    dashboards.to_excel(xw, index=False, sheet_name='DASHBOARDS_SUGERIDOS')
    dim_emp.to_excel(xw, index=False, sheet_name='DIM_EMPRESA')
    dim_ruta.to_excel(xw, index=False, sheet_name='DIM_RUTA')
    fact_km.to_excel(xw, index=False, sheet_name='FACT_KM_DIA_EMP_RUTA')
    fact_veh.to_excel(xw, index=False, sheet_name='FACT_VEHICULO_DIA')
print('guardado', dest)
print('KM total periodo:', round(pd.to_numeric(fact_km['KM_COMERCIAL'], errors='coerce').sum(), 2))
print('empresas:', dim_emp.shape[0], '| rutas:', dim_ruta.shape[0],
      '| filas fact_km:', fact_km.shape[0], '| filas fact_veh:', fact_veh.shape[0])
