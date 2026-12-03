SELECT table_name, num_rows, last_analyzed FROM user_tables WHERE table_name LIKE 'SICM_REPO%' ORDER BY table_name
;;
SELECT COUNT(*) AS n_cargas FROM SICM_REPO_CARGA
