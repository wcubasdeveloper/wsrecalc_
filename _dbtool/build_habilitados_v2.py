# -*- coding: utf-8 -*-
"""
EMPRESA_RUC_PLACA_IMEI_<RUC>_PROD_HABILITADOS_v2.xlsx  +  el SQL de habilitacion.

Version 2 = la hoja de siempre (EMPRESA-RUC-PLACA-IMEI) mas la traza de la ruta en dos
hojas, POLILINEA_IDA y POLILINEA_VUELTA (ORDEN | LATITUD | LONGITUD).

Para los vehiculos habilitados que aun no tienen IMEI se genera uno sintetico, siguiendo la
convencion ya usada en PROD: 15 digitos con prefijo 996. Cada candidato se verifica contra
el universo COMPLETO de IMEIs de SICM_UNIDAD_GPS antes de asignarlo, y contra los ya
asignados en esta misma corrida, para que no haya colisiones.

Este script NO escribe en la base de datos: deja el Excel y un .sql con los INSERT listos
para revisar y ejecutar aparte.

Uso: python _dbtool/build_habilitados_v2.py <dir_csv> <RUC>
"""
import csv
import random
import sys
from datetime import date

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SRC = sys.argv[1] if len(sys.argv) > 1 else 'out'
RUC = sys.argv[2] if len(sys.argv) > 2 else '20160150832'
PREFIJO_IMEI = '996'
LARGO_IMEI = 15
# Las columnas de origen/usuario se dejan en NULL: no se estampa ningun valor.


def leer(nombre):
    with open(f'{SRC}/{nombre}', encoding='utf-8') as fh:
        return list(csv.DictReader(fh, delimiter='\t'))


habilitados = leer('habilitados.csv')
polilinea = leer('polilinea.csv')
usados = {f['IMEI'].strip() for f in leer('imeis_existentes.csv') if f['IMEI'].strip()}

# Placas que YA tienen fila en SICM_VEHICULO_MONITOREO (a veces bajo el RUC de otra empresa).
# NO se insertan ni se modifican: tocar esa fila afectaria a un RUC que ya opera. Se listan
# en excluir_placas.txt (una por linea) y quedan marcadas como EXCLUIDO en el Excel.
try:
    excluidas = {l.strip().upper() for l in open(f'{SRC}/excluir_placas.txt', encoding='utf-8')
                 if l.strip() and not l.startswith('#')}
except OSError:
    excluidas = set()

print(f'RUC {RUC} | habilitados: {len(habilitados)} | IMEIs ya usados en PROD: {len(usados):,}')
if excluidas:
    print(f'   placas excluidas (ya registradas): {", ".join(sorted(excluidas))}')

# ---------------- generacion de IMEIs ----------------
rnd = random.SystemRandom()
sin_imei = [h for h in habilitados
            if not h['IMEI'].strip() and h['PLACA'].strip().upper() not in excluidas]
nuevos = {}
for h in sin_imei:
    while True:
        cand = PREFIJO_IMEI + ''.join(str(rnd.randint(0, 9)) for _ in range(LARGO_IMEI - len(PREFIJO_IMEI)))
        if cand not in usados:          # ni existente en BD ni asignado en esta corrida
            usados.add(cand)
            nuevos[h['PLACA']] = cand
            break
    h['IMEI_NUEVO'] = cand

print(f'   sin IMEI: {len(sin_imei)}  ->  generados: {len(nuevos)}')
assert len(nuevos) == len(set(nuevos.values())), 'IMEI repetido entre los generados'
assert len(sin_imei) == len(nuevos), 'quedo algun vehiculo sin IMEI asignado'

# ---------------- excel ----------------
HDR = PatternFill('solid', fgColor='1F3864')
HDR_FONT = Font(color='FFFFFF', bold=True)
NUEVO = PatternFill('solid', fgColor='FFF2CC')

