# -*- coding: utf-8 -*-
"""
RANKING_PROVEEDORES_GPS_14ago_<hoy>.xlsx

Ranking de eficiencia de proveedores GPS (operadores tecnologicos), periodo 14-ago-2026 -> hoy.

FUENTE DE LOS RECHAZOS -- SICM_RECEPCION_RESUMEN, no SICM_BITACORA_CONEXION.
    En la bitacora de conexion los 484.739 rechazos del periodo tienen el RUC en NULO (si el
    token no valida, el sistema no sabe de que empresa es la conexion), asi que no se pueden
    atribuir a ningun proveedor. SICM_RECEPCION_RESUMEN, en cambio, trae OPERADOR y
    RUC_PROVEEDOR poblados en el 100% de las filas, incluidas las rechazadas.
    Ahi "rechazo" = trama recibida y descartada: CODIGO_RESULTADO <> 0
    (segun src/Domain/Entities/RecepcionResumenItem.cs: "0=aceptada; resto = TrackErrorCode").

NORMALIZACION DE NOMBRES -- OPERADOR es texto libre y el mismo proveedor aparece escrito de
    muchas formas ("ABEXA", "Abexa Cloud", "ABEXA CLOUD COMPANY SAC", "Abexa - tigrillo"...).
    Sin agrupar, ABEXA saldria como una docena de proveedores distintos. Se agrupa con el mapa
    CANONICOS; la hoja VARIANTES_NOMBRE deja ver que se unifico con que, para auditarlo.

Entrada : recepcion_por_operador.csv (TAB) del extractor, y opcionalmente token_maestro.csv
Salida  : _dbtool/RANKING_PROVEEDORES_GPS_14ago_<hoy>.xlsx
"""
import csv
import sys
import unicodedata
from collections import defaultdict
from datetime import date

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SRC_RECEP = sys.argv[1] if len(sys.argv) > 1 else 'out'
SRC_TOKEN = sys.argv[2] if len(sys.argv) > 2 else None
DEST = f'_dbtool/RANKING_PROVEEDORES_GPS_14ago_{date.today():%d%b%Y}.xlsx'
DESDE = '2026-08-14'

# CODIGO_RESULTADO -> motivo legible (src/Domain/Enums/TrackErrorCode.cs)
MOTIVOS = {
    0: 'Aceptada', 1: 'Formato invalido', 2: 'Timestamp invalido', 3: 'Token invalido',
    4: 'Trama rechazada', 5: 'Identificador nulo', 6: 'IMEI invalido',
    7: 'Placa invalida', 8: 'Coordenadas invalidas', 9: 'Velocidad invalida',
    10: 'Operador invalido', 11: 'Identificador invalido', 12: 'Ruta invalida',
    13: 'Sentido invalido', 14: 'Conductor invalido', 15: 'Mensaje muy grande',
    16: 'Timestamp anterior al viaje', 17: 'Timestamp fuera de rango',
    18: 'IMEI no registrado', 19: 'Placa no coincide',
}

CANONICOS = [
    ('ABEXA', 'ABEXA'),
    ('SOLSATEL', 'SOLSATEL'), ('SOLTATEL', 'SOLSATEL'),
    ('GYZTEC', 'GYZTEC'),
    ('SITEXPRES', 'SIT EXPRESS'),
    ('TELEMATIX', 'TELEMATIX'),
    ('JMSECURITY', 'JM SECURITY GLOBAL'),
    ('STRONGTRACK', 'STRONGTRACK'), ('RONGTRACK', 'STRONGTRACK'),
    # 'PERU' esta en SUFIJOS, asi que "SATELITE PERU" y "SATELITE PERU" (con tilde) se
    # reducen ambos a "SATELITE": la regla tiene que ser por ese prefijo, no por SATELITEPERU.
    ('SATELLITALPATROL', 'SATELLITAL PATROL'),
    ('SATELITE', 'SATELITE PERU'),
    ('LECOMPERU', 'LECOMPERU'), ('LECOM', 'LECOMPERU'),
    ('TIDY', 'TIDY'),
    ('SIMAITS', 'SIMA ITS'),
    ('SEGURIPER', 'SEGURIPER'), ('SEGUTIPER', 'SEGURIPER'),
    ('SEGURTRACK', 'SEGURTRACK'),
    ('KOTEXI', 'KOTEXI'),
    ('EDSA', 'EDSA'),
    ('UBITEL', 'UBITEL'),
    ('SMARTTRAFFIC', 'SMART TRAFFIC'),
    ('SMARTINDUSTRY', 'SMART INDUSTRY'),
    ('OVERSIGHT', 'OVERSIGHT'),
    ('MSGLOBAL', 'MS GLOBAL'),
    ('TECNYTTE', 'TECNYTTE'),
    ('GLASTRACK', 'GLASS'), ('GLASS', 'GLASS'),
    ('TCONTUR', 'TCONTUR'),
    ('TUMICRO', 'TUMICRO'),
    ('GODSAC', 'GODSAC'),
    ('CHALO', 'CHALO'),
    ('VELSAT', 'VELSAT'),
    ('VIPUSA', 'VIPUSA'),
    ('OPCAPITAL', 'OP CAPITAL'),
    ('SATELLITALPATROL', 'SATELLITAL PATROL'),
    ('SISTEMASINTEGRALES', 'SIDET'),
    ('TECNOLOGIAENSEGURIDAD', 'TECNOLOGIA EN SEGURIDAD AUTOMOTRIZ'),
]

