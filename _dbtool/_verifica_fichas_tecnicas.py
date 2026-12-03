"""
Verifica si las 7 empresas con diferencia de KM se explican por cambios en
LONGITUD_IDA/LONGITUD_VUELTA (TR_EMPRESA_RUTA) desde que se genero el Excel.
Para cada RUC afectado, compara el KM.AUTORIZADO (FICHA TECNICA) que aparece en
el Excel (por ruta+sentido) contra el valor ACTUAL en TR_EMPRESA_RUTA.
"""
import openpyxl
import oracledb
import os
from collections import defaultdict

RUCS_AFECTADOS = {
    '20457920050': 'LEVARO',
    '20451600096': 'NUEVA ESPERANZA',
    '20506010218': 'H2',
    '20122478930': 'LIMA CHOSICA',
    '20131250402': 'PESQUEROS',
    '20379038761': 'LOS LAURELES',
    '20143236197': 'SN JUAN BAUTISTA',
}

EXCEL_PATH = r'D:\WORKSPACE\GPS_CLAUDE\gps-ws-clean-architecture-full\_recalc\EXCEL_OBSERVADO\DATA PARA REVISION WILLIAM.xlsx'
wb = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
ws = wb['Hoja1']

# ficha_tecnica_excel[(ruta)] = set of distinct KM.AUTORIZADO values seen (deberia ser 1 por sentido, pero no tenemos sentido en el excel directo -- lo aproximamos)
ficha_excel = defaultdict(set)
for row in ws.iter_rows(min_row=2, values_only=True):
    if row is None:
        continue
    ruc, ruta, ficha = row[3], row[5], row[13]
    if ruc is None or str(ruc).strip() not in RUCS_AFECTADOS or ruta is None or ficha is None:
        continue
    ficha_excel[str(ruta).strip()].add(round(float(ficha), 2))

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print(f"{'Ruta':6s} {'Ficha Excel (13-jul)':>22s} {'Ficha ACTUAL (IDA/VUELTA)':>28s}")
for ruta, valores in sorted(ficha_excel.items()):
    cur.execute("SELECT LONGITUD_IDA, LONGITUD_VUELTA FROM TR_EMPRESA_RUTA@DBL_ORCLATU WHERE CODIGO_RUTA = :r", r=ruta)
    row = cur.fetchone()
    actual = f"{row[0]}/{row[1]}" if row else "N/A"
    print(f"{ruta:6s} {str(sorted(valores)):>22s} {actual:>28s}")

cur.close(); con.close()
