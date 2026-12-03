"""
Genera aprobar_lote5.csv: los 47 AL_TOPE_TRAZA_SUCIA -- ya pasaron el filtro punto por
punto (corredor/desvio/salto/velocidad-cero); se aprueban con diff = validado - aprobado,
sin exigir 95% dentro del corredor ni 0 saltos (logica confirmada por el usuario).
"""
import csv

SRC = '_recalcobservacion/reporte_589.txt'
OUT = '_recalcobservacion/aprobar_lote5.csv'

grupo = []
with open(SRC, encoding='latin-1') as f:
    r = csv.DictReader(f, delimiter='|')
    for row in r:
        if row['VEREDICTO_SUGERIDO'] != 'SUGIERE_APROBAR_AUMENTO':
            continue
        km_ruta = float(row['KM_RUTA_SENTIDO'])
        km_validado = float(row['KM_COMERCIALES_CSV_VALIDADO'])
        km_ingenuo = float(row['KM_CARGADO_CSV_ACTUAL_INGENUO'])
        pct_dentro = float(row['PCT_PUNTOS_DENTRO_BUFFER'])
        saltos = int(row['CANT_SALTOS_DISTANCIA'])
        al_tope = km_validado >= (km_ruta + 2 - 0.05)
        divergencia = km_ruta > 0 and (km_ingenuo / km_ruta) > 3.0
        if al_tope and not divergencia and not (pct_dentro >= 95 and saltos == 0):
            aprobado = float(row['KM_APROBADO_ORIGINAL'])
            diff = round(km_validado - aprobado, 2)
            row['_km'] = diff
            grupo.append(row)

print(f"Total a aprobar: {len(grupo)}")
print(f"KM total: {sum(r['_km'] for r in grupo):,.2f}")

with open(OUT, 'w', encoding='utf-8', newline='') as f:
    for row in grupo:
        f.write(f"{row['ID_OBSERVACION']},{row['_km']:.2f}\n")

print(f"Escrito: {OUT}")
