# PLAN DE TRABAJO — Proyecto WebSocket GPS (Ingesta y Validación de Tramas) y Recálculo de KM Comercial

**Proyecto:** Sistema de ingesta GPS en tiempo real (WebSocket) con validación de pertenencia vehículo↔empresa↔ruta y motor de recálculo de KM Comercial para el subsidio (ATU).
**Responsable técnico:** Equipo SIGT / Subsidio.
**Fecha de elaboración:** 2026-06-19.

---

## 1. Objetivo

### 1.1 Objetivo general
Garantizar que la información GPS que sustenta el cálculo del KM Comercial para el subsidio sea **íntegra, trazable y conforme al padrón autoritativo de la ATU**, mediante un servicio de ingesta en tiempo real (WebSocket) que valide y rechace tramas no conformes, y un motor batch de recálculo (`_recalc`) auditable.

### 1.2 Objetivos específicos
1. Validar en tiempo real cada trama GPS contra el padrón autoritativo: **IMEI registrado, placa, RUC/empresa, ruta y token**, además de **TUC vigente**.
2. **Rechazar** las tramas cuyo vehículo no corresponde a la empresa/ruta autorizada, evitando que contaminen la data de subsidio.
3. Recalcular el KM Comercial por viaje con reglas de negocio claras, manteniendo el **cuadre cabecera–detalle** y dejando **evidencia (motivo)** de cada trama no contabilizada.
4. **Dimensionar y conciliar** con proveedores/empresas las casuísticas de data no conforme detectadas en producción.

---

## 2. Alcance

### 2.1 Incluido
- Servicio WebSocket de ingesta GPS (.NET 8, Clean Architecture) con validación de pertenencia.
- Catálogo autoritativo enriquecido en Redis (HASH `cat:vehiculos_monitoreo`) y su refresco periódico.
- Motor batch `_recalc` de KM Comercial (idempotente por día) y vista de explotación `V_SICM_KM_SERVICIO_RECALC`.
- Herramienta `_dbtool` para análisis, dimensionamiento y reportes de conciliación.
- Reportes de dimensionamiento de no conformidad y mapa de conciliación por proveedor/empresa.

### 2.2 Excluido
- Modificación de la fuente de datos del padrón (TM_EMPRESA, TR_EMPRESA_RUTA, TM_VEHICULO, TUC) — responsabilidad del área de padrón/ATU.
- Corrección retroactiva de tramas históricas mal emitidas (decisión de negocio, no técnica).
- Plataformas de los proveedores GPS (su configuración interna IMEI→empresa→ruta).

---

## 3. Estrategia y enfoque
- **Arquitectura:** Clean Architecture (.NET 8) — capas Domain / Application / Infrastructure / Presentation.WebSocket.
- **Fuente de verdad:** padrón autoritativo de la ATU (empresa + ruta + vehículo + TUC vigente). La trama es dato autodeclarado; el padrón prevalece.
- **Despliegue por fases:** primero **modo Observar** (mide sin bloquear) y luego **modo Rechazo** (bloquea), para dar plazo de corrección y neutralizar reclamos.
- **Seguridad:** credenciales por variables de entorno; nunca en el repositorio.
- **Trazabilidad:** todo rechazo queda registrado con código y motivo; el recálculo conserva el cuadre y el motivo de descarte por trama.

---

## 4. Fases, actividades y entregables

| Fase | Actividades principales | Entregable | Estado |
|---|---|---|---|
| **F1. Análisis y diseño** | Levantamiento de casuísticas (token ajeno, ruta ajena, no padrón/TUC); definición de la consulta autoritativa (TM_*); diseño de validación y de catálogo enriquecido. | Documento de reglas y diseño técnico. | ✅ Completado |
| **F2. Desarrollo — Validación de pertenencia** | Implementación en `IngestTrackUseCase`; catálogo enriquecido en Redis (`PLACA\|RUC\|RUTAS`); worker de refresco; blindaje de transición; reutilización de código de error 19. | Servicio WebSocket con validación. | ✅ Completado |
| **F3. Pruebas en DEV** | Despliegue en DESARROLLO; verificación de rechazos en vivo; pruebas de no regresión (tramas legítimas siguen entrando). | Evidencia de pruebas en DEV. | ✅ Completado |
| **F4. Desarrollo — Motor `_recalc`** | Reglas de KM Comercial (buffer 1 km, salto de distancia, delay de registro, compactación); cuadre cabecera–detalle; bitácora con manejo de errores. | Motor batch + vista de explotación. | ✅ Completado |
| **F5. Carga y validación en PROD (`_recalc`)** | Corrida del rango 03→17 de junio; validación de cuadre (cabecera = detalle), KM y duplicados por día. | Data de subsidio validada 03→17. | ✅ Completado |
| **F6. Dimensionamiento del problema en PROD** | Medición de tramas no conformes (~2 %/día); clasificación por casuística; identificación de proveedores y empresas responsables. | Reportes de dimensionamiento y conciliación (CSV). | ✅ Completado |
| **F7. Despliegue en PROD — Modo Observar** | Build/publish; verificación del catálogo Redis en PROD; despliegue con la validación en **solo observar**; medición del impacto real. | WebSocket en PROD (observar) + métrica oficial. | 🔜 Pendiente |
| **F8. Conciliación con proveedores/empresas** | Envío de evidencia por proveedor y placa; plazo de corrección; seguimiento de la tendencia diaria. | Actas de conciliación. | 🔜 Pendiente |
| **F9. Despliegue en PROD — Modo Rechazo** | Cambio a **rechazo**; monitoreo de falsos positivos; ajuste de catálogo/padrón si aplica. | WebSocket en PROD (rechazo) operativo. | 🔜 Pendiente |
| **F10. Estabilización y cierre** | Monitoreo post-despliegue; documentación final; transferencia de conocimiento. | Informe de cierre + documentación. | 🔜 Pendiente |

