"""
Lee _recalc/EXCEL_OBSERVADO/Consolidado_Primer_Periodo.xlsx (hoja "Consolidado",
~975k filas) y agrega 2 pestanas nuevas al mismo archivo:
  - "Resumen por Empresa": EMPRESA | KM.SUBSIDIO | KM AJUSTE | CANT VIAJES
  - "Duplicados por Empresa": empresas con viajes duplicados (filas identicas
    salvo ITEM/Source.Name), cuantos viajes distintos tienen duplicado y cuantas
    filas de mas (extra) representan.

Copia la hoja original tal cual (streaming, para no cargar todo en memoria dos
veces) y agrega las 2 pestanas de resumen al final.
"""
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import Font
from collections import defaultdict

SRC = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\Consolidado_Primer_Periodo.xlsx'

print("Abriendo origen (read_only)...")
wb_src = openpyxl.load_workbook(SRC, read_only=True, data_only=True)
ws_src = wb_src['Consolidado']

wb_out = Workbook(write_only=True)
ws_out = wb_out.create_sheet('Consolidado')

# Agregados
empresa_km_subsidio = defaultdict(float)
empresa_km_ajuste = defaultdict(float)
empresa_viajes = defaultdict(int)
ruc_a_nombre = {}

dup_counts = defaultdict(int)
dup_empresa = {}
dup_ruc = {}

print("Procesando filas (copiando + agregando)...")
n = 0
header = None
for row in ws_src.iter_rows(values_only=True):
    if header is None:
        header = row
        ws_out.append(row)
        continue
    ws_out.append(row)
    n += 1

    ruc = row[4]
    empresa = row[5]
    if ruc is None:
        continue
    ruc = str(ruc).strip()
    if ruc not in ruc_a_nombre and empresa:
        ruc_a_nombre[ruc] = str(empresa).strip()

    km_subsidio = row[17]
    km_ajuste = row[18]
    empresa_km_subsidio[ruc] += float(km_subsidio) if km_subsidio is not None else 0.0
    empresa_km_ajuste[ruc] += float(km_ajuste) if km_ajuste is not None else 0.0
    empresa_viajes[ruc] += 1

    # Clave de duplicado: mismo viaje reportado mas de una vez (ignora ITEM/Source.Name)
    placa, ruta, sentido, f_ini, h_ini, f_fin, h_fin = row[2], row[6], row[7], row[8], row[9], row[10], row[11]
    key = (placa, ruta, sentido, f_ini, h_ini, f_fin, h_fin, km_subsidio)
    dup_counts[key] += 1
    dup_empresa[key] = empresa
    dup_ruc[key] = ruc

    if n % 100000 == 0:
        print(f"  {n} filas procesadas...")

print(f"Total filas procesadas: {n}")
wb_src.close()

# ---- Hoja: Resumen por Empresa ----
ws_res = wb_out.create_sheet('Resumen por Empresa')
headers = ['RUC', 'EMPRESA', 'KM.SUBSIDIO', 'KM AJUSTE', 'CANT VIAJES']
ws_res.append(headers)
filas_resumen = []
for ruc in empresa_viajes:
    filas_resumen.append((
        ruc, ruc_a_nombre.get(ruc, ''),
        round(empresa_km_subsidio[ruc], 2), round(empresa_km_ajuste[ruc], 2), empresa_viajes[ruc]
    ))
filas_resumen.sort(key=lambda r: r[1] or '')
for f in filas_resumen:
    ws_res.append(list(f))

# ---- Hoja: Duplicados por Empresa ----
dup_por_empresa = defaultdict(lambda: {'viajes_duplicados': 0, 'filas_extra': 0, 'km_extra': 0.0})
for key, cnt in dup_counts.items():
    if cnt > 1:
        ruc = dup_ruc[key]
        km_subsidio = key[7]
        extra = cnt - 1
        dup_por_empresa[ruc]['viajes_duplicados'] += 1
        dup_por_empresa[ruc]['filas_extra'] += extra
        dup_por_empresa[ruc]['km_extra'] += (float(km_subsidio) if km_subsidio is not None else 0.0) * extra

ws_dup = wb_out.create_sheet('Duplicados por Empresa')
ws_dup.append(['RUC', 'EMPRESA', 'VIAJES DISTINTOS DUPLICADOS', 'FILAS EXTRA (duplicadas)', 'KM DE MAS (por duplicado)'])
filas_dup = []
for ruc, d in dup_por_empresa.items():
    filas_dup.append((ruc, ruc_a_nombre.get(ruc, ''), d['viajes_duplicados'], d['filas_extra'], round(d['km_extra'], 2)))
filas_dup.sort(key=lambda r: r[3], reverse=True)
for f in filas_dup:
    ws_dup.append(list(f))

total_filas_extra = sum(d['filas_extra'] for d in dup_por_empresa.values())
total_viajes_dup = sum(d['viajes_duplicados'] for d in dup_por_empresa.values())
print(f"\nEmpresas con duplicados: {len(dup_por_empresa)}")
print(f"Total viajes distintos duplicados: {total_viajes_dup}")
print(f"Total filas extra (duplicadas): {total_filas_extra}")

print("\nGuardando archivo (esto puede tardar unos minutos por el volumen)...")
wb_out.save(SRC)
print(f"Guardado en: {SRC}")
