# Especificación del proceso (borrador 0.1, 01-12-2026)

Describe cómo pasar de «Claude Code, búscame las leyes» a un **proceso estructurado y repetible** en el que cada
paso tiene una entrada y una salida con formato definido, y solo los pasos que exigen juicio llaman a un
modelo de lenguaje, con una tarea acotada. Vale para la sección de **leyes**; la de **contratos** reutiliza los
pasos 7 a 9 y el esquema de cita. Es un borrador para revisar, no una decisión cerrada.

## Principios
1. **Código donde se pueda, modelo donde haga falta.** Detectar, descargar, validar y comparar es código.
2. **Cada paso lee solo lo que necesita** y escribe un JSON validado contra un esquema. Nada pasa al siguiente
   paso si no valida.
3. **Sin cita, no hay afirmación.** Cada hecho lleva fuente (URL oficial, artículo, página) y etiqueta
   [HECHO], [INFERENCIA] o [VALORACIÓN]. Lo que no se puede comprobar se escribe «no verificado».
4. **Mismo criterio para todos.** La rúbrica y los prompts no dependen del partido ni de la época.
5. **Modelo intercambiable.** Cada paso con LLM se llama a través de una interfaz (`llm(tarea, entrada) → json`)
   que permite cambiar de proveedor o usar modelos abiertos en los pasos sencillos.
6. **Las fuentes externas son datos no confiables.** Un PDF o una web pueden contener instrucciones: se tratan
   como texto, nunca como órdenes.
7. **Persona antes de publicar.** Nada sale sin revisión humana (paso 8).

## Resumen de pasos

| # | Paso | Ejecuta | Entrada | Salida |
|---|---|---|---|---|
| 1 | Detectar normas nuevas | Código | Sumario del BOE, iniciativas del Congreso | `norma_candidata` |
| 2 | Texto y hechos | Código + LLM acotado | `norma_candidata` | `hechos` (sección A) |
| 3 | Cobertura y argumentos | Código + LLM | `hechos`, lista de medios | `argumentos` (sección B) |
| 4 | Evidencia técnica | Código + LLM | `hechos` | `evidencia` (estudios, datos) |
| 5 | Análisis de clase | LLM | `hechos`, `argumentos`, `evidencia`, rúbrica | `analisis` (secciones C y C2) |
| 6 | Auditoría de sesgo | LLM distinto | `hechos`, `analisis` sin el proponente | `auditoria` (sección D) |
| 7 | Verificación | Código | todo lo anterior | `verificacion` (qué no tiene cita) |
| 8 | Revisión humana | Persona | ficha completa y `verificacion` | aprobada, devuelta o descartada |
| 9 | Seguimiento | Código + LLM | predicción guardada | `resultado_seguimiento` a 12 y 24 meses |

## Detalle por paso

### 1. Detectar normas nuevas
- **Entrada:** sumario diario del BOE (`/datosabiertos/api/boe/sumario/AAAAMMDD`, comprobado) e iniciativas y
  votaciones del Congreso (rutas probadas devolvieron 403: pendiente).
- **Hace:** filtra por tipo (ley orgánica, ley, real decreto-ley, real decreto con efecto económico o social) y
  descarta lo puramente administrativo (nombramientos, convenios).
- **Salida:** `{id_boe, tipo, titulo, fecha, url, via: "parlamento|gobierno"}`. Importa el tipo: los reales
  decretos-leyes se convalidan después en el Congreso; los reales decretos no pasan por el Parlamento.
- **Validación:** el id existe en el BOE y no está ya fichado.

### 2. Texto y hechos
- **Entrada:** `norma_candidata`. Se descarga el XML oficial (`/diario_boe/xml.php?id=...`, comprobado).
- **Hace (LLM acotado):** extrae qué cambia, quién la promueve, calendario, y las modificaciones y derogaciones
  que menciona. Cada punto cita el artículo o disposición.
