"""
UPDATE quirurgico (sin borrar/reinsertar filas, sin tocar ID_SERVICIO) de
LONGITUD_IDA_REGISTRO / LONGITUD_VUELTA_REGISTRO / KM_COMERCIALES_APROBADO para
un dia especifico, usando la ficha tecnica HISTORICA vigente en esa fecha (segun
TR_EMPRESA_RUTA_LOG@DBL_ORCLATU, solo lectura), no la actual.

No toca SICM_KM_TRAZA_RECALC ni SICM_KM_OBSERVACION.

Uso: python update_ficha_historica_dia.py YYYY-MM-DD
"""
import oracledb, os, sys
from datetime import datetime, timedelta

fecha_str = sys.argv[1] if len(sys.argv) > 1 else '2026-07-04'
fecha = datetime.strptime(fecha_str, '%Y-%m-%d')
cutoff = fecha + timedelta(days=1) - timedelta(seconds=1)  # fin del dia

cs = os.environ['RECALC_CS_PROD']
parts = dict(p.split('=', 1) for p in cs.split(';') if '=' in p)
user = parts['User Id']; pwd = parts['Password']
dsn = cs[cs.index('Data Source=') + len('Data Source='):].split(';Pooling')[0]
con = oracledb.connect(user=user, password=pwd, dsn=dsn)
cur = con.cursor()

print(f"=== Ficha tecnica historica para {fecha_str} (cutoff <= {cutoff}) ===")

# 1) Rutas que aparecen ese dia
cur.execute('SELECT DISTINCT CODIGO_RUTA FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = :f', f=fecha)
rutas = [r[0] for r in cur.fetchall()]
print(f"Rutas con servicios ese dia: {len(rutas)}")

# 2) Ficha tecnica vigente en esa fecha, por ruta, desde el LOG (mas reciente <= cutoff)
rutas_str = ",".join(f"'{r}'" for r in rutas)
cur.execute(f'''
    SELECT CODIGO_RUTA, LONGITUD_IDA, LONGITUD_VUELTA, FECHA_LOG
    FROM (
        SELECT CODIGO_RUTA, LONGITUD_IDA, LONGITUD_VUELTA, FECHA_LOG,
               ROW_NUMBER() OVER (PARTITION BY CODIGO_RUTA ORDER BY FECHA_LOG DESC) rn
        FROM TR_EMPRESA_RUTA_LOG@DBL_ORCLATU
        WHERE CODIGO_RUTA IN ({rutas_str}) AND FECHA_LOG <= :cutoff
    )
    WHERE rn = 1
''', cutoff=cutoff)
ficha_log = {r[0]: (r[1], r[2], r[3]) for r in cur.fetchall()}
print(f"Rutas con ficha historica encontrada en el LOG: {len(ficha_log)}")

faltantes = [r for r in rutas if r not in ficha_log]
print(f"Rutas SIN entrada en el log <= cutoff (fallback a TR_EMPRESA_RUTA actual): {len(faltantes)}")
if faltantes:
    faltantes_str = ",".join(f"'{r}'" for r in faltantes)
    cur.execute(f"SELECT CODIGO_RUTA, LONGITUD_IDA, LONGITUD_VUELTA FROM TR_EMPRESA_RUTA@DBL_ORCLATU WHERE CODIGO_RUTA IN ({faltantes_str})")
    for cr, li, lv in cur.fetchall():
        ficha_log[cr] = (li, lv, None)
    aun_faltan = [r for r in faltantes if r not in ficha_log]
    if aun_faltan:
        print(f"ALERTA: rutas sin ficha en absoluto (ni log ni actual): {aun_faltan}")

# 3) UPDATE por ruta: LONGITUD_IDA_REGISTRO/VUELTA_REGISTRO + recalculo de KM_COMERCIALES_APROBADO
print("\n=== Aplicando UPDATE por ruta ===")
total = 0
for ruta, (lida, lvta, flog) in ficha_log.items():
    lida = float(lida) if lida is not None else 0.0
    lvta = float(lvta) if lvta is not None else 0.0
    cur.execute('''
        UPDATE SICM_KM_SERVICIO_RECALC
        SET LONGITUD_IDA_REGISTRO = :lida,
            LONGITUD_VUELTA_REGISTRO = :lvta,
            KM_COMERCIALES_APROBADO = CASE
                WHEN KM_COMERCIALES > (CASE SENTIDO WHEN 'I' THEN :lida2 WHEN 'V' THEN :lvta2 ELSE 0 END) + 2
                THEN ROUND((CASE SENTIDO WHEN 'I' THEN :lida3 WHEN 'V' THEN :lvta3 ELSE 0 END) + 2, 2)
                ELSE KM_COMERCIALES
            END
        WHERE CODIGO_RUTA = :ruta AND FECHA_SERVICIO = :f
    ''', lida=lida, lvta=lvta, lida2=lida, lvta2=lvta, lida3=lida, lvta3=lvta, ruta=ruta, f=fecha)
    total += cur.rowcount
con.commit()
print(f"Filas actualizadas: {total}")

# 4) Verificacion
cur.execute('''
    SELECT COUNT(*), COUNT(LONGITUD_IDA_REGISTRO), COUNT(KM_COMERCIALES_APROBADO)
    FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = :f
''', f=fecha)
print("Total filas / con ficha / con km aprobado:", cur.fetchone())

cur.close(); con.close()
