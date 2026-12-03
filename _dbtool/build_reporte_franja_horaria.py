import oracledb, os, sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, LineChart, Reference

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

# Uso: build_reporte_franja_horaria.py <FECHA_MIN DD/MM/YYYY> <FECHA_MAX DD/MM/YYYY> <archivo_salida.xlsx> [etiqueta]
FMIN = sys.argv[1] if len(sys.argv) > 1 else "03/06/2026"
FMAX = sys.argv[2] if len(sys.argv) > 2 else "02/07/2026"
OUT_PATH = sys.argv[3] if len(sys.argv) > 3 else r"D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_dbtool\REPORTE_FRANJA_HORARIA_PERIODO1.xlsx"
ETIQUETA = sys.argv[4] if len(sys.argv) > 4 else "Periodo 1"

def q(sql):
    cur.execute(sql)
    cols = [c[0] for c in cur.description]
    return cols, cur.fetchall()

# --- 1) Indicador de referencia (tal cual lo dio el usuario) ---
cols_carr, rows_carr = q(f"""
    SELECT
        vsksr.CARROCERIA_SUBSIDIO             AS CARROCERIA_SUBSIDIO,
        COUNT(DISTINCT vsksr.PLACA )          AS CANTIDAD_VEHICULOS,
        SUM(vsksr.KM_COMERCIALES_APROBADO + vsksr.KM_ADICIONAL_APROBADO) AS TOTAL_KILOMETRAJE
    FROM V_SICM_KM_SERVICIO_RECALC vsksr
    WHERE vsksr.FECHA_SERVICIO >= TO_DATE('{FMIN}', 'DD/MM/YYYY')
      AND vsksr.FECHA_SERVICIO <= TO_DATE('{FMAX}', 'DD/MM/YYYY')
    GROUP BY vsksr.CARROCERIA_SUBSIDIO
    ORDER BY TOTAL_KILOMETRAJE DESC
""")

# --- 2) Detalle: empresa + dia + franja horaria (1h) ---
cols_det, rows_det = q(f"""
    SELECT
        v.RUC_EMPRESA,
        v.FECHA_SERVICIO,
        EXTRACT(HOUR FROM v.HORA_INICIO) AS FRANJA_HORARIA,
        COUNT(*) AS VIAJES,
        SUM(v.KM_COMERCIALES_APROBADO + v.KM_ADICIONAL_APROBADO) AS KM
    FROM V_SICM_KM_SERVICIO_RECALC v
    WHERE v.FECHA_SERVICIO >= TO_DATE('{FMIN}', 'DD/MM/YYYY')
      AND v.FECHA_SERVICIO <= TO_DATE('{FMAX}', 'DD/MM/YYYY')
      AND v.HORA_INICIO IS NOT NULL
    GROUP BY v.RUC_EMPRESA, v.FECHA_SERVICIO, EXTRACT(HOUR FROM v.HORA_INICIO)
    ORDER BY v.RUC_EMPRESA, v.FECHA_SERVICIO, FRANJA_HORARIA
""")
print(f"Detalle empresa-dia-franja: {len(rows_det)} filas")

# --- 3) Consolidado por empresa + franja horaria (suma de todos los dias) ---
cols_emp, rows_emp = q(f"""
    SELECT
        v.RUC_EMPRESA,
        EXTRACT(HOUR FROM v.HORA_INICIO) AS FRANJA_HORARIA,
        COUNT(*) AS VIAJES,
        SUM(v.KM_COMERCIALES_APROBADO + v.KM_ADICIONAL_APROBADO) AS KM
    FROM V_SICM_KM_SERVICIO_RECALC v
    WHERE v.FECHA_SERVICIO >= TO_DATE('{FMIN}', 'DD/MM/YYYY')
      AND v.FECHA_SERVICIO <= TO_DATE('{FMAX}', 'DD/MM/YYYY')
      AND v.HORA_INICIO IS NOT NULL
    GROUP BY v.RUC_EMPRESA, EXTRACT(HOUR FROM v.HORA_INICIO)
    ORDER BY v.RUC_EMPRESA, FRANJA_HORARIA
""")

# --- 4) Consolidado general por franja horaria (todas las empresas y dias) ---
cols_gen, rows_gen = q(f"""
    SELECT
        EXTRACT(HOUR FROM v.HORA_INICIO) AS FRANJA_HORARIA,
        COUNT(*) AS VIAJES,
        SUM(v.KM_COMERCIALES_APROBADO + v.KM_ADICIONAL_APROBADO) AS KM
    FROM V_SICM_KM_SERVICIO_RECALC v
    WHERE v.FECHA_SERVICIO >= TO_DATE('{FMIN}', 'DD/MM/YYYY')
      AND v.FECHA_SERVICIO <= TO_DATE('{FMAX}', 'DD/MM/YYYY')
      AND v.HORA_INICIO IS NOT NULL
    GROUP BY EXTRACT(HOUR FROM v.HORA_INICIO)
    ORDER BY FRANJA_HORARIA
""")