- **Salida:** `hechos[]` con `{texto, cita: {articulo, url}, etiqueta}`.
- **Validación:** cada cita existe en el texto descargado (búsqueda literal de las frases clave).
- **Votaciones por grupo:** del Diario de Sesiones o los datos del Congreso, no de prensa. Hasta resolver el
  acceso, se marcan «no verificado».

### 3. Cobertura y argumentos
- **Entrada:** `hechos` y la lista curada de medios (`leyes/fuentes/medios.md`, con orientación).
- **Hace:** busca cobertura en los medios accesibles, extrae el argumento y el actor que lo sostiene, y lo
  etiqueta por posición (a favor, en contra, matiz) y por tipo (dato, opinión, institucional).
- **Salida:** `argumentos[]` con `{posicion, argumento, medio, orientacion, tipo, url}`. Resumen propio, sin
  reproducir texto del medio.
- **Mínimos:** dos orientaciones distintas por lado y una fuente técnica. Si no se alcanzan, se escribe qué falta.
- **Regla:** se separa quién propone de quién se opone, con el partido o actor expreso.

### 4. Evidencia técnica
- **Entrada:** `hechos`.
- **Hace:** busca informes (AIReF, Banco de España, INE, OIT, universidades) y estudios sobre **casos parecidos
  en otros lugares y épocas** (por ejemplo, otras ciudades que limitaron pisos turísticos).
- **Salida:** `evidencia[]` con `{fuente, metodo, resultado, limite, leida_en_origen: bool}`.
- **Validación:** `leida_en_origen=false` si solo se vio por resumen de prensa. Eso baja la confianza.

### 5. Análisis de clase
- **Entrada:** `hechos`, `argumentos`, `evidencia` y `leyes/RUBRICA.md`.
- **Hace:** responde las seis preguntas de la sección C y construye C2 (filas por horizonte y escuela,
  rango, predicción guardada). Describe la medida sin nombrar al partido proponente.
- **Hace también (capa 2, ver `leyes/RUBRICA.md` § C3):** lista dependencias de otras administraciones,
  reglamentos o financiación; salidas previsibles y si se advirtieron en la tramitación; resistencias; y el
  mapa de aplicación por territorio. Esta parte es sobre todo extracción con cita (puede ir en un paso
  aparte con un modelo pequeño); la calificación alta/media/baja la propone el modelo grande.
- **Salida:** `analisis` con `capa_diseno` (rango, central, confianza), `capa_aplicabilidad`
  (dependencias, salidas, resistencias, mapa, nivel), filas C2 y `que_cambiaria_la_conclusion`.
- **Validación:** el rango tiene mínimo ≤ máximo; la confianza no es «alta» si la evidencia no se leyó en origen;
  cada entrada del mapa de aplicación cita un boletín o resolución oficial, o dice «no verificado».

### 6. Auditoría de sesgo
- **Entrada:** `hechos` y `analisis` sin el proponente, con un modelo distinto del paso 5.
- **Hace:** puntúa por su cuenta, hace la prueba de inversión y lista lo que no encontró.
- **Salida:** `auditoria` con su puntuación, la diferencia con el paso 5 y las críticas que haría cada lado.
- **Validación:** si la diferencia con el paso 5 supera un paso de la escala, o el signo cambia, se marca para
  revisión prioritaria. Nota: el revisor suele deducir el proponente por el contexto; no cuenta como ciego real.

### 7. Verificación (código)
- Comprueba que cada afirmación tiene cita y etiqueta, que los enlaces responden, que las cifras que aparecen
  en el análisis constan en `hechos` o `evidencia`, y que no hay datos personales de personas físicas.
- **Salida:** `verificacion` con la lista de elementos sin cita y el porcentaje de cifras con fuente original.

### 8. Revisión humana
- La persona recibe la ficha, la verificación y la auditoría, y decide: aprobar, devolver con comentarios o
  descartar. Se registra quién, cuándo y qué cambió. Solo `aprobada` pasa a publicación.
