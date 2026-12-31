# Dicho y Hecho — reglas del proyecto

Canal neutral de registro público sobre política argentina rumbo a las elecciones del 24/10/2027,
más un producto de datos (buscador y alertas sobre lo que cada político dijo y votó).
Formato estrella: "Dijo / Votó". Handles: YouTube `@dichoyhecho.argentina`, TikTok `@dichoyhecho.ar`, Instagram `dichoyhecho`.
Dominio: `dichoyhecho.ar`. Plan técnico completo: documento "Plan técnico: canal electoral 2027".

## Reglas no negociables

1. **Toda afirmación tiene fuente.** Nada se escribe en `claims`, `stories` ni en pantalla sin un
   `source_id`, acta, serie oficial o expediente. Si no hay documento, no hay afirmación.
2. **Video solo de fuentes oficiales públicas** (`usage_rights = 'publico_oficial'`). Los medios
   (`rss_titular`) son solo señal: nunca se descarga ni se usa su material.
3. **Estado judicial literal.** Solo los valores de `legal_cases.status`, con documento y fecha.
4. **Nunca contenido sintético de políticos** (ni voz ni imagen). La única voz sintética es la
   narración propia, y toda publicación lleva `containsSyntheticMedia: true`.
5. **Verificación humana obligatoria.** Ninguna story pasa a `verificado` o `publicado` sin
   `verified_at` (lo exige un CHECK en la base). Las marcadas `sensitive` tienen doble revisión.
6. **Simetría.** Mismos formatos, duraciones y reglas para todos los espacios políticos.
7. **Topes de gasto que abortan.** Toda llamada paga pasa por `budget.guard()`. Si falta la
   variable de tope, el proceso no arranca. Nunca avisar y seguir.
8. **Sin texto hardcodeado** en componentes Remotion: todo por props o `i18n.json`.
9. **Guiones de plantilla sobre datos, en Shorts y en largos** (los largos, desde el 30/12/2026: antes los escribía una
   persona). Qué establece cada ley lo carga una persona, con su fuente. Ninguno se publica sin verificación humana (regla 5).
10. **Repo público: cero secretos.** Credenciales solo en `.env` del VPS (ver `.env.example`).
11. **La confianza de la IA no es verificación.** `ai_confidence` solo ordena la cola de revisión.
    Una afirmación o enlace es `verificado` únicamente con `verified_by` y `verified_at` (CHECK en la base).
12. **Clasificar cada enunciado** (`statement_kind`): cita textual, paráfrasis, dato, inferencia u opinión.
    Inferencias y opiniones nunca se presentan como hechos.
13. **Separación editorial / comercial.** Clientes, demos, preventas y contratos viven en Counter
    (counter.com), nunca en esta base. Ningún cliente modifica registros ni condiciona coberturas.
14. **Voz clonada transparente.** Toda descripción y la página "Acerca de" dicen que la narración usa
    una versión clonada de la voz del creador. Nunca se recrean declaraciones de terceros.
15. **Ninguna dependencia crítica de equipos personales.** La notebook con GPU no está en el camino de
    producción; el respaldo de transcripción es una API con tope de gasto.

16. **Origen de los datos de votación.** La HCDN rechaza pedidos automáticos (403, 19/12/2026): no se evade.
    La ingesta diaria viene de ArgentinaDatos (`data_origin = 'argentinadatos'`) y nunca pisa el CSV oficial.
    Un acta solo va a pantalla con su CSV oficial cargado (`votes.official_verified_at`; trigger en `stories`).

## Alcance del MVP (desde el análisis del 3/12/2026)

- Cobertura inicial: **solo Cámara de Diputados** de la Nación. Senado, provincias y organismos se suman
  cuando el flujo ingesta → verificación → publicación sea estable.
- Cadencia inicial: **1 Short diario**, 1 largo semanal, 1 newsletter semanal. Se aumenta solo con
  costo por pieza y horas humanas medidos (`stories.human_minutes`, `stories.cost_usd`).
- Líneas editoriales (`editorial_line`) y peso inicial: dijo_voto 30 %, dato_detras 25 %,
  que_se_decidio 20 %, datos_no_cuentan 15 %, seguimiento 10 %.
