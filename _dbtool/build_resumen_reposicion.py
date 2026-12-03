import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

rows = [
    (1, "20341477108", "Si", "2,334 viajes validos / 31,715.45 km (ID_CARGA=2)"),
    (2, "20117997953", "Si", "1,259 viajes validos / 26,367.85 km (ID_CARGA=3); 2 placas sin historial descartadas"),
    (3, "20137089166", "Si", "3,374 viajes validos / 37,827.37 km (ID_CARGA=4)"),
    (4, "20138179363", "No", "Archivo subido correspondia a otro RUC (20102110421, ajeno al lote) - pendiente indefinido (decision del usuario)"),
    (5, "20147972891", "Si", "1,246 viajes validos / 50,565.76 km (ID_CARGA=6 y 7, 2 rutas)"),
    (6, "20555552069", "Si", "2,583 viajes validos / 46,595.05 km (ID_CARGA=8)"),
    (7, "20386503517", "Si", "1,738 viajes validos / 48,637.20 km (ID_CARGA=9)"),
    (8, "20138053939", "Si", "4,457 viajes validos / 45,388.00 km (ID_CARGA=10 y 11, 2 rutas)"),
    (11, "20600682726", "No", "Formato de fecha invalido (M/d/yyyy H:mm) en los 2 archivos - pendiente reexportacion"),
    (12, "20551844961", "No", "Formato de fecha invalido (M/d/yyyy h:mm:ss AM/PM) en los 2 archivos - pendiente reexportacion"),
    (15, "20142622701", "Si", "296 viajes validos / 7,664.36 km (ID_CARGA=12); 82% no supero KM oficial"),
    (16, "20174455024", "Si", "164 viajes validos / 5,303.68 km (ID_CARGA=13); 10 de ~30 placas sin historial de referencia"),
    (20, "20166514607", "Si", "1,462 viajes validos / 86,644.58 km (ID_CARGA=14 y 15, 2 rutas)"),
    (21, "20607295256", "No", "Formato de fecha invalido + 3 columnas vacias extra - pendiente reexportacion"),
    (29, "20107603647", "Si", "4,340 viajes validos / 47,983.34 km (ID_CARGA=16)"),
    (30, "20143750231", "Si", "2,530 viajes validos / 19,935.88 km (ID_CARGA=17)"),
    (31, "20473199514", "Si", "3,444 viajes validos / 52,957.44 km (ID_CARGA=18)"),
    (32, "20503370574", "Si", "1,228 viajes validos / 46,791.94 km (ID_CARGA=19,20,21 - 3 dias)"),
    (33, "20212971601", "Si", "635 viajes validos / 20,426.29 km (ID_CARGA=22,23,24 - 3 dias)"),
    (34, "20155274477", "Si", "824 viajes validos / 29,186.99 km (ID_CARGA=25,26,27 - 3 dias)"),
    (35, "20100830362", "Si", "1,269 viajes validos / 42,732.68 km (ID_CARGA=28,29, 2 rutas); 68% no supero oficial"),
    (37, "20136831314", "Si", "1,301 viajes validos / 79,267.58 km (ID_CARGA=30)"),
    (40, "20126968176", "No", "Formato incompatible (12 cols, FECHORA_INI_VIAJE vacio, comillas) en los 11 archivos - pendiente reexportacion"),
    (41, "20505103441", "No", "Formato incompatible (mismo patron que orden 40) - pendiente reexportacion"),
    (42, "20492943011", "No", "Formato incompatible + RUC ajeno en archivo (20392965948) - pendiente"),
    (44, "20144539975", "No", "Formato incompatible (mismo patron que orden 40) - pendiente reexportacion"),
    (50, "20107410253", "Si", "968 viajes validos / 36,345.73 km (ID_CARGA=31)"),
    (52, "20109580083", "Si", "1,866 viajes validos / 101,020.40 km (ID_CARGA=33; 2 intentos previos cortados sin datos huerfanos)"),
    (53, "20167341447", "No", "Formato incompatible (mismo patron que orden 40, 11 archivos) - pendiente reexportacion"),
    (54, "20160314452", "No", "RUC_EMPRESA vacio en el archivo - pendiente reexportacion"),
    (64, "20537552329", "Parcial", "465 viajes validos / 20,605.38 km (ID_CARGA=48, ruta 1177, tras 4 intentos); ruta 1178 rechazada 100% por padron (placas no registradas en esa ruta); 6 archivos duplicados/solapados omitidos"),
    (65, "20109842380", "Si", "559 viajes validos / 23,201.31 km (ID_CARGA=34); 74% no supero KM oficial"),
    (66, "20259783152", "No", "RUC ajeno en archivo (20259783159, ultimos digitos distintos) - pendiente confirmar RUC correcto"),
    (67, "20117182640", "Si", "335 viajes validos / 10,775.60 km (ID_CARGA=35)"),
    (68, "20602530672", "Si", "1,668 viajes validos / 65,824.62 km (ID_CARGA=36,37); 2 archivos fuera de rango omitidos"),
    (70, "20107648829", "Si", "3,164 viajes validos / 163,425.86 km (ID_CARGA=38-41, 4 rutas, empresa grande ~17M filas)"),
    (71, "20608669419", "No", "RUC_EMPRESA vacio en el archivo - pendiente reexportacion"),
    (72, "20138144578", "Si", "1,093 viajes validos / 43,247.27 km (ID_CARGA=42)"),
    (73, "20160058430", "Parcial", "1,672 viajes validos / 69,950.20 km (ID_CARGA=43,44, 2 de 3 rutas); ruta 1435 rechazada 100% (codigo de ruta con sufijo -SX no coincide con padron)"),
    (74, "20504710557", "No", "Archivo separado por comas (no por |), fecha sin segundos, IMEI corrupto en notacion cientifica - pendiente reexportacion completa"),
    (76, "20504326617", "Si", "1,901 viajes validos / 77,702.06 km (ID_CARGA=46); 1 archivo duplicado/solapado omitido"),
    (77, "20610055631", "Si", "1,813 viajes validos / 55,765.51 km (ID_CARGA=47); 1 archivo duplicado de otra empresa (orden 76) encontrado y omitido"),
    (81, "20145380546", "No", "RUC ajeno en archivo (20123356366, totalmente distinto) - pendiente confirmar de que empresa es"),
    (82, "20101024483", "Si", "2,443 viajes validos / 62,239.03 km (ID_CARGA=50-59, 10 cargas diarias); 21 de 31 archivos fuera de rango omitidos intencionalmente"),
    (84, "20136617746", "No", "Formato de fecha invalido (dd/MM/yyyy HH:mm, sin segundos) - pendiente reexportacion"),
    (87, "20107789139", "No", "RUC invalido en archivo (2961221, 7 digitos) - pendiente reexportacion con RUC correcto"),
    (89, "20148044989", "No", "Formato incompatible + RUC ajeno (20546685964) - pendiente"),
    (90, "20164563066", "No", "Formato incompatible + CODIGO_RUTA con comillas/espacio - pendiente"),
    (91, "20609002566", "No", "Formato incompatible + RUC ajeno (20202047883) - pendiente"),
    (92, "20604667616", "No", "Formato incompatible + RUC invalido de 13 digitos (2054551660640) - pendiente"),
]

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Resumen Reposicion"