SUFIJOS = ('SAC', 'SA', 'SAA', 'EIRL', 'SRL', 'SCRL', 'COMPANY', 'PERU', 'AERODIRECTO',
           'CLOUD', 'TECH', 'MOBILITY', 'GPS', 'GLOBAL', 'SAS')


def limpiar(nombre):
    if not nombre:
        return ''
    s = unicodedata.normalize('NFKD', nombre).encode('ascii', 'ignore').decode('ascii')
    s = ''.join(c for c in s.upper() if c.isalnum() or c == ' ')
    return ''.join(p for p in s.split() if p not in SUFIJOS)


def canonico(nombre):
    limpio = limpiar(nombre)
    if not limpio:
        return '(SIN OPERADOR)'
    for prefijo, canon in CANONICOS:
        if limpio.startswith(prefijo):
            return canon
    # Sin regla: no se inventa agrupacion, pero se devuelve el nombre SIN TILDES y en
    # mayusculas, para que "SATELITE PERU" y "SATELITE PERU" (con tilde) no queden como dos
    # proveedores distintos solo por la tilde.
    sin_tilde = unicodedata.normalize('NFKD', nombre).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(sin_tilde.upper().split())


def leer(ruta):
    with open(ruta, encoding='utf-8') as fh:
        return list(csv.DictReader(fh, delimiter='\t'))


def ent(v):
    try:
        return int(float(v)) if v not in (None, '') else 0
    except ValueError:
        return 0


# ---------------- carga ----------------
filas = leer(f'{SRC_RECEP}/recepcion_por_operador.csv')

# El OPERADOR de la bitacora viene como "NOMBRE|RUC"; en recepcion suele venir limpio, pero
# se corta igual por si acaso.
def nombre_operador(v):
    return (v or '').split('|')[0].strip()


agg = defaultdict(lambda: defaultdict(int))
por_codigo = defaultdict(lambda: defaultdict(int))
variantes = defaultdict(set)
rucs_por_prov = defaultdict(set)
placas_por_prov = defaultdict(int)

for f in filas:
    crudo = nombre_operador(f['OPERADOR'])
    prov = canonico(crudo)
    variantes[prov].add(crudo or '(vacio)')
    cod = ent(f['CODIGO_RESULTADO'])
    tramas = ent(f['TRAMAS'])
    a = agg[prov]
    a['TRAMAS'] += tramas
    a['FILAS'] += ent(f['FILAS'])
    if cod == 0:
        a['ACEPTADAS'] += tramas
    else:
        a['RECHAZADAS'] += tramas
        por_codigo[prov][cod] += tramas
    ruc = (f['RUC_PROVEEDOR'] or '').strip()
    if ruc and ruc != '(sin ruc)':
        rucs_por_prov[prov].add(ruc)
    placas_por_prov[prov] = max(placas_por_prov[prov], ent(f['PLACAS']))

# RUCs registrados en el maestro de tokens (universo contractual, no solo quien transmitio)
rucs_registrados = defaultdict(set)
nombres_empresa = {}
if SRC_TOKEN:
    try:
        for f in leer(f'{SRC_TOKEN}/token_maestro.csv'):
            ruc = (f['RUC_EMPRESA'] or '').strip()
            if ruc:
                rucs_registrados[canonico(f['OPERADOR_TECNOLOGICO'])].add(ruc)
                nombres_empresa[ruc] = (f['NOMBRE_EMPRESA_TRANSPORTE'] or '').strip()
    except OSError:
        pass

