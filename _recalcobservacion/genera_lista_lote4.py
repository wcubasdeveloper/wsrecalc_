"""
Genera aprobar_lote4.csv: dentro de AL_TOPE (todo el grupo, sin filtrar por solapamiento
esta vez), las que tienen traza limpia: >=95% de puntos dentro del corredor Y 0 saltos de
distancia. Excluye divergencia extrema. Fuente: reporte_589.txt (reciente, sin escrituras
de por medio).
"""
import csv

SRC = '_recalcobservacion/reporte_589.txt'
OUT = '_recalcobservacion/aprobar_lote4.csv'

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
        if al_tope and not divergencia and pct_dentro >= 95 and saltos == 0:
            row['_km'] = float(row['KM_AJUSTADO_SUGERIDO'])
            grupo.append(row)

print(f"Total a aprobar: {len(grupo)}")
print(f"KM total: {sum(r['_km'] for r in grupo):,.2f}")

with open(OUT, 'w', encoding='utf-8', newline='') as f:
    for row in grupo:
        f.write(f"{row['ID_OBSERVACION']},{row['_km']:.2f}\n")

print(f"Escrito: {OUT}")