headers = ["N", "POSICION", "RUC", "FLAG_PROCESO", "OBS"]
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(row=1, column=c)
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill(start_color="305496", end_color="305496", fill_type="solid")
    cell.alignment = Alignment(horizontal="center", vertical="center")

green = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
yellow = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
red = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")

for i, (pos, ruc, flag, obs) in enumerate(rows, start=1):
    r = i + 1
    ws.cell(row=r, column=1, value=i)
    ws.cell(row=r, column=2, value=pos)
    ws.cell(row=r, column=3, value=ruc)
    fcell = ws.cell(row=r, column=4, value=flag)
    if flag == "Si":
        fcell.fill = green
    elif flag == "Parcial":
        fcell.fill = yellow
    else:
        fcell.fill = red
    fcell.alignment = Alignment(horizontal="center")
    ws.cell(row=r, column=5, value=obs)

ws.column_dimensions["A"].width = 6
ws.column_dimensions["B"].width = 10
ws.column_dimensions["C"].width = 16
ws.column_dimensions["D"].width = 14
ws.column_dimensions["E"].width = 110
ws.freeze_panes = "A2"

si_count = sum(1 for r in rows if r[2] == "Si")
parcial_count = sum(1 for r in rows if r[2] == "Parcial")
no_count = sum(1 for r in rows if r[2] == "No")
ws2 = wb.create_sheet("Totales")
ws2.append(["Total empresas", len(rows)])
ws2.append(["Procesadas completas (Si)", si_count])
ws2.append(["Procesadas parcialmente (Parcial)", parcial_count])
ws2.append(["No procesadas (No)", no_count])
ws2.append([])
ws2.append(["Nota", "RUC 20601400562 (tambien orden 66 en el Excel original, junto con 20259783152) no tiene carpeta en csv_entrada - no incluido en este reporte."])
ws2.column_dimensions["A"].width = 30
ws2.column_dimensions["B"].width = 90

out_path = r"D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalcreposicion\RESUMEN_51_EMPRESAS.xlsx"
wb.save(out_path)
print(f"OK: {out_path}")
print(f"Si={si_count} Parcial={parcial_count} No={no_count} Total={len(rows)}")