# ---------------- ranking ----------------
ranking = []
for prov, a in agg.items():
    tramas = a['TRAMAS']
    rech = a['RECHAZADAS']
    top = sorted(por_codigo[prov].items(), key=lambda kv: -kv[1])[:1]
    ranking.append({
        'PROVEEDOR_GPS': prov,
        'RUCS_QUE_TRANSMITIERON': len(rucs_por_prov[prov]),
        'RUCS_REGISTRADOS': len(rucs_registrados.get(prov, ())) or None,
        'TRAMAS_TOTAL': tramas,
        'TRAMAS_ACEPTADAS': a['ACEPTADAS'],
        'TRAMAS_RECHAZADAS': rech,
        'PCT_RECHAZO': round(rech / tramas * 100, 3) if tramas else None,
        'PCT_ACEPTACION': round(a['ACEPTADAS'] / tramas * 100, 3) if tramas else None,
        'MOTIVO_PRINCIPAL': MOTIVOS.get(top[0][0], f'cod {top[0][0]}') if top else '',
        'TRAMAS_MOTIVO_PRINCIPAL': top[0][1] if top else 0,
        'PLACAS': placas_por_prov[prov],
        'VARIANTES_NOMBRE': len(variantes[prov]),
    })

ranking.sort(key=lambda r: (r['PCT_RECHAZO'] if r['PCT_RECHAZO'] is not None else 999,
                            -r['TRAMAS_TOTAL']))
for i, r in enumerate(ranking, 1):
    r['PUESTO'] = i

# ---------------- desglose por motivo ----------------
codigos_vistos = sorted({c for d in por_codigo.values() for c in d})
detalle_motivo = []
for prov in sorted(por_codigo, key=lambda p: -agg[p]['RECHAZADAS']):
    fila = {'PROVEEDOR_GPS': prov, 'TRAMAS_RECHAZADAS': agg[prov]['RECHAZADAS']}
    for c in codigos_vistos:
        fila[f'{c} - {MOTIVOS.get(c, "?")}'] = por_codigo[prov].get(c, 0)
    detalle_motivo.append(fila)

# ---------------- excel ----------------
HDR = PatternFill('solid', fgColor='1F3864')
HDR_FONT = Font(color='FFFFFF', bold=True)
VERDE = PatternFill('solid', fgColor='E2EFDA')
ROJO = PatternFill('solid', fgColor='FCE4E4')


def hoja(wb, titulo, filas_, columnas, primera=False):
    ws = wb.active if primera else wb.create_sheet()
    ws.title = titulo
    ws.append(columnas)
    for c in ws[1]:
        c.fill, c.font = HDR, HDR_FONT
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    for f in filas_:
        ws.append([f.get(c) for c in columnas])
    for i, col in enumerate(columnas, 1):
        anchos = [len(str(f.get(col) or '')) for f in filas_] or [0]
        ws.column_dimensions[get_column_letter(i)].width = min(max(len(col) + 2, max(anchos) + 2), 40)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    return ws


wb = openpyxl.Workbook()

ws = hoja(wb, 'RANKING_PROVEEDOR', ranking, [
    'PUESTO', 'PROVEEDOR_GPS', 'RUCS_QUE_TRANSMITIERON', 'RUCS_REGISTRADOS',
    'TRAMAS_TOTAL', 'TRAMAS_ACEPTADAS', 'TRAMAS_RECHAZADAS', 'PCT_RECHAZO',
    'PCT_ACEPTACION', 'MOTIVO_PRINCIPAL', 'TRAMAS_MOTIVO_PRINCIPAL', 'PLACAS',
    'VARIANTES_NOMBRE'], primera=True)
for fila in ws.iter_rows(min_row=2):
    pct = fila[7].value
    if pct is None:
        continue
    if pct <= 1:
        fila[7].fill = VERDE
    elif pct >= 20:
        fila[7].fill = ROJO

hoja(wb, 'RECHAZOS_POR_MOTIVO', detalle_motivo,
     ['PROVEEDOR_GPS', 'TRAMAS_RECHAZADAS'] + [f'{c} - {MOTIVOS.get(c, "?")}' for c in codigos_vistos])

filas_var = [{'PROVEEDOR_GPS': p, 'VARIANTES': len(v),
              'NOMBRES_TAL_CUAL_EN_LA_BD': ' | '.join(sorted(v))}
             for p, v in sorted(variantes.items(), key=lambda kv: -len(kv[1]))]
