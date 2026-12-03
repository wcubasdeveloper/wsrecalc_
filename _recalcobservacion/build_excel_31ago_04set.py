# -*- coding: utf-8 -*-
"""Excel de revision de observaciones - tramo 31/08/2026 al 04/09/2026.
Entrada: reporte_31ago_04set.txt (salida de _recalcobservacion en modo reporte).
NO escribe en base de datos.
"""
import os
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, PieChart, Reference

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "reporte_31ago_04set.txt")
DEST = os.path.join(BASE, "OBSERVACIONES_31ago_04set2026.xlsx")

AZUL = "1F3864"
AZUL2 = "2E5C9A"
GRIS = "F2F2F2"
ROJO = "C00000"
VERDE = "2E7D32"
AMBAR = "BF8F00"
_t = Side(style="thin", color="BFBFBF")
BORDE = Border(left=_t, right=_t, top=_t, bottom=_t)

NUM = ["KM_RUTA_SENTIDO", "KM_COMERCIALES_ORIGINAL", "KM_APROBADO_ORIGINAL", "CANT_PUNTOS_CSV",
       "KM_CARGADO_CSV_ACTUAL_INGENUO", "KM_COMERCIALES_CSV_VALIDADO", "PCT_PUNTOS_DENTRO_BUFFER",
       "CANT_SALTOS_DISTANCIA", "KM_AJUSTADO_SUGERIDO", "MONTO_SUGERIDO_SOLES",
       "PCT_SOLAPAMIENTO_CSV_VS_OFICIAL"]


def leer():
    for enc in ("utf-8", "cp1252", "cp850", "latin-1"):
        try:
            d = pd.read_csv(SRC, sep="|", encoding=enc)
            break
        except Exception:
            continue
    for c in NUM:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    # Regla: el ajuste no puede llevar el total por encima de KM_RUTA_SENTIDO + 2.
    # Si lo supera NO se rechaza: se aprueba ajustando al tope.
    d["TOPE"] = d["KM_RUTA_SENTIDO"] + 2
    d["KM_FINAL_SIN_TOPE"] = d["KM_APROBADO_ORIGINAL"] + d["KM_AJUSTADO_SUGERIDO"]
    d["SUPERA_TOPE"] = d["KM_FINAL_SIN_TOPE"] > d["TOPE"]
    d["KM_AJUSTE_FINAL"] = (d[["KM_FINAL_SIN_TOPE", "TOPE"]].min(axis=1)
                            - d["KM_APROBADO_ORIGINAL"]).clip(lower=0).round(3)
    return d


def titulo(ws, r, txt, size=13, color=AZUL):
    c = ws.cell(row=r, column=1, value=txt)
    c.font = Font(bold=True, size=size, color=color)
    return r + 1


def nota(ws, r, txt):
    c = ws.cell(row=r, column=1, value=txt)
    c.font = Font(italic=True, size=9, color="595959")
    return r + 1


def tabla(ws, row, df, money=(), pct=(), w=None, total=False, filtro=False):
    for j, col in enumerate(df.columns, 1):
        c = ws.cell(row=row, column=j, value=str(col).replace("_", " "))
        c.font = Font(bold=True, color="FFFFFF", size=9)
        c.fill = PatternFill("solid", fgColor=AZUL2)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDE
    r0 = row + 1
    for i, (_, rec) in enumerate(df.iterrows()):
        for j, col in enumerate(df.columns, 1):
            v = rec[col]
            if pd.isna(v):
                v = None
            if isinstance(v, (bool,)):
                v = "SI" if v else "NO"
            c = ws.cell(row=r0 + i, column=j, value=v)
            c.border = BORDE
            c.font = Font(size=9)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if col in money:
                    c.number_format = '"S/ "#,##0.00'
                elif col in pct:
                    c.number_format = '0.0"%"'
                elif isinstance(v, float):
                    c.number_format = "#,##0.00"
                else:
                    c.number_format = "#,##0"
            if i % 2:
                c.fill = PatternFill("solid", fgColor=GRIS)
    r1 = r0 + len(df) - 1
    for j, col in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(j)].width = (w or {}).get(col, max(11, min(30, len(str(col)) + 3)))
    rt = r1
    if total:
        rt = r1 + 1
        ws.cell(row=rt, column=1, value="TOTAL")
        for j, col in enumerate(df.columns, 1):
            c = ws.cell(row=rt, column=j)
            c.fill = PatternFill("solid", fgColor=AZUL)
            c.font = Font(bold=True, color="FFFFFF")
            c.border = BORDE
            if col in ("OBS", "KM_AJUSTE_FINAL", "MONTO_SUGERIDO_SOLES", "KM_AJUSTADO_SUGERIDO", "SOLES"):
                c.value = float(df[col].sum())
                c.number_format = '"S/ "#,##0.00' if col in money else "#,##0.00"
    if filtro and len(df):
        ws.freeze_panes = ws.cell(row=r0, column=1)
        ws.auto_filter.ref = "A{}:{}{}".format(r0 - 1, get_column_letter(len(df.columns)), r1)
    return r0, r1, rt


