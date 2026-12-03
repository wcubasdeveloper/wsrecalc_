"""Borra un dia de _RECALC en lotes cortos (para que ninguna llamada quede >1h sin trafico y la corte la red).
1) Trazas: DELETE por ID_SERVICIO con hint al indice, 500 servicios por lote, COMMIT por lote.
2) Verifica 0 trazas en el rango de IDs del dia.
3) Servicios: DELETE por PK, 5000 por lote, COMMIT por lote.
Despues el _recalc encuentra el dia sin servicios y salta su BorrarDia (que hace full scan por estadisticas viejas).
Uso: python borrar_dia_bloques.py 2026-10-21
"""
import os, sys, time, oracledb
dia = sys.argv[1]
def log(m): print(f"{time.strftime('%H:%M:%S')} {m}", flush=True)
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], expire_time=1,
                       dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor()
reintento = "--reintento" in sys.argv
def limpiar_huerfanas():
    cur.execute("SELECT MAX(ID_SERVICIO) FROM SICM_KM_SERVICIO_RECALC"); nmax = cur.fetchone()[0]
    nh = 0
    while True:
        cur.execute("""DELETE /*+ INDEX(t IDX_KM_TRZ_SERVICIO_R) */ FROM SICM_KM_TRAZA_RECALC t
                       WHERE t.ID_SERVICIO > :m AND ROWNUM <= 200000""", m=nmax)
        n = cur.rowcount; con.commit(); nh += n
        if n == 0: break
    log(f"trazas huerfanas sobre MAX {nmax} borradas: {nh:,}")
cur.execute("SELECT ID_SERVICIO FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = TO_DATE(:d,'YYYY-MM-DD') ORDER BY 1", d=dia)
ids = [r[0] for r in cur]
log(f"dia {dia}: {len(ids)} servicios" + (f" (ID {ids[0]}..{ids[-1]})" if ids else ""))
if not ids:
    log("nada que borrar")
    if reintento: limpiar_huerfanas()
    sys.exit(0)
cur.execute("SELECT MAX(ID_SERVICIO) FROM SICM_KM_SERVICIO_RECALC"); maxg = cur.fetchone()[0]
if ids[-1] >= maxg and not reintento:
    log(f"ABORTO: el dia contiene el MAX global ({maxg}); borrarlo bajaria el MAX y se reusarian IDs"); sys.exit(2)
if ids[-1] >= maxg: log("reintento: el dia tiene el MAX global (corrida anterior a medias); se borra y luego se limpian trazas huerfanas sobre el nuevo MAX")

total = 0; L = 500
for i in range(0, len(ids), L):
    lote = [(x,) for x in ids[i:i + L]]
    cur.executemany("DELETE /*+ INDEX(t IDX_KM_TRZ_SERVICIO_R) */ FROM SICM_KM_TRAZA_RECALC t WHERE t.ID_SERVICIO = :1", lote, arraydmlrowcounts=True)
    n = sum(cur.getarraydmlrowcounts()); con.commit(); total += n
    if (i // L) % 10 == 0 or i + L >= len(ids): log(f"trazas: lote {i // L + 1}/{-(-len(ids) // L)}  borradas acumuladas {total:,}")
log(f"trazas borradas: {total:,}")

cur.execute("""SELECT /*+ INDEX(t IDX_KM_TRZ_SERVICIO_R) */ COUNT(*) FROM SICM_KM_TRAZA_RECALC t
               WHERE t.ID_SERVICIO BETWEEN :a AND :b""", a=ids[0], b=ids[-1])
rest = cur.fetchone()[0]
if rest:
    cur.execute("SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE ID_SERVICIO BETWEEN :a AND :b AND FECHA_SERVICIO <> TO_DATE(:d,'YYYY-MM-DD')", a=ids[0], b=ids[-1], d=dia)
    otros = cur.fetchone()[0]
    log(f"quedan {rest:,} trazas en el rango (servicios de otros dias en el rango: {otros})")
    if otros == 0: log("ABORTO: quedan trazas del dia; no se borran servicios"); sys.exit(3)

L = 5000; ns = 0
for i in range(0, len(ids), L):
    cur.executemany("DELETE FROM SICM_KM_SERVICIO_RECALC WHERE ID_SERVICIO = :1", [(x,) for x in ids[i:i + L]], arraydmlrowcounts=True)
    ns += sum(cur.getarraydmlrowcounts()); con.commit()
log(f"servicios borrados: {ns:,}")
cur.execute("SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO = TO_DATE(:d,'YYYY-MM-DD')", d=dia)
log(f"servicios restantes del dia: {cur.fetchone()[0]}")
if reintento: limpiar_huerfanas()
log("-> OK")
