# `_recalcrepodos` — segunda reposición del Periodo 1 (13-jun al 02-jul 2026)

> Complementa `docs/implementacionreposicion.md` (el módulo original, que repuso 03-12 jun 2026). Este documento solo cubre las diferencias.

## Qué es distinto frente a `_recalcreposicion`

1. **Rango de fechas del CSV**: 13-jun al 02-jul 2026 (en vez de 03-12 jun) — el resto del Periodo 1 que la primera reposición no cubrió.

2. **Nunca escribe en tablas oficiales.** El módulo original marcaba `FLAG_VIAJE_REPUESTO=1` en `SICM_KM_SERVICIO_RECALC` cuando la reposición superaba el KM oficial del día. Este módulo **no tiene ningún punto de escritura fuera de sus propias tablas** (`SICM_REPO2_CARGA/VIAJE/TRAZA`). El Periodo 1 es 100% solo lectura para este proceso.

3. **Nueva validación de fila: programación.** Además de formato / RUC / rango / padrón, cada fila debe tener `(PLACA, FECHA_SERVICIO)` con registro en `PLACAS_OPERATIVAS@DBL_ORCLATU` con `ESTADO='1'` (mismo criterio que usa `_recalc/Program.cs` para congelar `FLAG_PROGRAMADO`). Si no, la fila se rechaza con `SIN_PROGRAMACION` (no se calcula, solo se cuenta).

4. **Fuente de "KM oficial existente" y "tope histórico": `SICM_KM_SERVICIO_PRIMERO`, no `SICM_KM_SERVICIO_RECALC` ni la vista.** Se verificó que la tabla base `SICM_KM_SERVICIO_RECALC` ya diverge de la tabla congelada del Periodo 1 (más filas y más KM que `SICM_KM_SERVICIO_PRIMERO` para el mismo rango de fechas) — seguir usándola daría resultados incorrectos. Todas las consultas leen `SICM_KM_SERVICIO_PRIMERO WHERE NRO_COPIA = 1` (excluye los ~1,073 registros duplicados a propósito que reproducen el bug del Excel original enviado a las empresas).

5. **Tope histórico calculado sobre TODO el Periodo 1** (03-jun a 02-jul), no solo sobre 13-jun–02-jul como hacía el módulo original — ahora se puede usar el periodo completo porque ya está cerrado y congelado.

6. **Precedencia reemplazada por Caso 1 / Caso 2 con ventana horaria:**
   - **Caso 1** (placa+día sin ningún KM oficial en `SICM_KM_SERVICIO_PRIMERO`): se repone todo lo del CSV para ese día, topado al tope histórico completo — igual algoritmo de ranking por KM descendente que el módulo original (el viaje que cruza el tope entra completo, el resto queda `EXCEDE_TOPE_KM_DIA`).
   - **Caso 2** (placa+día con KM oficial > 0): se calcula `MAX(HORA_FIN)` de los viajes oficiales de ese día (el corte de ventana). Todo viaje del CSV que empieza **antes** de ese corte se descarta automáticamente con `FUERA_VENTANA_HORARIA` (aunque haya huecos entre viajes oficiales — se usa el fin del *último* viaje oficial, no se respetan huecos intermedios). Los viajes que empiezan **después** del corte entran al mismo algoritmo de ranking, pero contra un margen reducido: `margen = tope histórico − KM oficial ya existente ese día` (el tope cubre el total del día, oficial + repuesto, no solo lo nuevo).
   - Ya no existe la comparación "¿el total repuesto supera al oficial?" del módulo original (`NO_SUPERA_KM_OFICIAL`) — no hace falta, porque este módulo no necesita decidir si algo "supera" al oficial para marcar un flag; cada viaje que pasa la ventana y el tope simplemente queda `PENDIENTE` de revisión.

7. **Tablas nuevas** (`_dbtool/ddl_reposicion2.sql`): `SICM_REPO2_CARGA`, `SICM_REPO2_VIAJE`, `SICM_REPO2_TRAZA` — mismo esquema que las originales, más una columna nueva en `VIAJE`: `HORA_CORTE_VENTANA` (el corte usado ese día; `NULL` en Caso 1). Sin ningún `ALTER` a tablas oficiales.

## Todo lo demás es idéntico

Motor de cálculo (buffer 1km ruta oficial, buffer 500m desvíos autorizados, sin gate `DELAY_REGISTRO`, sin compactación de trazas, sentido por mayoría de las primeras 100 tramas), formato de CSV (11 columnas separadas por `|`), padrón (`TM_VEHICULO`+`TR_EMPRESA_RUTA`+`TM_TARJETA_CIRCULACION`), comandos CLI (`--modo cargar` / `--modo revisar`), variables de entorno (`RECALC_CS_PROD`/`RECALC_CS_DEV`, sin credenciales nuevas).

## Comandos

```bash
dotnet recalcrepodos.dll --modo cargar --csv csv_entrada/<archivo.csv> --ruc <ruc> --usuario <usuario_empresa> --env dev|prod

dotnet recalcrepodos.dll --modo revisar --id-carga <id> --usuario-revisor <usuario> \
    --decision APROBADO|APROBADO_PARCIAL|RECHAZADO \
    [--excluir-viajes id1,id2,id3 --motivo "texto de la anomalia"] \
    [--excluir-placas PLACA1,PLACA2 --motivo "texto"] \
    --env dev|prod
```

## Estado

- ⬜ DDL sin correr en DEV ni PROD — pendiente confirmación explícita.
- ⬜ Sin probar contra ningún CSV real todavía.
- Compila correctamente (`dotnet build`, 0 errores).
