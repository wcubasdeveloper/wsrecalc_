-- ============================================================================
-- CONSTRAINT DE UNICIDAD POR VIAJE
-- Garantiza un único servicio por (PLACA, TSINITIALTRIP) = un viaje.
-- Es la red de seguridad contra duplicados / data basura.
-- IMPORTANTE: ejecutar DESPUÉS de limpiar la data (00_wipe_data.sql); si hay
--   filas duplicadas previas, la creación de la constraint fallará.
-- ============================================================================
ALTER TABLE SICM_KM_SERVICIO
    ADD CONSTRAINT UQ_KM_SERVICIO_PLACA_TS UNIQUE (PLACA, TSINITIALTRIP);

-- Índice de apoyo para las consultas de reconciliación por servicio
CREATE INDEX IX_KM_TRAZA_SERVICIO ON SICM_KM_TRAZA (ID_SERVICIO);
