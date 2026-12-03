"""Indices sobre columnas IMEI y tamano de cada tabla (MB). Solo SELECT."""
import os, oracledb
con = oracledb.connect(user="SISSUBSIDIO", password=os.environ["ORA_PWD"], dsn=oracledb.makedsn("172.18.0.156", 1521, sid="ORCL"))
cur = con.cursor()
cur.execute("""SELECT c.table_name, c.column_name,
       (SELECT ROUND(SUM(bytes)/1048576) FROM user_segments s WHERE s.segment_name=c.table_name) MB,
       (SELECT LISTAGG(ic.index_name||'#'||ic.column_position||'#'||i.partitioned, ' ') WITHIN GROUP (ORDER BY ic.index_name)
          FROM user_ind_columns ic JOIN user_indexes i ON i.index_name=ic.index_name
         WHERE ic.table_name=c.table_name AND ic.column_name=c.column_name) IDX
  FROM user_tab_columns c JOIN user_tables t ON t.table_name=c.table_name
 WHERE c.column_name IN ('IMEI','IMEI_GPS','SIMEI') ORDER BY 3 DESC NULLS LAST""")
for r in cur: print(r)