hoja(wb, 'VARIANTES_NOMBRE', filas_var, ['PROVEEDOR_GPS', 'VARIANTES', 'NOMBRES_TAL_CUAL_EN_LA_BD'])

ws = wb.create_sheet('LEEME', 0)
for fila in [
    ['RANKING DE EFICIENCIA - PROVEEDORES GPS'],
    [],
    ['Periodo', f'{DESDE} al {date.today():%Y-%m-%d}'],
    ['Generado', f'{date.today():%Y-%m-%d}'],
    ['Fuente', 'SICM_RECEPCION_RESUMEN (PROD 172.18.0.156/ORCL)'],
    [],
    ['COMO SE ORDENA'],
    ['', 'De MENOR a MAYOR % de tramas rechazadas. Puesto 1 = mas eficiente.'],
    [],
    ['DEFINICIONES'],
    ['TRAMAS_TOTAL', 'Tramas recibidas del proveedor en el periodo.'],
    ['TRAMAS_ACEPTADAS', 'CODIGO_RESULTADO = 0.'],
    ['TRAMAS_RECHAZADAS', 'CODIGO_RESULTADO <> 0 (cualquier TrackErrorCode).'],
    ['PCT_RECHAZO', 'RECHAZADAS / TOTAL * 100. Verde <= 1%, rojo >= 20%.'],
    ['RUCS_QUE_TRANSMITIERON', 'Empresas de transporte distintas que transmitieron via ese proveedor.'],
    ['RUCS_REGISTRADOS', 'Empresas registradas al proveedor en GPS_EMP_TRANSPORTE_TOKEN.'],
    ['MOTIVO_PRINCIPAL', 'Codigo de rechazo con mas tramas para ese proveedor.'],
    [],
    ['POR QUE NO SE USO SICM_BITACORA_CONEXION'],
    ['', 'Los 484,739 rechazos de conexion del periodo tienen el RUC en NULO: si el token'],
    ['', 'no valida, el sistema no sabe de que empresa es la conexion. No son atribuibles a'],
    ['', 'ningun proveedor. SICM_RECEPCION_RESUMEN trae OPERADOR y RUC_PROVEEDOR poblados'],
    ['', 'en el 100% de sus filas, incluidas las rechazadas.'],
    [],
    ['ADVERTENCIA SOBRE LOS NOMBRES'],
    ['', 'OPERADOR es texto libre: el mismo proveedor aparece escrito de varias formas'],
    ['', '(ABEXA / Abexa Cloud / ABEXA CLOUD COMPANY SAC / Abexa - tigrillo). Se agruparon'],
    ['', 'por nombre normalizado. Revisar la hoja VARIANTES_NOMBRE para auditar cada'],
    ['', 'agrupacion; VARIANTES_NOMBRE en el ranking indica cuantas formas se unificaron.'],
]:
    ws.append(fila)
ws['A1'].font = Font(bold=True, size=14)
for celda in ('A7', 'A10', 'A19', 'A25'):
    ws[celda].font = Font(bold=True)
ws.column_dimensions['A'].width = 26
ws.column_dimensions['B'].width = 84

wb.save(DEST)

tot_t = sum(r['TRAMAS_TOTAL'] for r in ranking)
tot_r = sum(r['TRAMAS_RECHAZADAS'] for r in ranking)
print(f'OK -> {DEST}')
print(f'   proveedores: {len(ranking)}  |  tramas: {tot_t:,}  |  rechazadas: {tot_r:,} ({tot_r/tot_t*100:.2f}%)')
print('\n   TOP 5 MEJORES:')
for r in ranking[:5]:
    print(f'     {r["PUESTO"]:>2}. {r["PROVEEDOR_GPS"]:<26} {r["PCT_RECHAZO"]:>7}%  '
          f'{r["RUCS_QUE_TRANSMITIERON"]:>3} RUCs  {r["TRAMAS_TOTAL"]:>14,} tramas')
print('\n   TOP 5 PEORES:')
for r in ranking[-5:]:
    print(f'     {r["PUESTO"]:>2}. {r["PROVEEDOR_GPS"]:<26} {r["PCT_RECHAZO"]:>7}%  '
          f'{r["RUCS_QUE_TRANSMITIERON"]:>3} RUCs  {r["TRAMAS_TOTAL"]:>14,} tramas')