wb = openpyxl.Workbook()
ws = wb.active
ws.title = 'EMPRESA-RUC-PLACA-IMEI'
COLS = ['EMPRESA', 'RUC', 'PLACA', 'IMEI', 'RUTA', 'SENTIDO IDA', 'SENTIDO VUELTA', 'ORIGEN_IMEI']
ws.append(COLS)
for c in ws[1]:
    c.fill, c.font = HDR, HDR_FONT
    c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

for h in habilitados:
    ya = h['IMEI'].strip()
    if ya:
        marca = 'EXISTENTE'
    elif h['PLACA'].strip().upper() in excluidas:
        marca = 'EXCLUIDO - placa ya registrada con otro RUC'
    else:
        marca = 'NUEVO'
    ws.append([h['EMPRESA'], h['RUC'], h['PLACA'],
               ya or h.get('IMEI_NUEVO', ''), h['RUTA'],
               h['SENTIDO_IDA'], h['SENTIDO_VUELTA'], marca])
# El IMEI va como TEXTO para no perder ceros a la izquierda ni pasar a notacion cientifica.
for fila in ws.iter_rows(min_row=2):
    fila[3].number_format = '@'
    if fila[7].value == 'NUEVO':
        fila[3].fill = NUEVO

# ---------------- hojas de polilinea ----------------
# Una empresa puede tener VARIAS rutas activas (BELQUI TOURS tiene 3). En ese caso se emite
# una hoja por ruta y sentido: POLILINEA_1152_IDA, POLILINEA_1152_VUELTA, etc. Con una sola
# ruta se conservan los nombres de siempre: POLILINEA_IDA / POLILINEA_VUELTA.
# El sentido se toma de SNOMSENTIDO (el dato real: A=IDA, B=VUELTA), no se infiere.
grupos = {}
for p in polilinea:
    ruta = (p.get('CODIGO_RUTA') or '').strip()
    sent = (p.get('SNOMSENTIDO') or p.get('SSENTIDO') or '').strip().upper() or '?'
    grupos.setdefault((ruta, sent), []).append(p)

rutas = sorted({r for r, _ in grupos})
orden_sent = {'IDA': 0, 'VUELTA': 1}


def nombre_hoja(ruta, sent):
    base = f'POLILINEA_{sent}' if len(rutas) <= 1 else f'POLILINEA_{ruta}_{sent}'
    return base[:31]


for ruta in rutas:
    for sent in sorted({s for r, s in grupos if r == ruta}, key=lambda s: orden_sent.get(s, 9)):
        hoja = wb.create_sheet(nombre_hoja(ruta, sent))
        hoja.append(['RUTA', 'SENTIDO', 'ORDEN', 'LATITUD', 'LONGITUD'])
        for c in hoja[1]:
            c.fill, c.font = HDR, HDR_FONT
            c.alignment = Alignment(horizontal='center')
        for p in sorted(grupos[(ruta, sent)], key=lambda x: float(x['NORDEN'] or 0)):
            hoja.append([ruta, sent, int(float(p['NORDEN'] or 0)),
                         float(p['NLATITUD']), float(p['NLONGITUD'])])
        for col, ancho in (('A', 10), ('B', 10), ('C', 10), ('D', 16), ('E', 16)):
            hoja.column_dimensions[col].width = ancho
        hoja.freeze_panes = 'A2'
        for f in hoja.iter_rows(min_row=2):
            f[3].number_format = '0.000000'
            f[4].number_format = '0.000000'

for i, col in enumerate(COLS, 1):
    ancho = max(len(col) + 2, max((len(str(c.value or '')) for c in ws[get_column_letter(i)]), default=10) + 2)
    ws.column_dimensions[get_column_letter(i)].width = min(ancho, 60)
ws.freeze_panes = 'A2'
ws.auto_filter.ref = f'A1:H{ws.max_row}'

dest = f'_dbtool/EMPRESA_RUC_PLACA_IMEI_{RUC}_PROD_HABILITADOS_v2.xlsx'
wb.save(dest)
print(f'OK -> {dest}')
for (ruta, sent), pts in sorted(grupos.items()):
    print(f'   {nombre_hoja(ruta, sent)}: {len(pts):,} puntos')

