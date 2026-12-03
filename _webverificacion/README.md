# Verificación de Observaciones — en vivo

Herramienta web para verificar con el operador presente, cuando venga a reclamar por un rechazo,
por qué se calculó (o no) un ajuste de kilometraje. Usa el mismo motor de reglas que `_recalc` /
`_recalcobservacion` (buffer 1km al corredor oficial + desvíos autorizados 500m, `SALTO_DISTANCIA`,
`VELOCIDAD_CERO`, `REENTRADA`, y comparación por ventana de tiempo para distinguir una re-transmisión
de un complemento de tramo faltante).

**Solo lectura sobre las tablas oficiales.** No modifica `SICM_KM_OBSERVACION` ni ninguna otra tabla —
solo lee y calcula al vuelo. El CSV que se sube "en vivo" durante la reunión NO se guarda en la base,
solo se usa para el cálculo de esa sesión.

## Cómo correrlo

```
cd _webverificacion
$env:RECALC_CS_PROD = "<connection string de PROD>"
$env:RECALC_CS_DEV  = "<connection string de DEV>"
$env:WEBVERIF_DEFAULT_ENV = "prod"   # o "dev"
$env:ASPNETCORE_URLS = "http://0.0.0.0:5000"
dotnet run -c Release
```

Por defecto (sin fijar `ASPNETCORE_URLS`) ASP.NET Core levanta en `http://localhost:5000`, que solo
escucha en loopback (127.0.0.1) y **no es accesible desde otra IP de la red**, aunque el firewall esté
abierto. Para que sea accesible desde otras máquinas hay que bindear explícitamente a todas las
interfaces con `0.0.0.0` (o `*`) como en el ejemplo de arriba. Se puede cambiar el puerto ajustando el
`:5000` de esa misma variable, por ejemplo `$env:ASPNETCORE_URLS = "http://0.0.0.0:5299"`.

Abrir esa URL en el navegador. Desde la esquina superior derecha se puede cambiar el ambiente (DEV/PROD)
sin reiniciar el servidor.

## Flujo de uso

1. **Buscar por placa** — muestra todas sus observaciones (aprobadas, pendientes, rechazadas).
2. **Seleccionar una observación** — abre el mapa con: la ruta autorizada (azul), los desvíos vigentes
   ese día (morado), la traza oficial (verde = contabilizado, gris = descartado, con el motivo al hacer clic),
   y el CSV que ya esté cargado en el sistema para esa observación, si lo hay.
3. **Subir un CSV nuevo** (si el operador trae uno adicional, o para volver a probar) — formato:
   ```
   LATITUD,LONGITUD,TIMESTAMP,VELOCIDAD
   -12.045612,-77.031233,2026-06-20 19:31:05,12.4
   ```
   Encabezado opcional, separador coma/punto y coma/pipe. Se puede usar `;` o `|` también.
4. El panel de resultado muestra: método usado (re-transmisión vs. complemento), % de solapamiento con
   la ventana oficial, KM crudo vs. validado, % de puntos dentro del corredor/desvío, cantidad de saltos
   de distancia, y el **KM de ajuste sugerido** con el veredicto (aprobar / sin sustento).

## Notas técnicas

- La geometría de la ruta y los desvíos se cachean en memoria por proceso (no se re-consultan en cada
  request) para que la navegación entre observaciones de una misma ruta sea instantánea.
- La traza oficial se consulta filtrando por `ID_SERVICIO` (no escanea `SICM_KM_TRAZA_RECALC` completa).
- El formato de CSV (columnas `LATITUD,LONGITUD,TIMESTAMP,VELOCIDAD`) es una definición propia de esta
  herramienta -- no existe en este repositorio un endpoint de carga oficial para comparar (la carga real
  de `SICM_KM_TRAZA_CORREGIDA` ocurre en el portal `soluciones.atu.gob.pe`, que es una aplicación aparte
  no incluida en este repo). Si el formato real de esa plataforma difiere, ajustar el parseo en
  `Program.cs`, endpoint `POST /api/observacion/{id}/verificar-csv`.
