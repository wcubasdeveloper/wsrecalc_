"""
Genera las listas curadas (aprobar-lista / rechazar-lista) para el lote 2: las 2,502
observaciones SIN_SUSTENTO_SUFICIENTE, con la regla confirmada por el usuario:
  - diff (validado - aprobado) > 0  -> APROBAR (aunque el ajuste sea minimo)
  - diff <= 0                        -> RECHAZAR
      * <50% de puntos dentro del corredor/desvio -> Motivo 1 (fuera de area de influencia)
      * resto (diff==0 confirma lo mismo, o diff<0 valida menos) -> Motivo 3 (Otros)

Fuente: reporte_previo_lote2.txt (recalculado en vivo justo antes de este script).
Salida: aprobar_lote2.csv ("id,km") y rechazar_lote2.csv ("id|motivo_id|comentario"),
listas para --aprobar-lista / --rechazar-lista.
"""
import csv

SRC = '_recalcobservacion/reporte_previo_lote2.txt'
OUT_APROBAR = '_recalcobservacion/aprobar_lote2.csv'
OUT_RECHAZAR = '_recalcobservacion/rechazar_lote2.csv'

MOTIVO1_BASE = ("Se rechaza la observación al verificarse que el desvío ejecutado se encuentra fuera "
                "del área de influencia, conforme la definición contenida en el literal a), artículo 3 "
                "del lineamiento operativo.")

filas = []
with open(SRC, encoding='latin-1') as f:
    r = csv.DictReader(f, delimiter='|')
    for row in r:
        if row['VEREDICTO_SUGERIDO'] != 'SIN_SUSTENTO_SUFICIENTE':
            continue
        validado = float(row['KM_COMERCIALES_CSV_VALIDADO'])
        aprobado = float(row['KM_APROBADO_ORIGINAL'])
        diff = round(validado - aprobado, 2)
        row['_diff'] = diff
        row['_pct'] = float(row['PCT_PUNTOS_DENTRO_BUFFER'])
        filas.append(row)

print(f"Total SIN_SUSTENTO_SUFICIENTE en el reporte fresco: {len(filas)}")

aprobar = [r for r in filas if r['_diff'] > 0]
rechazar = [r for r in filas if r['_diff'] <= 0]
rech_motivo1 = [r for r in rechazar if r['_pct'] < 50]
rech_motivo3 = [r for r in rechazar if r['_pct'] >= 50]

print(f"  APROBAR: {len(aprobar)}")
print(f"  RECHAZAR: {len(rechazar)}  (motivo1={len(rech_motivo1)}  motivo3={len(rech_motivo3)})")

# ---------- aprobar_lote2.csv: "id,km" ----------
with open(OUT_APROBAR, 'w', encoding='utf-8', newline='') as f:
    for row in aprobar:
        f.write(f"{row['ID_OBSERVACION']},{row['_diff']:.2f}\n")

# ---------- rechazar_lote2.csv: "id|motivo_id|comentario" ----------
def comentario_motivo1(pct):
    return MOTIVO1_BASE + f" El {100 - pct:.0f}% de los puntos del CSV cae fuera del corredor/desvío autorizado."

def comentario_motivo3(diff, validado, aprobado):
    if diff == 0:
        return (f"Se rechaza el aumento solicitado: al validar la información GPS enviada por la empresa, "
                f"se confirma que el kilometraje recorrido corresponde al mismo monto ya aprobado ({aprobado:.2f} km). "
                f"No se evidencia kilometraje adicional que sustente el aumento solicitado.")
    else:
        return (f"Se rechaza el aumento solicitado: al validar la información GPS enviada por la empresa, "
                f"se determina un kilometraje ({validado:.2f} km) menor al ya aprobado ({aprobado:.2f} km), "
                f"es decir {abs(diff):.2f} km menos. La información presentada no sustenta el aumento solicitado.")

with open(OUT_RECHAZAR, 'w', encoding='utf-8', newline='') as f:
    for row in rech_motivo1:
        com = comentario_motivo1(row['_pct'])
        assert '|' not in com
        f.write(f"{row['ID_OBSERVACION']}|1|{com}\n")
    for row in rech_motivo3:
        validado = float(row['KM_COMERCIALES_CSV_VALIDADO'])
        aprobado = float(row['KM_APROBADO_ORIGINAL'])
        com = comentario_motivo3(row['_diff'], validado, aprobado)
        assert '|' not in com
        f.write(f"{row['ID_OBSERVACION']}|3|{com}\n")

print()
print(f"Escrito: {OUT_APROBAR} ({len(aprobar)} lineas)")
print(f"Escrito: {OUT_RECHAZAR} ({len(rechazar)} lineas)")
print()
print("Muestra aprobar (3 primeras):")
with open(OUT_APROBAR, encoding='utf-8') as f:
    for i, l in zip(range(3), f): print(' ', l.strip())
print("Muestra rechazar (3 primeras):")
with open(OUT_RECHAZAR, encoding='utf-8') as f:
    for i, l in zip(range(3), f): print(' ', l.strip()[:160])