---

## 5. Cronograma referencial (ajustar a fechas oficiales)

| Fase | Duración estimada | Hito |
|---|---|---|
| F1–F6 | (Completadas) | Base técnica y diagnóstico listos |
| F7 — Despliegue Observar PROD | 1 día (deploy) + 2–3 días (medición) | Métrica oficial de no conformidad |
| F8 — Conciliación | 2–3 semanas | Plazos de corrección comunicados |
| F9 — Despliegue Rechazo PROD | 1 día + monitoreo | Bloqueo activo en producción |
| F10 — Estabilización | 1–2 semanas | Cierre del proyecto |

> Nota: el despliegue del WebSocket a PROD se realiza en ventana de bajo tráfico; el `_recalc` corre por día (idempotente) y puede reprocesarse sin afectar el cuadre.

---

## 6. Entregables del proyecto
1. Servicio WebSocket de ingesta con validación de pertenencia (DEV ✅ / PROD 🔜).
2. Catálogo autoritativo enriquecido en Redis + worker de refresco.
3. Motor `_recalc` de KM Comercial con cuadre y trazabilidad; vista `V_SICM_KM_SERVICIO_RECALC`.
4. Reportes de dimensionamiento y conciliación (por proveedor, por empresa y por placa/día).
5. Documentación técnica y funcional (reglas de cálculo, plan de trabajo, manual de despliegue).

---

## 7. Recursos
- **Humanos:** desarrollador/arquitecto .NET, DBA/Oracle, analista de subsidio, contraparte de padrón ATU, contraparte de proveedores GPS.
- **Técnicos:** .NET 8, Oracle (PROD/DEV vía DB link al padrón), Redis, servidor de aplicaciones para el WebSocket.
- **Datos:** padrón autoritativo (TM_*), catálogo de monitoreo (SICM_*), transmisiones GPS.

---

## 8. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Padrón autoritativo incompleto/desactualizado | Falsos positivos: rechazo de tramas legítimas | Despliegue en **modo Observar** antes de rechazar; depuración previa del padrón con el área responsable |
| Reclamos de empresas por KM no reconocido | Conflicto/contractual | Política "el padrón manda"; comunicación previa + plazo; evidencia cuantificada por placa |
| Configuración errónea de proveedores GPS (IMEI→empresa→ruta) | Origen de la mayoría de no conformidades | Conciliación enfocada en pocos proveedores (ABEXA concentra la mayoría) con evidencia |
| Catálogo Redis en formato antiguo al desplegar | Validación inactiva o errónea | Blindaje de transición (flag de enriquecido); validar refresco del worker post-deploy |
| Carga/rendimiento del WebSocket | Latencia en ingesta | Validación contra catálogo en Redis (sin golpear Oracle por trama); reutilización de conexiones |

---

## 9. Indicadores de éxito
- **% de tramas no conformes** sobre el total diario (línea base ~2 %): reducción sostenida tras la conciliación.
- **Cuadre cabecera–detalle = 100 %** en el recálculo (0 descuadres).
- **Cero falsos positivos** confirmados sobre empresas/vehículos con padrón correcto.
- **Cobertura de conciliación**: % de tramas no conformes con responsable identificado y notificado.

---

## 10. Hallazgos relevantes (insumo de conciliación)
- ~**2 % del flujo diario** en producción no cumple pertenencia (estable, sistemático).
- Casuística dominante: **token ajeno** (el proveedor transmite el vehículo con la credencial de otra empresa/ruta).
- **Concentración por proveedor:** un solo proveedor (ABEXA) explica ~80 %; cuatro proveedores cubren ~94 %.
- La fuente del error es mayoritariamente la **configuración del proveedor**, no la voluntad de cada empresa de transporte.
