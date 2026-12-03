import oracledb, os, re, glob
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

def limpio(s):
    if not isinstance(s, str):
        return s
    return ILLEGAL_CHARACTERS_RE.sub('', s)

BASE = r"D:\SUBSIDIO_DU006\RPTAS_CARTAS_PERIODO 1_APROBADOS"

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# --- 1) DB: por RUC y ESTADO_REVISION (APROBADO = Caso1 auto, PENDIENTE = Caso2 revision manual) ---
cur.execute("""
    SELECT RUC_EMPRESA, ESTADO_REVISION, COUNT(*), SUM(KM_COMERCIALES)
    FROM SICM_REPO2_VIAJE
    GROUP BY RUC_EMPRESA, ESTADO_REVISION
""")
db_por_ruc = {}
for ruc, estado, n, km in cur.fetchall():
    db_por_ruc.setdefault(ruc, {})[estado] = (n, float(km or 0))

# --- 2) resumen.md de cada carpeta: RUC, resultado, y totales de NO_APLICA (no viven en BD) ---
carpetas = sorted(glob.glob(os.path.join(BASE, "*")))
filas = []
for carpeta in carpetas:
    nombre = os.path.basename(carpeta)
    if not re.match(r'^\d+-\d{11}$', nombre):
        continue
    ruc = nombre.split('-')[-1]
    resumen_path = os.path.join(carpeta, "resumen.md")
    if not os.path.exists(resumen_path):
        filas.append(dict(carpeta=nombre, ruc=ruc, resultado="SIN_PROCESAR"))
        continue
    with open(resumen_path, encoding='utf-8') as f:
        txt = f.read()

    m_res = re.search(r'\*\*Resultado\*\*:\s*(FAVORABLE|NO FAVORABLE)', txt)
    resultado = m_res.group(1) if m_res else "?"

    row = dict(carpeta=nombre, ruc=ruc, resultado=resultado)

    if resultado == "FAVORABLE":
        m = re.search(r'KM calculado total:\s*([\d.]+)', txt)
        row['km_calculado_total'] = float(m.group(1)) if m else 0.0
        m = re.search(r'Viajes auto-aprobados \(Caso 1[^)]*\):\s*(\d+)', txt)
        row['viajes_auto_aprobados_md'] = int(m.group(1)) if m else 0
        m = re.search(r'Viajes pendientes de revision manual \(Caso 2[^)]*\):\s*(\d+)', txt)
        row['viajes_pendientes_md'] = int(m.group(1)) if m else 0
        m = re.search(r'Excede el tope historico de la placa \(Caso 1\):\s*(\d+)\s*viajes,\s*([\d.]+)\s*km', txt)
        row['excede_tope_viajes'] = int(m.group(1)) if m else 0
        row['excede_tope_km'] = float(m.group(2)) if m else 0.0
        m = re.search(r'Fuera de la ventana horaria \(Caso 2\):\s*(\d+)\s*viajes,\s*([\d.]+)\s*km', txt)
        row['fuera_ventana_viajes'] = int(m.group(1)) if m else 0
        row['fuera_ventana_km'] = float(m.group(2)) if m else 0.0
    else:
        # NO FAVORABLE: primeras lineas del motivo de rechazo, como referencia
        # (acepta tanto "## Motivo de rechazo" original como "## Motivo de rechazo (actualizado)"
        # -- esta ultima variante se usa cuando el byte nulo ya se limpio pero se encontro un
        # problema distinto, ej. RUC_EMPRESA no coincide, y se reemplazo la lista vieja de errores
        # de formato por el motivo real y actual)
        m = re.search(r'## Motivo de rechazo(?:\s*\(actualizado\))?\s*\n+([\s\S]{0,500})', txt)
        row['motivo_rechazo'] = limpio((m.group(1).strip() if m else '').replace('\n', ' '))[:400]
        # clasificacion automatica de la causa (para agrupar rechazos por patron, no solo texto libre)
        if 'RUC_EMPRESA de TODAS las filas' in txt or 'RUC no coincide' in row['motivo_rechazo']:
            row['causa'] = 'RUC_NO_COINCIDE (el byte nulo ya se limpio; el RUC_EMPRESA de la data no corresponde a esta empresa)'
        elif 'binario' in txt.lower() or '.xlsx' in row['motivo_rechazo'].lower():
            row['causa'] = 'ARCHIVO_BINARIO (.xlsx guardado como .csv, no es texto plano)'
        elif 'columnas_invalidas' in row['motivo_rechazo']:
            row['causa'] = 'ESTRUCTURA (numero de columnas distinto a 11)'
        elif 'formato_invalido' in row['motivo_rechazo'] and 'fila 2' in row['motivo_rechazo']:
            # patron sistematico detectado: byte nulo (0x00) envolviendo la fecha en TODOS los archivos
            row['causa'] = 'BYTE NULO (0x00) en la fecha -- defecto sistematico de exportacion (sin limpiar en esta corrida)'
        else:
            row['causa'] = 'OTRO (ver motivo de rechazo)'

    # Cruce con BD (autoridad real de lo efectivamente insertado/aprobado)
    db = db_por_ruc.get(ruc, {})
    n_aprob, km_aprob = db.get('APROBADO', (0, 0.0))
    n_pend, km_pend = db.get('PENDIENTE', (0, 0.0))
    row['viajes_aprobados_db'] = n_aprob
    row['km_aprobados_db'] = km_aprob
    row['viajes_pendientes_db'] = n_pend
    row['km_pendientes_db'] = km_pend

    filas.append(row)

