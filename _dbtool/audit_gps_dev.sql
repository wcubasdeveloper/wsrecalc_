SELECT segment_name AS TABLA, ROUND(SUM(bytes)/1024/1024,1) AS MB
FROM user_segments
WHERE segment_type IN ('TABLE','TABLE PARTITION')
GROUP BY segment_name
ORDER BY MB DESC
FETCH FIRST 25 ROWS ONLY
;;
SELECT table_name AS TABLA, num_rows, TO_CHAR(last_analyzed,'YYYY-MM-DD HH24:MI') AS ULT_ANALISIS
FROM user_tables
WHERE UPPER(table_name) LIKE '%TRANSM%'
   OR UPPER(table_name) LIKE '%TRACK%'
   OR UPPER(table_name) LIKE '%TRAMA%'
   OR UPPER(table_name) LIKE '%AUDIT%'
   OR UPPER(table_name) LIKE '%GPS%'
   OR UPPER(table_name) LIKE '%LOG%'
   OR UPPER(table_name) LIKE '%HIST%'
ORDER BY NVL(num_rows,0) DESC