# --- 5) Nombres de empresa (RAZON_SOCIAL por RUC) ---
rucs = sorted({r[0] for r in rows_det})
ruc_nombre = {}
CHUNK = 500
for i in range(0, len(rucs), CHUNK):
    chunk = rucs[i:i+CHUNK]
    in_list = "','".join(chunk)
    cur.execute(f"SELECT RUC, RAZON_SOCIAL FROM TM_EMPRESA@DBL_ORCLATU WHERE RUC IN ('{in_list}') AND ID_ESTADO = 1")
    for ruc, nombre in cur.fetchall():
        ruc_nombre[ruc] = nombre
print(f"Empresas con nombre resuelto: {len(ruc_nombre)} / {len(rucs)}")

cur.close(); con.close()

def nombre(ruc):
    return ruc_nombre.get(ruc, '(sin nombre en padron)')

# =============================== EXCEL ===============================
wb = Workbook()
HEADER_FILL = PatternFill("solid", fgColor="4472C4")
HEADER_FONT = Font(bold=True, color="FFFFFF")

def encabezado(ws, headers):
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    ws.freeze_panes = "A2"

# --- Hoja 1: Indicador Carroceria (referencia del usuario) ---
ws1 = wb.active
ws1.title = "Indicador Carroceria"
encabezado(ws1, ["CARROCERIA_SUBSIDIO", "CANTIDAD_VEHICULOS", "TOTAL_KILOMETRAJE"])
for r in rows_carr:
    ws1.append([r[0], r[1], round(float(r[2]), 2)])
for i, w in enumerate([22, 20, 20], start=1):
    ws1.column_dimensions[get_column_letter(i)].width = w

# --- Hoja 2: Consolidado General por Franja Horaria (+ grafico) ---
ws2 = wb.create_sheet("Consolidado General-Franja")
encabezado(ws2, ["FRANJA_HORARIA", "VIAJES", "KM"])
for r in rows_gen:
    ws2.append([int(r[0]), int(r[1]), round(float(r[2]), 2)])
for i, w in enumerate([16, 14, 16], start=1):
    ws2.column_dimensions[get_column_letter(i)].width = w

n = len(rows_gen)
chart1 = BarChart()
chart1.title = f"Viajes por franja horaria (consolidado, {ETIQUETA})"
chart1.y_axis.title = "Viajes"
chart1.x_axis.title = "Franja horaria (hora del dia)"
data = Reference(ws2, min_col=2, min_row=1, max_row=n+1)
cats = Reference(ws2, min_col=1, min_row=2, max_row=n+1)
chart1.add_data(data, titles_from_data=True)
chart1.set_categories(cats)
chart1.width, chart1.height = 22, 10
ws2.add_chart(chart1, "E2")

chart2 = LineChart()
chart2.title = f"KM contabilizados por franja horaria (consolidado, {ETIQUETA})"
chart2.y_axis.title = "KM"
chart2.x_axis.title = "Franja horaria (hora del dia)"
data2 = Reference(ws2, min_col=3, min_row=1, max_row=n+1)
chart2.add_data(data2, titles_from_data=True)
chart2.set_categories(cats)
chart2.width, chart2.height = 22, 10
ws2.add_chart(chart2, "E23")

# --- Hoja 3: Consolidado por Empresa + Franja Horaria (suma de todos los dias) ---
ws3 = wb.create_sheet("Consolidado Empresa-Franja")
encabezado(ws3, ["RUC_EMPRESA", "EMPRESA", "FRANJA_HORARIA", "VIAJES", "KM"])
for r in rows_emp:
    ws3.append([r[0], nombre(r[0]), int(r[1]), int(r[2]), round(float(r[3]), 2)])
for i, w in enumerate([14, 55, 16, 12, 14], start=1):
    ws3.column_dimensions[get_column_letter(i)].width = w

# --- Hoja 4: Detalle Empresa + Dia + Franja Horaria (el detalle completo pedido) ---
ws4 = wb.create_sheet("Detalle Empresa-Dia-Franja")
encabezado(ws4, ["RUC_EMPRESA", "EMPRESA", "FECHA_SERVICIO", "FRANJA_HORARIA", "VIAJES", "KM"])
for r in rows_det:
    ws4.append([r[0], nombre(r[0]), r[1].strftime("%Y-%m-%d"), int(r[2]), int(r[3]), round(float(r[4]), 2)])
for i, w in enumerate([14, 55, 14, 16, 10, 14], start=1):
    ws4.column_dimensions[get_column_letter(i)].width = w

wb.save(OUT_PATH)
print(f"OK -> {OUT_PATH}")
print(f"Filas: indicador={len(rows_carr)} | consolidado_general={len(rows_gen)} | consolidado_empresa={len(rows_emp)} | detalle={len(rows_det)}")