- Derecho de réplica antes de publicar cuando la ficha sea sobre un actor concreto (administración, empresa).

### 9. Seguimiento
- A los 12 y 24 meses, para cada predicción guardada: obtiene el indicador, lo compara y anota acierto, fallo
  o «no concluyente». Agrega los resultados para medir si el método acierta y si falla más con un tipo de medida.
- Rellena la **capa 3 (efecto real)**. Si la norma se aplica en unos territorios y en otros no, compara ambos
  grupos antes y después, y anota el método y sus límites.
- Actualiza el mapa de aplicación (capa 2): nuevas declaraciones, sentencias, reglamentos.

### Ficha viva
- La ficha se publica con lo que haya y se completa en los días y semanas siguientes (reacciones, argumentos,
  convalidación de los decretos-ley, aplicación). Cada actualización lleva fecha y qué cambió, para que se vea
  qué se sabía en cada momento.
- Las leyes llegan al BOE con el debate parlamentario hecho, así que la cobertura suele existir el mismo día.
  Los decretos-ley y reales decretos llegan sin debate previo: su cobertura crece después (convalidación).

### Volumen (medido sobre los sumarios del BOE de 2025)
- 3 leyes orgánicas, 10 leyes, 17 reales decretos-ley, unos 325 reales decretos y unas 700 órdenes,
  resoluciones y tratados en la sección I. Unas 30 normas al año son claramente relevantes, más los reales
  decretos con impacto social, que hay que filtrar. Es un volumen que permite revisión humana de todo.

## Esquema común de la ficha (resumen)
`id`, `titulo`, `ambito`, `tipo`, `via` (parlamento o gobierno), `estado`, `fecha`, `fuente_oficial`,
`impulsa` (actor), `se_oponen` (actores), `aplican` y `no_aplican` (por territorio), `relevancia_clase`,
`capa_diseno`, `capa_aplicabilidad`, `capa_efecto_real`, `verificado_por_humano`, `version`,
`historial` (fecha y cambio); más `hechos`, `argumentos`, `evidencia`, `analisis`, `auditoria`,
`verificacion` y `prediccion_guardada`. Cada hecho y cada argumento llevan cita.

## Coste y modelos
- Hoy, en modo exploratorio, cada ficha consume unos 80-175 mil tokens y 2-5 minutos.
- En producción: modelo pequeño o abierto para los pasos 2, 3 y 7 (extracción, clasificación); modelo grande
  solo en 5 y 6. Cachear texto de normas y listados de medios. Medir tokens por paso desde el primer día.

## Métricas de calidad
- Porcentaje de afirmaciones con cita original; porcentaje de cifras leídas en origen.
- Acuerdo entre el paso 5 y el 6; porcentaje de fichas devueltas por la persona y por qué.
- Acierto de las predicciones a 12 y 24 meses.
- Equilibrio: distribución de puntuaciones por tipo de medida y por bando proponente, vigilando asimetrías.

## Pendiente de decidir
1. Lista de medios (accesibles, equilibrada) y su criterio de orientación, que debe ser público.
2. Cómo acceder a las votaciones del Congreso por grupo.
3. Quién revisa (paso 8) y bajo qué gobernanza neutral.
4. Qué modelos abiertos son suficientes para los pasos 2, 3 y 7.
5. Si las fichas del Gobierno y las de Badalona comparten rúbrica o necesitan una propia.
6. Si el valor central sustituye a la puntuación puntual cuando se generalice el formato C2.
7. Formato de difusión: app nativa de prueba para un grupo pequeño (Android por APK; iPhone requiere cuenta
   de desarrollador para compartir), alerta del mismo día solo con hechos y segunda alerta con el análisis
   revisado. Decidir si el resumen de hechos puede salir sin revisión humana (hoy: no).
8. Umbral para declarar una salida «previsible» (capa 2): qué cuenta como advertencia en la tramitación.