# ---------------- SQL de habilitacion (NO se ejecuta) ----------------
sql_path = f'_dbtool/habilita_imeis_{RUC}.sql'
empresa = habilitados[0]['EMPRESA'] if habilitados else ''
with open(sql_path, 'w', encoding='utf-8') as fh:
    fh.write(f"-- Habilitacion de IMEIs para el RUC {RUC} ({empresa})\n")
    fh.write(f"-- Generado {date.today():%Y-%m-%d}. {len(nuevos)} vehiculos habilitados sin IMEI activo.\n")
    fh.write("--\n")
    fh.write("-- Los IMEI son sinteticos (prefijo 996, 15 digitos), verificados uno por uno contra\n")
    fh.write("-- el universo completo de SICM_UNIDAD_GPS: ninguno colisiona con los existentes.\n")
    fh.write("--\n")
    fh.write("-- Hacen falta DOS inserts por vehiculo, porque ninguna de estas placas tiene fila\n")
    fh.write("-- en SICM_VEHICULO_MONITOREO todavia:\n")
    fh.write("--   1) SICM_VEHICULO_MONITOREO  (la fila padre; IMEI y PLACA son NOT NULL)\n")
    fh.write("--   2) SICM_UNIDAD_GPS          (el equipo, apuntando a la fila padre)\n")
    fh.write("-- Los IDs salen de las secuencias que ya usa el sistema, NO de MAX()+1.\n")
    fh.write("--\n")
    fh.write("-- REVISAR ANTES DE EJECUTAR.\n")
    fh.write("-- Las columnas de trazabilidad (ORIGEN, ORIGEN_CREA, ID_USUARIO_CREA) se dejan\n")
    fh.write("-- deliberadamente SIN poblar: quedan en NULL.\n")
    fh.write("-- Ejecutar dentro de una transaccion y revisar los conteos antes del COMMIT.\n\n")

    for h in habilitados:
        if 'IMEI_NUEVO' not in h:
            continue
        placa, imei = h['PLACA'], h['IMEI_NUEVO']
        fh.write(f"-- {placa}\n")
        fh.write("INSERT INTO SICM_VEHICULO_MONITOREO "
                 "(ID_VEHICULO_MONITOREO, IMEI, PLACA, RUC, ID_ESTADO, FECHA_REGISTRO)\n")
        fh.write(f"  VALUES (SEQ_SICM_VEHICULO_MONITOREO.NEXTVAL, '{imei}', '{placa}', "
                 f"'{RUC}', 1, SYSDATE);\n")
        fh.write("INSERT INTO SICM_UNIDAD_GPS "
                 "(ID_UNIDAD_GPS, ID_VEHICULO_MONITOREO, IMEI, ID_ESTADO, FECHA_CREACION)\n")
        fh.write("  VALUES (SEQ_SICM_UNIDAD_GPS.NEXTVAL,\n"
                 "          (SELECT ID_VEHICULO_MONITOREO FROM SICM_VEHICULO_MONITOREO "
                 f"WHERE PLACA = '{placa}' AND IMEI = '{imei}'),\n")
        fh.write(f"          '{imei}', 1, SYSDATE);\n\n")

    # ORIGEN / ORIGEN_CREA se dejan sin poblar (quedan NULL), asi que el cuadre se hace por
    # RUC y por el prefijo de los IMEI generados.
    fh.write("-- Verificacion antes del COMMIT (deben salir "
             f"{len(nuevos)} y {len(nuevos)}):\n")
    fh.write("-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO\n"
             f"--  WHERE RUC = '{RUC}' AND IMEI LIKE '{PREFIJO_IMEI}%';\n")
    fh.write("-- SELECT COUNT(*) FROM SICM_UNIDAD_GPS g\n"
             "--  JOIN SICM_VEHICULO_MONITOREO vm ON vm.ID_VEHICULO_MONITOREO = g.ID_VEHICULO_MONITOREO\n"
             f"--  WHERE vm.RUC = '{RUC}' AND g.IMEI LIKE '{PREFIJO_IMEI}%';\n")
    fh.write("-- COMMIT;\n")