cur.close(); con.close()

# --- 3) Excel ---
wb = Workbook()

# --- Hoja 1: Resumen por empresa ---
ws = wb.active
ws.title = "Resumen por empresa"
headers = [
    "Carpeta", "RUC", "Resultado",
    "Viajes auto-aprobados (Caso 1)", "KM auto-aprobado",
    "Viajes pendientes revision manual (Caso 2)", "KM pendiente revision",
    "Viajes NO_APLICA - excede tope (Caso 1)", "KM excede tope",
    "Viajes NO_APLICA - fuera ventana (Caso 2)", "KM fuera ventana",
    "Total viajes NO_APLICA (no aprobados)", "Total KM NO_APLICA",
    "KM total calculado (todo el archivo)", "Motivo rechazo (si NO FAVORABLE)",
]
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="4472C4")
    cell.alignment = Alignment(horizontal="center", wrap_text=True)

tot_aprob_v = tot_aprob_km = tot_pend_v = tot_pend_km = 0
tot_exc_v = tot_exc_km = tot_fv_v = tot_fv_km = 0
tot_km_calc = 0
n_no_favorable = 0
n_sin_procesar = 0

for row in filas:
    resultado = row['resultado']
    if resultado == "SIN_PROCESAR":
        n_sin_procesar += 1
        ws.append([row['carpeta'], row['ruc'], resultado, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "(no tiene resumen.md)"])
        continue
    if resultado != "FAVORABLE":
        n_no_favorable += 1
        ws.append([row['carpeta'], row['ruc'], resultado, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, row.get('motivo_rechazo', '')])
        continue

    v_aprob = row['viajes_aprobados_db']; km_aprob = round(row['km_aprobados_db'], 2)
    v_pend = row['viajes_pendientes_db']; km_pend = round(row['km_pendientes_db'], 2)
    v_exc = row['excede_tope_viajes']; km_exc = round(row['excede_tope_km'], 2)
    v_fv = row['fuera_ventana_viajes']; km_fv = round(row['fuera_ventana_km'], 2)
    v_noaplica = v_exc + v_fv; km_noaplica = round(km_exc + km_fv, 2)
    km_calc = round(row['km_calculado_total'], 2)

    ws.append([
        row['carpeta'], row['ruc'], resultado,
        v_aprob, km_aprob,
        v_pend, km_pend,
        v_exc, km_exc,
        v_fv, km_fv,
        v_noaplica, km_noaplica,
        km_calc, "",
    ])

    tot_aprob_v += v_aprob; tot_aprob_km += km_aprob
    tot_pend_v += v_pend; tot_pend_km += km_pend
    tot_exc_v += v_exc; tot_exc_km += km_exc
    tot_fv_v += v_fv; tot_fv_km += km_fv
    tot_km_calc += km_calc

