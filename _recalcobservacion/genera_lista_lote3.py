"""
Genera aprobar_lote3.csv: dentro de las riesgosas (AL_TOPE), solo las que tienen
>=90% de solapamiento con la ventana oficial (retransmiten el mismo viaje) y NO
tienen divergencia extrema -- el subgrupo "mas confiable" (893 en el analisis previo,
recalculado ahora con datos frescos).
"""
import csv

SRC = '_recalcobservacion/reporte_previo_lote3.txt'
OUT = '_recalcobservacion/aprobar_lote3.csv'

grupo = []
with open(SRC, encoding='latin-1') as f:
    r = csv.DictReader(f, delimiter='|')
    for row in r:
        if row['VEREDICTO_SUGERIDO'] != 'SUGIERE_APROBAR_AUMENTO':
            continue
        km_ruta = float(row['KM_RUTA_SENTIDO'])
        km_validado = float(row['KM_COMERCIALES_CSV_VALIDADO'])
        km_ingenuo = float(row['KM_CARGADO_CSV_ACTUAL_INGENUO'])
        al_tope = km_validado >= (km_ruta + 2 - 0.05)
        divergencia = km_ruta > 0 and (km_ingenuo / km_ruta) > 3.0
        pct_solap = float(row['PCT_SOLAPAMIENTO_CSV_VS_OFICIAL'])
        if al_tope and not divergencia and pct_solap >= 90:
            row['_km'] = float(row['KM_AJUSTADO_SUGERIDO'])
            grupo.append(row)

print(f"Total a aprobar: {len(grupo)}")
print(f"KM total: {sum(r['_km'] for r in grupo):,.2f}")

with open(OUT, 'w', encoding='utf-8', newline='') as f:
    for row in grupo:
        f.write(f"{row['ID_OBSERVACION']},{row['_km']:.2f}\n")

print(f"Escrito: {OUT}")