print(f'OK -> {sql_path}  ({len(nuevos) * 2} INSERT, requiere revision)')

# ---------------- UPDATE para placas que YA tienen fila propia con IMEI mutilado ----------------
# Formato de corregir_placas.csv (TAB): PLACA, ID_VEHICULO_MONITOREO, ID_UNIDAD_GPS, IMEI_VIEJO,
# VM_EST, GPS_EST. Solo se listan aqui placas cuya fila ya esta bajo el RUC correcto: si esta
# bajo otro RUC hay que regularizarlo antes, no se toca desde aqui.
try:
    corregir = leer('corregir_placas.csv')
except OSError:
    corregir = []

if corregir:
    upd_path = f'_dbtool/corrige_imeis_{RUC}.sql'
    with open(upd_path, 'w', encoding='utf-8') as fh:
        fh.write(f"-- Reasignacion de IMEI para placas del RUC {RUC} con IMEI mutilado.\n")
        fh.write(f"-- Generado {date.today():%Y-%m-%d}. {len(corregir)} placas.\n--\n")
        fh.write("-- No se 'limpia el formato': el IMEI sin el sufijo suele estar ya asignado a otro\n")
        fh.write("-- vehiculo (el sufijo fue el apano para liberarlo al trasladar el equipo). Se asigna\n")
        fh.write("-- IMEI nuevo, verificado contra las dos tablas.\n")
        fh.write("-- Las filas en estado 2 se reactivan a 1; sin eso no cuentan como habilitadas.\n")
        fh.write("-- Las columnas de trazabilidad NO se tocan.\n\n")
        for c in corregir:
            while True:
                cand = PREFIJO_IMEI + ''.join(str(rnd.randint(0, 9)) for _ in range(LARGO_IMEI - len(PREFIJO_IMEI)))
                if cand not in usados:
                    usados.add(cand)
                    break
            c['IMEI_NUEVO'] = cand
            act_vm = ', ID_ESTADO = 1' if c['VM_EST'].strip() != '1' else ''
            act_gps = ', ID_ESTADO = 1' if c['GPS_EST'].strip() != '1' else ''
            fh.write(f"-- {c['PLACA']}   {c['IMEI_VIEJO']}  ->  {cand}\n")
            fh.write(f"UPDATE SICM_VEHICULO_MONITOREO SET IMEI = '{cand}'{act_vm}\n")
            fh.write(f" WHERE ID_VEHICULO_MONITOREO = {c['ID_VEHICULO_MONITOREO']}"
                     f" AND PLACA = '{c['PLACA']}' AND IMEI = '{c['IMEI_VIEJO']}';\n")
            fh.write(f"UPDATE SICM_UNIDAD_GPS SET IMEI = '{cand}'{act_gps}\n")
            fh.write(f" WHERE ID_UNIDAD_GPS = {c['ID_UNIDAD_GPS']} AND IMEI = '{c['IMEI_VIEJO']}';\n\n")
        fh.write("-- Verificacion antes del COMMIT:\n")
        fh.write(f"-- SELECT COUNT(*) FROM SICM_VEHICULO_MONITOREO\n"
                 f"--  WHERE RUC = '{RUC}' AND (LENGTH(IMEI) <> 15 OR REGEXP_LIKE(IMEI,'[^0-9]'));  -- 0\n")
        fh.write("-- SELECT COUNT(*) FROM (SELECT IMEI FROM SICM_UNIDAD_GPS WHERE ID_ESTADO=1\n"
                 "--                       GROUP BY IMEI HAVING COUNT(*) > 1);  -- 0\n")
        fh.write("-- COMMIT;\n")
    print(f'OK -> {upd_path}  ({len(corregir) * 2} UPDATE)')
    for c in corregir:
        print(f"     {c['PLACA']}: {c['IMEI_VIEJO']} -> {c['IMEI_NUEVO']}")
