SELECT column_name, data_type, data_length, data_precision, data_scale, nullable, data_default
FROM user_tab_columns WHERE table_name = 'SICM_KM_SERVICIO_RECALC' AND column_name LIKE 'FLAG%'
;;
SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC
;;
SELECT COUNT(*) FROM SICM_KM_SERVICIO_RECALC WHERE FECHA_SERVICIO BETWEEN TO_DATE('2026-06-13','YYYY-MM-DD') AND TO_DATE('2026-07-02','YYYY-MM-DD')