- Cada pieza responde una pregunta concreta (`stories.question`) y enlaza su evidencia (`story_evidence`).
- Regla de avance: no se pasa de etapa por calendario, sino por criterios de calidad, operación y demanda.

## Línea editorial "Dijo / Votó" (desde el 9/12/2026)

- El gancho es el **contraste entre dos documentos oficiales** sobre la misma persona: dijo/votó, dijo/no votó
  (ausente), votó/votó en años distintos, cambio de bloque y cambio de voto, acta/recinto. Narrar un resultado no es
  un video de la serie: si todos votaron lo que dijeron, se busca otro tema.
- Hechos sin calificativos ("contradicción", "hipócrita", "mintió" no se usan). El argumento de la persona va en el
  video; no se especulan motivos; se muestra el historial completo del tema.
- Resultados siempre desde el **acta electrónica** (votaciones.hcdn.gob.ar). Las citas se muestran como texto.
- Guion → audios de ElevenLabs (uno por bloque) → recién después el render.
- Gancho: el contraste (cita + voto) en el segundo 0, sin frase introductoria. Un número grande en lugar de muchas
  tarjetas. Citas de 3 s como máximo; preferir el clip oficial de la HCDN del diputado diciendo la frase.
- Publicación: un Short cada 24 h, nunca dos juntos. Un formato nuevo se prueba con un caso nuevo, no resubiendo.
- Detalle: documentos "linea-editorial-dijo-voto" y "aprendizajes-metricas" del proyecto.

## Videos largos (desde el 30/12/2026)

- Un tema (`long_topics`) compara dos votaciones de años distintos. De cada tema salen **un largo y sus 3 Shorts**
  (`stories.parent_id`): una persona que cambió en cada sentido y el dato.
- Son dos leyes distintas y el video lo dice siempre: un voto distinto no se presenta como un cambio de opinión.
- Calendario: largo el martes 19:00; Shorts los días +1, +3 y +5 a las 13:30. Se aprueban juntos, y los Shorts se
  suben después del largo para llevar su enlace.

- Un par de actas puede tener guion escrito a mano en `apps/worker/app/stories/guiones/<acta_a>-<acta_b>.json`: reemplaza los
  bloques de la plantilla; Shorts, calendario y verificación siguen igual.

## Miniaturas

- Todo video lleva miniatura propia: 9:16 en Shorts (`ShortCover`), 16:9 en largos (`LongThumb`). La sube el job
  `yt_thumbnail` 10 minutos después de publicar, cuando YouTube terminó de procesar. El estado se ve en cada tarjeta.

## Stack

- Orquestación: n8n (instancia existente), llama a los servicios por webhooks HTTPS con token.
- `apps/worker`: Python 3.12, FastAPI + asyncpg. Ingesta, transcripción (faster-whisper), NLP (Claude
  Haiku 5.5 / Sonnet 5.5), cola en Postgres (`jobs` + `FOR UPDATE SKIP LOCKED`).
- `apps/render`: Node 22 + Remotion + FFmpeg. `apps/publisher`: Node (YouTube, TikTok, Meta).
- `apps/admin`: Next.js en Vercel (cola de aprobación y verificación).
- Base: Neon Postgres 17 + pgvector, proyecto `dichoyhecho` (sa-east-1). Migraciones: `dbmate`, SQL plano
  en `db/migrations`. Rama `main` = producción; usar una rama `dev` para pruebas.
- Media: Cloudflare R2. Voz: ElevenLabs (PVC propia).

## Convenciones

- Python: ruff + pytest. Node: TypeScript estricto + vitest.
- Dependencias Python: se declaran en `pyproject.toml` y se fijan con hashes en `requirements.txt` /
  `requirements-dev.txt`. Tras cambiar dependencias, regenerar con
  `uv pip compile pyproject.toml [--extra dev] --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes`.
  Se instalan siempre con `--require-hashes --only-binary :all:`.
- GitHub Actions: cada `uses:` fijado a un SHA de commit, con la versión en comentario; `permissions` mínimos.
- Commits pequeños, un sprint por rama (`sprint-N-tema`), PR a `main`.
- Cuota de YouTube: vigilar canales con `playlistItems.list` (1 unidad), nunca `search.list` (100).