# fila de totales
r = ws.max_row + 2
ws.cell(row=r, column=1, value="TOTAL (33 empresas)").font = Font(bold=True)
ws.cell(row=r, column=4, value=tot_aprob_v).font = Font(bold=True)
ws.cell(row=r, column=5, value=round(tot_aprob_km, 2)).font = Font(bold=True)
ws.cell(row=r, column=6, value=tot_pend_v).font = Font(bold=True)
ws.cell(row=r, column=7, value=round(tot_pend_km, 2)).font = Font(bold=True)
ws.cell(row=r, column=8, value=tot_exc_v).font = Font(bold=True)
ws.cell(row=r, column=9, value=round(tot_exc_km, 2)).font = Font(bold=True)
ws.cell(row=r, column=10, value=tot_fv_v).font = Font(bold=True)
ws.cell(row=r, column=11, value=round(tot_fv_km, 2)).font = Font(bold=True)
ws.cell(row=r, column=12, value=tot_exc_v + tot_fv_v).font = Font(bold=True)
ws.cell(row=r, column=13, value=round(tot_exc_km + tot_fv_km, 2)).font = Font(bold=True)
ws.cell(row=r, column=14, value=round(tot_km_calc, 2)).font = Font(bold=True)

for i, w in enumerate([26, 13, 13, 14, 14, 16, 14, 16, 12, 16, 12, 16, 14, 16, 40], start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = "A2"

# --- Hoja 2: Totales generales ---
ws2 = wb.create_sheet("Totales generales")
ws2.append(["Concepto", "Viajes", "KM"])
for c in range(1, 4):
    cell = ws2.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="4472C4")

datos_generales = [
    ("Empresas procesadas (total carpetas)", len(filas), ""),
    ("Empresas FAVORABLE", len(filas) - n_no_favorable - n_sin_procesar, ""),
    ("Empresas NO FAVORABLE (rechazadas, no se proceso nada)", n_no_favorable, ""),
    ("Empresas sin resumen.md (no procesadas)", n_sin_procesar, ""),
    ("", "", ""),
    ("Viajes auto-aprobados (Caso 1 - dia sin KM oficial)", tot_aprob_v, round(tot_aprob_km, 2)),
    ("Viajes pendientes de revision manual (Caso 2 - dia con KM oficial)", tot_pend_v, round(tot_pend_km, 2)),
    ("Viajes NO aprobados - excede tope historico (Caso 1)", tot_exc_v, round(tot_exc_km, 2)),
    ("Viajes NO aprobados - fuera de ventana horaria (Caso 2)", tot_fv_v, round(tot_fv_km, 2)),
    ("Total viajes NO aprobados (no se guardaron en BD)", tot_exc_v + tot_fv_v, round(tot_exc_km + tot_fv_km, 2)),
    ("", "", ""),
    ("Total viajes calculados por el motor (todas las casuisticas)",
        tot_aprob_v + tot_pend_v + tot_exc_v + tot_fv_v, round(tot_km_calc, 2)),
]
for d in datos_generales:
    ws2.append(list(d))
for i, w in enumerate([60, 14, 14], start=1):
    ws2.column_dimensions[get_column_letter(i)].width = w

# --- Hoja 3: Empresas NO FAVORABLE / sin procesar (si las hay) ---
ws3 = wb.create_sheet("No favorables o sin procesar")
ws3.append(["Carpeta", "RUC", "Resultado", "Causa (clasificada)", "Motivo (detalle tecnico)"])
for c in range(1, 6):
    cell = ws3.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="C00000")
for row in filas:
    if row['resultado'] != "FAVORABLE":
        ws3.append([row['carpeta'], row['ruc'], row['resultado'], row.get('causa', ''), row.get('motivo_rechazo', '(no tiene resumen.md)')])
if ws3.max_row == 1:
    ws3.append(["(ninguna -- las 33 empresas quedaron FAVORABLE)", "", "", "", ""])
for i, w in enumerate([26, 13, 14, 55, 80], start=1):
    ws3.column_dimensions[get_column_letter(i)].width = w

out_path = r"D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_dbtool\REPORTE_REPODOS_33EMPRESAS.xlsx"
try:
    wb.save(out_path)
except PermissionError:
    out_path = out_path.replace(".xlsx", "_v2.xlsx")
    wb.save(out_path)
print(f"OK -> {out_path}")
print(f"Empresas: {len(filas)} | FAVORABLE: {len(filas)-n_no_favorable-n_sin_procesar} | NO FAVORABLE: {n_no_favorable} | sin resumen.md: {n_sin_procesar}")
print(f"Auto-aprobados: {tot_aprob_v} viajes / {round(tot_aprob_km,2)} km")
print(f"Pendientes revision manual: {tot_pend_v} viajes / {round(tot_pend_km,2)} km")
print(f"NO aprobados (excede tope + fuera ventana): {tot_exc_v+tot_fv_v} viajes / {round(tot_exc_km+tot_fv_km,2)} km")
