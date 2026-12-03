import re
import pandas as pd

def parse_blocks(path):
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if set(lines[i].strip()) == {'-'} and len(lines[i].strip()) >= 20:
            hdr, j = None, i - 1
            while j >= 0:
                if lines[j].strip():
                    hdr = lines[j]; break
                j -= 1
            cols = [c.strip() for c in hdr.split(' | ')] if ' | ' in hdr else [hdr.strip()]
            rows, k = [], i + 1
            while k < len(lines):
                if re.match(r'^\(\d+ filas\)', lines[k].strip()):
                    break
                if lines[k].strip():
                    rows.append([c.strip() for c in lines[k].split(' | ')] if ' | ' in lines[k] else [lines[k].strip()])
                k += 1
            df = pd.DataFrame(rows, columns=cols)
            for c in df.columns:
                conv = pd.to_numeric(df[c], errors='coerce')
                if conv.notna().mean() > 0.8:
                    df[c] = conv
            blocks.append(df); i = k
        i += 1
    return blocks

b = parse_blocks('_dbtool/casos_1despacho_multiviaje.out')
detalle, x_emp, x_ruta, tot_periodo, tot_tope = b[0], b[1], b[2], b[3], b[4]

total_servicios = int(tot_periodo['TOTAL_SERVICIOS_PERIODO'].iloc[0])
total_con_tope = int(tot_tope['SERVICIOS_CON_TOPE_APLICADO'].iloc[0])

resumen = pd.DataFrame([{
    'INDICADOR': 'Total servicios en el periodo (03-30 jun)', 'VALOR': total_servicios
}, {
    'INDICADOR': 'Servicios con tope aplicado (KM_COMERCIALES > largo ruta por sentido + 2 km)', 'VALOR': total_con_tope
}, {
    'INDICADOR': '% de servicios con tope aplicado', 'VALOR': round(total_con_tope / total_servicios * 100, 2)
}, {
    'INDICADOR': 'Empresas con al menos 1 servicio con tope aplicado', 'VALOR': len(x_emp)
}, {
    'INDICADOR': 'Rutas con al menos 1 servicio con tope aplicado', 'VALOR': len(x_ruta)
}, {
    'INDICADOR': 'KM real acumulado en esos servicios (KM_COMERCIALES, sin tope)', 'VALOR': round(x_emp['KM_REAL_TOTAL'].sum(), 2)
}, {
    'INDICADOR': 'KM efectivamente aprobado/subsidiado en esos servicios (con tope)', 'VALOR': round(x_emp['KM_APROBADO_TOTAL'].sum(), 2)
}, {
    'INDICADOR': 'KM PERDIDO total por el tope (ruta+2km) en el periodo', 'VALOR': round(x_emp['KM_PERDIDO_TOTAL'].sum(), 2)
}])

x_emp = x_emp.sort_values('KM_PERDIDO_TOTAL', ascending=False)
x_ruta = x_ruta.sort_values('KM_PERDIDO_TOTAL', ascending=False)
detalle = detalle.sort_values('KM_PERDIDO', ascending=False)

leeme_extra = pd.DataFrame({'HOJA': [
    'H_RESUMEN_DESPACHO_MULTIVIAJE',
    'H_DESPACHO_MULTIVIAJE_EMPRESA',
    'H_DESPACHO_MULTIVIAJE_RUTA',
    'H_DESPACHO_MULTIVIAJE_DETALLE'],
    'DESCRIPCION': [
    'Casuistica: 1 solo servicio/viaje (sin corte por timeout) que en la practica cubrio mas de 1 despacho/viaje real. Regla aplicada por V_SICM_KM_SERVICIO_RECALC: si KM_COMERCIALES > LARGO_RUTA_SENTIDO (LONGITUD_IDA o LONGITUD_VUELTA segun sentido) + 2 km, solo se aprueba ese tope -> se pierde el resto del KM realmente recorrido. Totales del periodo 03-30 jun.',
    'Por empresa: cuantos servicios/placas/dias fueron afectados por el tope, y cuanto KM real vs aprobado vs perdido.',
    'Por ruta: mismo detalle agrupado por CODIGO_RUTA.',
    'Detalle por servicio (77,889 filas): placa, ruta, sentido, fecha, duracion en horas, KM real vs KM ruta (por sentido) vs KM aprobado vs KM perdido, y VECES_LARGO_RUTA (cuantas veces el largo de la ruta recorrio -> proxy de cuantos viajes reales iban en ese unico servicio).'
    ]})

dest = 'recursos/CUADRE_PROGRAMACION_SUBSIDIO.xlsx'
with pd.ExcelWriter(dest, engine='openpyxl', mode='a', if_sheet_exists='replace') as xw:
    resumen.to_excel(xw, index=False, sheet_name='H_RESUMEN_DESPACHO_MULTIVIAJE')
    x_emp.to_excel(xw, index=False, sheet_name='H_DESPACHO_MULTIVIAJE_EMPRESA')
    x_ruta.to_excel(xw, index=False, sheet_name='H_DESPACHO_MULTIVIAJE_RUTA')
    detalle.to_excel(xw, index=False, sheet_name='H_DESPACHO_MULTIVIAJE_DETALLE')

leeme = pd.read_excel(dest, sheet_name='LEEME')
leeme_out = pd.concat([leeme, leeme_extra], ignore_index=True)
with pd.ExcelWriter(dest, engine='openpyxl', mode='a', if_sheet_exists='replace') as xw:
    leeme_out.to_excel(xw, index=False, sheet_name='LEEME')

print('agregado a', dest)
print(resumen.to_string(index=False))
print('\nTop 8 empresas por KM perdido:')
print(x_emp[['RUC_EMPRESA','RAZON','SERVICIOS_AFECTADOS','PLACAS_AFECTADAS','DIAS_AFECTADOS','KM_PERDIDO_TOTAL']].head(8).to_string(index=False))
print('\nTop 8 rutas por KM perdido:')
print(x_ruta[['CODIGO_RUTA','SERVICIOS_AFECTADOS','PLACAS_AFECTADAS','DIAS_AFECTADOS','KM_PERDIDO_TOTAL']].head(8).to_string(index=False))