COLS_DET = ["ID_OBSERVACION", "ID_SERVICIO", "RUC_EMPRESA", "CODIGO_RUTA", "SENTIDO", "PLACA",
            "FECHA_SERVICIO", "CARROCERIA_SUBSIDIO", "KM_RUTA_SENTIDO", "KM_APROBADO_ORIGINAL",
            "CANT_PUNTOS_CSV", "KM_COMERCIALES_CSV_VALIDADO", "PCT_PUNTOS_DENTRO_BUFFER",
            "PCT_SOLAPAMIENTO_CSV_VS_OFICIAL", "METODO_CALCULO", "KM_AJUSTADO_SUGERIDO",
            "SUPERA_TOPE", "KM_AJUSTE_FINAL", "MONTO_SUGERIDO_SOLES"]


def main():
    d = leer()
    ap = d[d.VEREDICTO_SUGERIDO == "SUGIERE_APROBAR_AUMENTO"].copy()
    rz = d[d.VEREDICTO_SUGERIDO == "SIN_SUSTENTO_SUFICIENTE"].copy()
    vm = d[d.VEREDICTO_SUGERIDO == "REVISAR_TRAZA_INSUFICIENTE"].copy()
    ap["MONTO_FINAL"] = (ap["MONTO_SUGERIDO_SOLES"] * ap["KM_AJUSTE_FINAL"]
                         / ap["KM_AJUSTADO_SUGERIDO"].replace(0, pd.NA)).fillna(0).round(2)

    wb = Workbook()

    # ---------------- RESUMEN
    ws = wb.active
    ws.title = "RESUMEN"
    ws.sheet_view.showGridLines = False
    r = titulo(ws, 1, "OBSERVACIONES DE VIAJES - TRAMO 31/08/2026 al 04/09/2026", 15)
    r = nota(ws, r, "Validacion del CSV cargado por la empresa contra las reglas del subsidio, sin delay, con validacion de desvios autorizados.")
    r = nota(ws, r, "Este archivo es solo de revision. No se ha escrito nada en base de datos.")
    r += 1

    kp = [("Observaciones evaluadas", len(d), "#,##0", None),
          ("Con CSV cargado", int((d.CANT_PUNTOS_CSV > 0).sum()), "#,##0", None),
          ("PARA APROBAR", len(ap), "#,##0", VERDE),
          ("PARA RECHAZAR", len(rz), "#,##0", ROJO),
          ("Revisar a mano", len(vm), "#,##0", AMBAR),
          ("KM de ajuste a reconocer", float(ap["KM_AJUSTE_FINAL"].sum()), "#,##0.00", VERDE),
          ("MONTO A RECONOCER", float(ap["MONTO_FINAL"].sum()), '"S/ "#,##0.00', VERDE)]
    for i, (lab, val, fmt, col) in enumerate(kp):
        ws.cell(row=r + i, column=1, value=lab).font = Font(size=11, bold=(i in (2, 3, 6)))
        c = ws.cell(row=r + i, column=2, value=float(val))
        c.number_format = fmt
        c.font = Font(size=12, bold=True, color=col or AZUL)
        c.alignment = Alignment(horizontal="right")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 18
    r += len(kp) + 1

    r = titulo(ws, r, "Reparto por veredicto", 12)
    v = d.groupby("VEREDICTO_SUGERIDO", as_index=False).agg(OBS=("ID_OBSERVACION", "count"))
    v["PCT"] = (v["OBS"] / v["OBS"].sum() * 100).round(1)
    r0, r1, rt = tabla(ws, r, v, pct=("PCT",), w={"VEREDICTO_SUGERIDO": 32})
    pie = PieChart()
    pie.title = "Reparto por veredicto"
    pie.height = 8
    pie.width = 13
    pie.add_data(Reference(ws, min_col=2, min_row=r0 - 1, max_row=r1), titles_from_data=True)
    pie.set_categories(Reference(ws, min_col=1, min_row=r0, max_row=r1))
    ws.add_chart(pie, "E" + str(r0 - 1))
    r = r1 + 2

    r = titulo(ws, r, "Aprobables por dia", 12)
    dd = ap.groupby("FECHA_SERVICIO", as_index=False).agg(
        OBS=("ID_OBSERVACION", "count"), KM_AJUSTE_FINAL=("KM_AJUSTE_FINAL", "sum"),
        MONTO_SUGERIDO_SOLES=("MONTO_FINAL", "sum")).round(2)
    r0, r1, rt = tabla(ws, r, dd, money=("MONTO_SUGERIDO_SOLES",), total=True)
    r = rt + 2

    r = titulo(ws, r, "Efecto del tope KM_RUTA_SENTIDO + 2", 12)
    r = nota(ws, r, "Superar el tope NO es causal de rechazo: la observacion se aprueba ajustando el monto al tope.")
    tp = pd.DataFrame([
        {"CONCEPTO": "Aprobables que superan el tope", "VALOR": int(ap["SUPERA_TOPE"].sum())},
        {"CONCEPTO": "KM de ajuste sin aplicar tope", "VALOR": round(float(ap["KM_AJUSTADO_SUGERIDO"].sum()), 2)},
        {"CONCEPTO": "KM de ajuste aplicando tope", "VALOR": round(float(ap["KM_AJUSTE_FINAL"].sum()), 2)},
        {"CONCEPTO": "KM recortados por el tope", "VALOR": round(float(ap["KM_AJUSTADO_SUGERIDO"].sum() - ap["KM_AJUSTE_FINAL"].sum()), 2)}])
    tabla(ws, r, tp, w={"CONCEPTO": 36})

    # ---------------- POR EMPRESA
    ws2 = wb.create_sheet("POR EMPRESA")
    ws2.sheet_view.showGridLines = False
    r = titulo(ws2, 1, "APROBACIONES Y RECHAZOS POR EMPRESA", 14)
    r += 1
    g1 = ap.groupby("RUC_EMPRESA", as_index=False).agg(
        APROBAR=("ID_OBSERVACION", "count"), KM_AJUSTE_FINAL=("KM_AJUSTE_FINAL", "sum"),
        MONTO=("MONTO_FINAL", "sum"))
    g2 = rz.groupby("RUC_EMPRESA", as_index=False).agg(RECHAZAR=("ID_OBSERVACION", "count"))
    g = g1.merge(g2, on="RUC_EMPRESA", how="outer").fillna(0)
    g["TOTAL_OBS"] = g["APROBAR"] + g["RECHAZAR"]
    g["PCT_APROB"] = (g["APROBAR"] / g["TOTAL_OBS"].replace(0, pd.NA) * 100).round(1)
    for c in ("APROBAR", "RECHAZAR", "TOTAL_OBS"):
        g[c] = g[c].astype(int)
    g = g.sort_values("MONTO", ascending=False).round(2)
    r0, r1, rt = tabla(ws2, r, g, money=("MONTO",), pct=("PCT_APROB",), w={"RUC_EMPRESA": 16})
    ch = BarChart()
    ch.type = "col"
    ch.title = "Monto a reconocer por empresa (S/)"
    ch.height = 10
    ch.width = 24
    ch.add_data(Reference(ws2, min_col=g.columns.get_loc("MONTO") + 1, min_row=r0 - 1, max_row=r1),
                titles_from_data=True)
    ch.set_categories(Reference(ws2, min_col=1, min_row=r0, max_row=r1))
    ws2.add_chart(ch, "A" + str(r1 + 3))

    # ---------------- APROBAR
    ws3 = wb.create_sheet("APROBAR")
    ws3.sheet_view.showGridLines = False
    r = titulo(ws3, 1, "OBSERVACIONES PARA APROBAR", 14)
    r = nota(ws3, r, "KM_AJUSTE_FINAL es el kilometraje adicional que se reconoce, ya con el tope aplicado.")
    r += 1
    det = ap[COLS_DET + ["MONTO_FINAL"]].sort_values(["RUC_EMPRESA", "FECHA_SERVICIO", "ID_OBSERVACION"])
    tabla(ws3, r, det.round(3), money=("MONTO_SUGERIDO_SOLES", "MONTO_FINAL"),
          pct=("PCT_PUNTOS_DENTRO_BUFFER", "PCT_SOLAPAMIENTO_CSV_VS_OFICIAL"), filtro=True)

    # ---------------- RECHAZAR
    ws4 = wb.create_sheet("RECHAZAR")
    ws4.sheet_view.showGridLines = False
    r = titulo(ws4, 1, "OBSERVACIONES PARA RECHAZAR", 14)
    r = nota(ws4, r, "El CSV no acredita kilometraje adicional: o no supera lo ya reconocido, o sus puntos no validan contra la ruta.")
    r += 1
    detr = rz[COLS_DET].sort_values(["RUC_EMPRESA", "FECHA_SERVICIO", "ID_OBSERVACION"])
    tabla(ws4, r, detr.round(3), pct=("PCT_PUNTOS_DENTRO_BUFFER", "PCT_SOLAPAMIENTO_CSV_VS_OFICIAL"), filtro=True)

    # ---------------- VERIFICAR A MANO
    ws5 = wb.create_sheet("VERIFICAR A MANO")
    ws5.sheet_view.showGridLines = False
    r = titulo(ws5, 1, "REVISAR A MANO - TRAZA INSUFICIENTE", 14)
    r = nota(ws5, r, "Menos de 5 puntos en el CSV: la traza no permite concluir de forma confiable.")
    r += 1
    if len(vm):
        tabla(ws5, r, vm[COLS_DET + ["MOTIVO_OBSERVACION_EMPRESA"]].round(3),
              w={"MOTIVO_OBSERVACION_EMPRESA": 60})
    else:
        nota(ws5, r, "Ninguna.")

    # ---------------- LEEME
    ws6 = wb.create_sheet("LEEME")
    ws6.sheet_view.showGridLines = False
    r = titulo(ws6, 1, "CRITERIOS APLICADOS", 14)
    r += 1
    for txt in [
        "TRAMO: viajes de servicio del 31/08/2026 al 04/09/2026, observaciones PENDIENTE del area DO.",
        "",
        "REGLAS DE VALIDACION",
        "  - Se recalcula el kilometraje con los puntos del CSV que la empresa cargo (SICM_KM_TRAZA_CORREGIDA).",
        "  - Corredor de ruta: buffer de 1000 m, identico al motor oficial.",
        "  - Desvios autorizados: buffer de 500 m, validados por ruta y dia.",
        "  - NO se aplica la regla de delay, por tratarse de data pasada.",
        "  - Saltos mayores a 1 km se descartan, igual que en el motor oficial.",
        "",
        "METODO DE CALCULO",
        "  - COMPARAR_TOTALES: el CSV cubre el viaje completo; se compara total contra total.",
        "  - SUMAR_COMPLEMENTO: el CSV cubre solo el tramo faltante; se suma como complemento.",
        "  - El criterio se decide por el solapamiento temporal del CSV con el viaje oficial.",
        "",
        "CRITERIO DE APROBACION",
        "  - El KM de ajuste es ADICIONAL a lo ya reconocido; nunca lo reemplaza.",
        "  - Se rechaza si el CSV no supera el kilometraje ya pagado: no se resta kilometraje.",
        "  - Tope: KM_RUTA_SENTIDO + 2. Superarlo NO es causal de rechazo; se aprueba ajustando al tope.",
        "  - Solo se considera el viaje de la observacion, no viajes adicionales que traiga el CSV.",
        "",
        "SALIDA",
        "  - Los textos de resolucion son genericos, sin montos ni detalle tecnico.",
        "  - La ejecucion se hace con PKG_SICM_DO_APROBACION.SP_ACTUALIZAR_OBSERVACION.",
    ]:
        c = ws6.cell(row=r, column=1, value=txt)
        c.font = Font(size=10, bold=txt.isupper() and len(txt) > 3)
        r += 1
    ws6.column_dimensions["A"].width = 105

    wb.save(DEST)
    print("Excel:", DEST)
    print("\nRESUMEN")
    print("  evaluadas     : {:,}".format(len(d)))
    print("  APROBAR       : {:,}".format(len(ap)))
    print("  RECHAZAR      : {:,}".format(len(rz)))
    print("  revisar a mano: {:,}".format(len(vm)))
    print("  KM ajuste     : {:,.2f}".format(ap["KM_AJUSTE_FINAL"].sum()))
    print("  MONTO         : S/ {:,.2f}".format(ap["MONTO_FINAL"].sum()))
    print("  superan tope  : {:,}".format(int(ap["SUPERA_TOPE"].sum())))


if __name__ == "__main__":
    main()
