SELECT pt.partitioning_type, pkc.column_name, pkc.column_position
FROM USER_PART_TABLES pt
JOIN USER_PART_KEY_COLUMNS pkc ON pkc.name = pt.table_name
WHERE pt.table_name = 'SICM_VEHICULO_TRANSMISIONES'
;;
SELECT partition_name, high_value, partition_position
FROM USER_TAB_PARTITIONS
WHERE table_name = 'SICM_VEHICULO_TRANSMISIONES'
ORDER BY partition_position
