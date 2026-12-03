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
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/cuadre_programacion.out')
a1, a2, a3, b1, b2, c1 = b[0], b[1], b[2], b[3], b[4], b[5]

leeme = pd.DataFrame({'HOJA': [
    '(periodo KM)', '(periodo prog)',
    'A_KM_NO_PROGRAMADO_EMPRESA', 'A_DETALLE_PLACA',
    'B_PROGRAMACION_EMPRESA', 'B_PROGRAMACION_PLACA', 'C_DESPACHO_UNICO_EMPRESA'],
    'DESCRIPCION': [
    'KM y despacho: 03->30 jun (dias cargados en _recalc).',
    'Programacion: 03/06 -> 01/07 (29 dias), fuente VEHICULOS.PLACAS_OPERATIVAS.',
    'Empresas con vehiculos que TIENEN KM pero NO estaban programados ese dia -> la vista los filtro (KM no subsidiado).',
    'Detalle por placa del KM no subsidiado por falta de programacion.',
    'Por empresa: placas con programacion COMPLETA (29 dias) vs INCOMPLETA, independiente de si transmitieron.',
    'Por placa: dias programados y si completo o no la programacion.',
    'Mal despacho: veces (placa-dia) con UN solo despacho que cubrio >=12h del dia (no re-despacho).'
    ]})

dest = 'recursos/CUADRE_PROGRAMACION_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl') as xw:
    leeme.to_excel(xw, index=False, sheet_name='LEEME')
    a1.to_excel(xw, index=False, sheet_name='A_KM_NO_PROG_EMPRESA')
    a3.to_excel(xw, index=False, sheet_name='A_DETALLE_PLACA')
    b1.to_excel(xw, index=False, sheet_name='B_PROG_EMPRESA')
    b2.to_excel(xw, index=False, sheet_name='B_PROG_PLACA')
    c1.to_excel(xw, index=False, sheet_name='C_DESPACHO_UNICO')
print('guardado', dest)

print('\n=== A) KM CON VEHICULO NO PROGRAMADO (no subsidiado) ===')
print(a2.to_string(index=False))
print('empresas afectadas:', len(a1))
print('\n=== B) PROGRAMACION (03->01 jul) ===')
comp = pd.to_numeric(b1['PLACAS_COMPLETAS'], errors='coerce').sum()
inc = pd.to_numeric(b1['PLACAS_INCOMPLETAS'], errors='coerce').sum()
print('Placas COMPLETAS (29 dias):', int(comp), '| INCOMPLETAS:', int(inc), '| empresas:', len(b1))
print('\n=== C) DESPACHO UNICO (1 despacho >=12h todo el dia) ===')
print('Total dias-despacho-unico:', int(pd.to_numeric(c1['DIAS_DESPACHO_UNICO'], errors='coerce').sum()),
      '| empresas:', len(c1))
print('\nTop 8 empresas despacho unico:')
print(c1.head(8).to_string(index=False))
