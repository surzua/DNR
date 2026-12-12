# DNR v0.3 — Especificación del sistema

## Propósito

DNR convierte señales públicas de **Chile y el mundo** en propuestas de productos digitales enfocadas en **adopción real en <15 segundos** y **doble impacto monetario** (ganar/reclamar/ahorrar/evitar pérdidas para el usuario final + vía limpia de monetización para el creador). No crea repositorios de productos, no los despliega, no publica campañas ni mide su rendimiento.

El resultado es una oportunidad trazable: producto, mercado (`Chile`, `LatAm / Hispano`, `Global`), impacto monetario, evidencia, circuito de difusión y brief accionable. La elección editorial final sigue siendo humana.

## Flujo técnico

1. `src/ingestion/` recolecta fuentes RSS de Chile (bolsillo, finanzas personales, beneficios estatales, Google News Chile temático, telecom y prensa curada) y Globales (Show HN, Hacker News, Product Hunt, TechCrunch AI, The Verge, GitHub Trending, Dev.to, Lobste.rs), Google Trends (`CL` y `US`), calendario previsible activo (ventana de 21 días), indicadores financieros vigentes (`mindicador.cl`) y Reddit OAuth2 opcional (`reddit.enabled=false` por defecto).
2. Cada `NewsArticle` conserva fuente, región (`Chile` / `Global`), fecha de publicación/evento, primera detección, actualización si existe, tipo y límites de señal. `select_signals_for_evaluation()` colapsa duplicados del mismo `event_key` y balancea fuentes antes de llamar al LLM.
3. `src/analysis/prompt_templates.py` aplica la Regla Anti-Espectador Pasivo, el Test de Adopción de 15 segundos y el Doble Motor Monetario, entregando el contexto financiero del día y las señales delimitadas como contenido no confiable.
4. `src/analysis/opportunity_eval.py` solicita un `JSON Schema` completo (compatible con NVIDIA NIM y Gemini), ancla el detonante mediante `trigger_article_index`, descarta fuentes auto-referenciales de prensa, aplica deduplicación multi-día (7 días) y ordena mediante la rúbrica ponderada `OpportunityAssessment`.
5. `src/analysis/source_verification.py` ejecuta comprobaciones HTTP acotadas siguiendo hasta 2 redirecciones públicas validadas contra SSRF (`allow_redirects=False` por salto). Sus resultados son técnicos, no editoriales.
6. `src/storage/history_manager.py` persiste oportunidades y descartes de forma atómica y compatible con registros antiguos.
7. `src/notifiers/telegram_bot.py` entrega un resumen privado con la salud real de fuentes, impacto monetario y brief, escapado para HTML y con fallback de texto plano.

## Contrato principal

`Opportunity` separa los siguientes conceptos:

- `product_type`, `suggested_deliverable` y `implementation_options`: qué es, cómo se entrega y con qué podría construirse.
- `reported_facts`, `corroborated_facts`, `assumptions`, `hypotheses_to_test` y `critical_claims`: niveles de certeza distintos.
- `evidence_status`: `Pendiente de revisión`, `Respaldo parcial` o `Lista para construir`. Los valores históricos se aceptan para lectura, pero no se generan desde una comprobación HTTP.
- `share_with`, `share_purpose`, `share_mechanism` y `shareable_artifact`: circuito concreto de difusión.
- `scope_class`, `minimum_version`, `explicit_limits`, `learning_skill`, dificultades separadas y `validation_cases`: brief para construir y aprender.

`DataSource` admite datos, reglas/reglamentos, documentación, mecánicas reproducibles y fuentes editoriales. `verification_status="accessible"` significa únicamente que la URL respondió con contenido admisible; `editorial_status` y sus respaldos se completan tras revisión humana.

## Configuración

`config/sources.yaml` define fuentes, límites y `pipeline`:

- `verify_source_urls`: activa el registro de disponibilidad HTTP.
- `require_accessible_source`: gate opcional, desactivado por defecto. Si se usa, exige acceso técnico pero no prueba evidencia editorial.
- `trends.enabled`: activa el RSS público de Trends para Chile. Fallos parciales solo generan warning.
- `scheduled_events`: eventos previsibles con título, fecha ISO y fuente.

## Garantías y límites

- Como máximo se proponen tres oportunidades por corrida; también puede haber ninguna.
- El detonante de una propuesta debe coincidir exactamente con una señal ingerida.
- No se siguen redirecciones ni se permiten hosts privados al comprobar fuentes.
- Un acceso bloqueado es incertidumbre, no falsedad. Una afirmación contradicha no se promueve como oportunidad lista para construir.
- Las pruebas automatizadas cubren contrato, persistencia, seguridad, notificación, ingesta y casos de revisión. No demuestran calidad editorial ni viralidad real.
