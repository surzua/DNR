# Resumen del proyecto DNR v0.3

**Última revisión:** 12 de diciembre de 2026

DNR es un radar de señales de **Chile y el mundo** que prepara oportunidades de productos digitales enfocadas en **adopción real en <15 segundos** y **doble impacto monetario** (ganar/reclamar/ahorrar/evitar pérdidas para el usuario final + vía honesta de monetización para el creador). Su función es ayudar a decidir qué explorar o construir; no desarrolla, despliega ni publica esos productos.

## Flujo implementado

1. Recolecta fuentes RSS de **Chile** (bolsillo, banca, beneficios estatales, Google News Chile temático, telecom y prensa curada) y **Globales** (Show HN, Hacker News, Product Hunt, TechCrunch AI, The Verge, GitHub Trending, Dev.to, Lobste.rs), junto con Google Trends (`CL` y `US`), calendario previsible activo (próximos 21 días), indicadores financieros vigentes (`mindicador.cl`) y Reddit OAuth2 opcional (desactivado por defecto).
2. Colapsa cobertura duplicada por `event_key` y balancea Chile + Global antes de evaluar, conservando procedencia, fechas y limitaciones de señal.
3. NVIDIA NIM (o Gemini como respaldo) devuelve un contrato estructurado completo (`JSON Schema`) con producto, mercado (`Chile` / `LatAm / Hispano` / `Global`), impacto monetario para el usuario, modelo de monetización del creador, circuito de difusión, evidencia y rúbrica ponderada de 1 a 5.
4. Los filtros deterministas validan anclaje por índice `[N]`, prohíben fuentes auto-referenciales de prensa, aplican deduplicación multi-día (7 días) y verifican URLs siguiendo hasta 2 redirecciones públicas seguras contra SSRF.
5. La disponibilidad HTTP se registra separada de la evidencia editorial. El historial y Telegram muestran la salud real de las fuentes ingeridas, el doble eje monetario, supuestos y verificaciones pendientes.

## Resultado de una oportunidad

Cada propuesta conserva:

- audiencia, necesidad, primera interacción y resultado;
- producto, formato de entrega y tecnologías opcionales;
- hechos reportados/contrastados, supuestos, hipótesis, afirmaciones críticas y fuentes;
- circuito de difusión concreto y alternativas pendientes o revisadas;
- alcance mínimo, límites, aprendizaje, dependencias y casos para comprobarla.

Los estados editoriales son `Pendiente de revisión`, `Respaldo parcial` y `Lista para construir`. `accessible` solo describe una URL que respondió a la comprobación técnica.

## Estado y límites

Las seis etapas del roadmap están implementadas y ejercitadas por pruebas deterministas, incluidos casos revisados de formatos diversos e incertidumbre. Esto no prueba viralidad ni sustituye la investigación editorial final. La selección, construcción y publicación siguen siendo decisiones manuales del creador.

Consulta [README.md](../README.md) para uso local, [SYSTEM_SPEC.md](SYSTEM_SPEC.md) para el contrato técnico y [STRATEGY_REVIEW.md](STRATEGY_REVIEW.md) para los criterios y límites del producto.
