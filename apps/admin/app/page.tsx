import {
  approvePublish, discardStory, generateStory, rerender, retryStep, saveStory, uploadActa, uploadPortrait, uploadThumbnails, verifyStory,
} from "./actions";
import { scheduled, STORY_STATUSES, storyCounts, storyList, type StoryRow, type StoryStatus } from "@/lib/stories";
import {
  currentStep, estimatedSeconds, packageDates, packageProblems, portraitsOf, storyProblems, toLocalInput, type Progress,
} from "@/lib/story-format";
import { portraitStatus } from "@/lib/worker";
import { actaUrl, pendingActas } from "@/lib/actas";
import {
  acceptQuote, addMember, addQuote, assignSpeaker, confirmProposal, discardQuote, markNotDeputy,
  rejectProposal, removeQuote, reviewCase,
} from "./actions";
import {
  CASE_KINDS, CASE_STATUSES, caseCounts, caseList, missingActas, sameBillProblem, type CaseKind, type CaseStatus,
} from "@/lib/cases";
import { MAX_QUOTE } from "@/lib/quotes";
import { lastSnapshot, shortMetrics } from "@/lib/metrics";
import {
  analyticsPartial, interactionsPer1000, median, miles, pct, per1000, seconds, vsMedian, type MetricRow,
} from "@/lib/metrics-format";
import {
  longCounts, longPackages, longTopics, type LongTopic, type LongView, viewOf,
} from "@/lib/longs";
import {
  addTopic, approvePackage, discardTopic, findTopics, generateLong, movePackage, restoreTopic, saveTopic,
} from "./long-actions";
import { topicBySlug } from "@/lib/topics";
import { listedSurnameKey, speakerSurnameKey } from "@/lib/names";
import {
  counts, members, PERIOD, pendingGroups, proposedGroups, quoteProposals, quotes, roster,
  speakersForQuotes,
} from "@/lib/queries";

export const dynamic = "force-dynamic";

/** "p144-r09" → "reunión 9" (cómo figura en el índice de la Cámara). */
function reunion(externalId: string): string {
  const m = externalId.match(/-r(\d+)$/);
  return m ? `reunión ${Number(m[1])}` : externalId;
}

type Props = {
  searchParams: Promise<{
    tab?: string; period?: string; error?: string; ok?: string; topic?: string; status?: string; kind?: string;
  }>;
};

export default async function Page({ searchParams }: Props) {
  const params = await searchParams;
  const period = PERIOD.test(params.period ?? "") ? params.period! : "p144";
  const tabs = ["propuestos", "nomina", "citas", "casos", "shorts", "largos", "actas", "metricas"] as const;
  const tab = tabs.find((t) => t === params.tab) ?? "pendientes";
  const c = await counts(period);
  const total = Object.values(c).reduce((a, b) => a + b, 0);

  return (
    <main>
      <header>
        <h1>Revisión de oradores · {period}</h1>
        <p className="stats">
          {total} intervenciones · <b>{c.verificado ?? 0}</b> verificadas ·{" "}
          {c.propuesto ?? 0} propuestas · {c.pendiente ?? 0} pendientes ·{" "}
          {c.no_aplica ?? 0} no aplica
        </p>
        <nav>
          <a className={tab === "pendientes" ? "on" : ""} href={`/?tab=pendientes&period=${period}`}>
            Pendientes ({c.pendiente ?? 0})
          </a>
          <a className={tab === "propuestos" ? "on" : ""} href={`/?tab=propuestos&period=${period}`}>
            Propuestos ({c.propuesto ?? 0})
          </a>
          <a className={tab === "nomina" ? "on" : ""} href={`/?tab=nomina&period=${period}`}>
            Agregar a la nómina
          </a>
          <a className={tab === "citas" ? "on" : ""} href="/?tab=citas">
            Citas
          </a>
          <a className={tab === "casos" ? "on" : ""} href="/?tab=casos">
            Casos
          </a>
          <a className={tab === "shorts" ? "on" : ""} href="/?tab=shorts">
            Shorts
          </a>
          <a className={tab === "largos" ? "on" : ""} href="/?tab=largos">
            Videos largos
          </a>
          <a className={tab === "actas" ? "on" : ""} href="/?tab=actas">
            Actas
          </a>
          <a className={tab === "metricas" ? "on" : ""} href="/?tab=metricas">
            Métricas
          </a>
        </nav>
        <p className="rule">
          Un vínculo automático es una propuesta. Solo pasa a verificado cuando alguien lo confirma acá.
        </p>
      </header>
      {tab === "pendientes" && <Pending period={period} />}
      {tab === "propuestos" && <Proposed period={period} />}
      {params.error && (
        <p className="alert error">
          {params.error}
          {tab !== "actas" && params.error.includes("Actas sin CSV oficial") && (
            <> <a href="/?tab=actas">Subí los CSV en la pestaña Actas.</a></>
          )}
        </p>
      )}
      {params.ok && (
        <p className="alert ok">{tab === "shorts" || tab === "largos" || tab === "actas" ? params.ok : `Agregado a la nómina: ${params.ok}`}</p>
      )}
      {tab === "nomina" && <Nomina period={period} />}
      {tab === "citas" && <Citas topicSlug={params.topic} />}
      {tab === "metricas" && <Metricas />}
      {tab === "actas" && <Actas />}
      {tab === "shorts" && (
        <Shorts status={STORY_STATUSES.find((x) => x === params.status) ?? "en_guion"} />
      )}
      {tab === "largos" && <Largos status={params.status} />}
      {tab === "casos" && (
        <Casos
          status={CASE_STATUSES.find((x) => x === params.status) ?? "nuevo"}
          kind={(Object.keys(CASE_KINDS) as CaseKind[]).find((k) => k === params.kind) ?? null}
        />
      )}
    </main>
  );
}

async function Pending({ period }: { period: string }) {
  const [groups, people] = await Promise.all([pendingGroups(period), roster(period)]);
  if (!groups.length) return <p className="empty">No hay oradores pendientes.</p>;
  return (
    <ul className="cards">
      {groups.map((g) => {
        const key = speakerSurnameKey(g.speaker_label);
        const cands = people.filter((p) => listedSurnameKey(p.listed_as) === key);
        const options = [...(cands.length ? cands : people)].sort((a, b) =>
          a.listed_as.localeCompare(b.listed_as, "es", { sensitivity: "base" }),
        );
        return (
          <li key={`${g.source_id}-${g.speaker_label}`} className="card">
            <div className="head">
              <b>{g.speaker_label}</b>
              <span>{g.n} intervención{g.n === 1 ? "" : "es"} · {g.external_id} · {g.fecha} · pág. {g.page}</span>
            </div>
            <p className="note">{g.link_note}</p>
            {g.intro ? (
              <p className="intro">Presentación: &quot;{g.intro}&quot;</p>
            ) : (
              <p className="intro none">Sin presentación justo antes: revisalo en el PDF.</p>
            )}
            <blockquote>{g.muestra}…</blockquote>
            <a className="src" href={g.url} target="_blank" rel="noreferrer">
              Índice oficial → {reunion(g.external_id)}, página {g.page}
            </a>
            <form action={assignSpeaker} className="row">
              <input type="hidden" name="period" value={period} />
              <input type="hidden" name="source_id" value={g.source_id} />
              <input type="hidden" name="speaker_label" value={g.speaker_label} />
              <select name="person_id" required defaultValue="">
                <option value="" disabled>
                  {cands.length ? `Elegir entre ${cands.length} candidatos` : "Sin candidatos: elegir de la nómina"}
                </option>
                {options.map((p) => (
                  <option key={p.person_id} value={p.person_id}>{p.listed_as}</option>
                ))}
              </select>
              <button type="submit">Verificar</button>
            </form>
            {!cands.length && (
              <p className="note">
                ¿Asumió después del último Diario de Sesiones?{" "}
                <a href={`/?tab=nomina&period=${period}`}>Agregalo a la nómina</a> con su ficha oficial.
              </p>
            )}
            <form action={markNotDeputy}>
              <input type="hidden" name="source_id" value={g.source_id} />
              <input type="hidden" name="speaker_label" value={g.speaker_label} />
              <button type="submit" className="ghost">No es diputado/a</button>
            </form>
          </li>
        );
      })}
    </ul>
  );
}

async function Proposed({ period }: { period: string }) {
  const groups = await proposedGroups(period);
  if (!groups.length) return <p className="empty">No hay propuestas por revisar.</p>;
  return (
    <>
      <section className="howto">
        <b>Cómo validar una propuesta</b>
        <ol>
          <li>
            Leé la <b>presentación</b>: es lo que dijo quien preside justo antes de dar la palabra
            (&quot;Tiene la palabra el señor diputado Leiva, por Chaco&quot;).
          </li>
          <li>
            Compará con la <b>persona propuesta</b>: mismo apellido, &quot;señor&quot;/&quot;señora&quot; que
            corresponde y, si hay dudas, el distrito en hcdn.gob.ar → Diputados.
          </li>
          <li>
            Mirá el <b>fragmento</b>: tiene que ser alguien opinando (&quot;Señor presidente: …&quot;), no
            frases de quien conduce la sesión.
          </li>
        </ol>
        Si todo coincide: <b>Confirmar</b>. Si algo no cierra: <b>Rechazar</b> (pasa a Pendientes).
        Si dudás: no toques nada.
      </section>
      <ul className="cards">
        {groups.map((g) => (
          <li key={`${g.speaker_label}-${g.person_id}`} className="card">
            <div className="head">
              <span className="pair">
                <b>{g.speaker_label}</b> <span className="arrow">→</span> <b>{g.full_name}</b>
              </span>
              <span>{g.n} intervenciones en {g.sesiones} sesión{g.sesiones === 1 ? "" : "es"}</span>
            </div>
            {g.preside && (
              <p className="note">
                Preside la sesión: comprobá que el nombre entre paréntesis sea esta persona.
              </p>
            )}
            {g.muestras.map((m) => (
              <div key={`${m.external_id}-${m.page}`} className="sample">
                <div className="where">
                  {reunion(m.external_id)} ({m.fecha}) · página {m.page}
                </div>
                {m.intro ? (
                  <p className="intro">Presentación: &quot;{m.intro}&quot;</p>
                ) : (
                  <p className="intro none">Sin presentación justo antes: revisalo en el PDF.</p>
                )}
                <blockquote>{m.frag}…</blockquote>
              </div>
            ))}
            <a className="src" href={g.url} target="_blank" rel="noreferrer">Abrir índice oficial de versiones taquigráficas</a>
            <div className="actions">
              {(
                [
                  ["Confirmar", confirmProposal, ""],
                  ["Rechazar", rejectProposal, "ghost"],
                ] as const
              ).map(([label, action, cls]) => (
                <form key={label} action={action}>
                  <input type="hidden" name="period" value={period} />
                  <input type="hidden" name="speaker_label" value={g.speaker_label} />
                  <input type="hidden" name="person_id" value={g.person_id} />
                  <button type="submit" className={cls}>{label}</button>
                </form>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

async function Nomina({ period }: { period: string }) {
  const list = await members(period);
  return (
    <>
      <section className="howto">
        <b>Agregar un diputado a la nómina del período</b>
        <p>
          Para quien no figura en ningún Diario de Sesiones (por ejemplo, porque asumió después) o para
          cargar el distrito y el bloque de cualquier diputado. La fuente es obligatoria: la ficha oficial en
          hcdn.gob.ar → Diputados (la dirección de la página del diputado). Si la persona ya existe, se
          actualizan sus datos.
        </p>
      </section>
      <form action={addMember} className="member">
        <input type="hidden" name="period" value={period} />
        <label>Apellido<input name="surname" required placeholder="Soria" /></label>
        <label>Nombres<input name="given" required placeholder="María Emilia" /></label>
        <label>Distrito<input name="district" required placeholder="Río Negro" /></label>
        <label>Bloque<input name="bloc" required placeholder="como figura en la ficha" /></label>
        <label className="wide">
          Ficha oficial
          <input name="source_url" required placeholder="https://www.hcdn.gob.ar/diputados/…" />
        </label>
        <button type="submit">Agregar</button>
      </form>
      {list.length > 0 && (
        <table>
          <thead>
            <tr><th>Diputado</th><th>Distrito</th><th>Bloque</th><th>Fuente</th><th>Cargado por</th></tr>
          </thead>
          <tbody>
            {list.map((m) => (
              <tr key={m.person_id}>
                <td><b>{m.full_name}</b></td>
                <td>{m.district}</td>
                <td>{m.bloc}</td>
                <td><a className="src" href={m.source_url} target="_blank" rel="noreferrer">ficha</a></td>
                <td>{m.added_by} · {m.added_at.slice(0, 16)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

async function Citas({ topicSlug }: { topicSlug?: string }) {
  const topic = topicBySlug(topicSlug);
  const [speakers, saved, proposals] = await Promise.all([
    speakersForQuotes(topic.session, topic.sectionLike, topic.period),
    quotes(topic.slug, topic.period),
    quoteProposals(topic.slug, topic.period),
  ]);
  const dupes = new Set(
    proposals.filter((q, i) => proposals.findIndex((o) => o.claim_text === q.claim_text) !== i).map((q) => q.id),
  );
  const byBloc = new Map<string, number>();
  for (const q of saved) byBloc.set(q.bloc ?? "Sin bloque", (byBloc.get(q.bloc ?? "Sin bloque") ?? 0) + 1);
  const blocs = [...new Set(speakers.map((s) => s.bloc ?? "Sin bloque"))];
  const max = Math.max(0, ...byBloc.values());
  return (
    <>
      <section className="howto">
        <b>Citas · {topic.title}</b>
        <p>
          Elegí una frase textual por orador: copiala tal cual de su intervención (abajo, en
          &quot;Ver intervención&quot;) y pegala en el recuadro. El panel la compara con la versión
          taquigráfica y solo la guarda si coincide palabra por palabra. Máximo {MAX_QUOTE} caracteres.
        </p>
        <p>
          <b>Simetría:</b> la misma cantidad de citas por bloque. Los bloques con menos citas que el resto
          aparecen marcados en amarillo.
        </p>
      </section>
      {proposals.length > 0 && (
        <>
          <h2>Citas propuestas por revisar ({proposals.length})</h2>
          <p className="rule">
            Al aceptar, el panel vuelve a comprobar que la cita esté palabra por palabra en la versión
            taquigráfica. Descartá las repetidas y las que no se entienden solas.
          </p>
          <ul className="cards">
            {proposals.map((q) => (
              <li key={q.id} className="card">
                <div className="head">
                  <b>{q.full_name}</b>
                  <span>{q.bloc ?? "Sin bloque"} · {q.speaker_label} · pág. {q.page}</span>
                </div>
                {dupes.has(q.id) && <p className="intro none">Repetida: ya hay otra propuesta con el mismo texto.</p>}
                <blockquote>&quot;{q.claim_text}&quot;</blockquote>
                <div className="actions">
                  {([["Aceptar", acceptQuote, ""], ["Descartar", discardQuote, "ghost"]] as const).map(
                    ([label, action, cls]) => (
                      <form key={label} action={action}>
                        <input type="hidden" name="topic" value={topic.slug} />
                        <input type="hidden" name="id" value={q.id} />
                        <button type="submit" className={cls}>{label}</button>
                      </form>
                    ),
                  )}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      <table>
        <thead><tr><th>Bloque</th><th>Citas guardadas</th></tr></thead>
        <tbody>
          {blocs.map((b) => (
            <tr key={b} className={(byBloc.get(b) ?? 0) < max ? "short" : ""}>
              <td>{b}</td><td>{byBloc.get(b) ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {saved.length > 0 && (
        <>
          <h2>Citas guardadas ({saved.length})</h2>
          <ul className="cards">
            {saved.map((q) => (
              <li key={q.id} className="card">
                <div className="head">
                  <b>{q.full_name}</b>
                  <span>{q.bloc ?? "Sin bloque"} · {q.speaker_label} · pág. {q.page} · {q.verified_by}</span>
                </div>
                <blockquote>&quot;{q.claim_text}&quot;</blockquote>
                <form action={removeQuote}>
                  <input type="hidden" name="topic" value={topic.slug} />
                  <input type="hidden" name="id" value={q.id} />
                  <button type="submit" className="ghost">Quitar</button>
                </form>
              </li>
            ))}
          </ul>
        </>
      )}
      <h2>Oradores</h2>
      <ul className="cards">
        {speakers.map((sp) => (
          <li key={sp.person_id} className="card">
            <div className="head">
              <b>{sp.full_name}</b>
              <span>{sp.bloc ?? "Sin bloque: cargalo en Agregar a la nómina"} · {sp.district ?? "—"}</span>
            </div>
            {sp.speeches.map((s) => (
              <div key={`${s.source_id}-${s.page}-${s.chars}`} className="sample">
                <details>
                  <summary>Ver intervención · pág. {s.page} · {s.chars} caracteres</summary>
                  <p className="speech">{s.text}</p>
                </details>
                <form action={addQuote} className="row">
                  <input type="hidden" name="topic" value={topic.slug} />
                  <input type="hidden" name="source_id" value={s.source_id} />
                  <input type="hidden" name="page" value={s.page} />
                  <input type="hidden" name="person_id" value={sp.person_id} />
                  <textarea name="quote" required maxLength={MAX_QUOTE + 40} rows={2}
                    placeholder="Pegá acá la frase exacta de esta intervención" />
                  <button type="submit">Guardar cita</button>
                </form>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </>
  );
}

const VALOR: Record<string, string> = {
  afirmativo: "A favor", negativo: "En contra", abstencion: "Abstención", ausente: "Ausente",
  sin_votar: "Sin votar", presidente: "Preside",
};
const STATUS_LABEL: Record<CaseStatus, string> = {
  nuevo: "Nuevos", falta_datos: "Falta CSV", elegido: "Elegidos", descartado: "Descartados", usado: "Usados",
};

async function Casos({ status, kind }: { status: CaseStatus; kind: CaseKind | null }) {
  const [c, rows, gaps] = await Promise.all([caseCounts(), caseList(status, kind), missingActas()]);
  const q = (st: CaseStatus, k: CaseKind | null) => `/?tab=casos&status=${st}${k ? `&kind=${k}` : ""}`;
  return (
    <>
      <p className="rule">
        Un caso es una pista, no un hecho: el detector cruza la versión taquigráfica con el acta. Antes de
        elegirlo, abrí el acta y la página. Si todos votaron lo que dijeron, no hay video (línea editorial).
      </p>
      <nav className="sub">
        {CASE_STATUSES.map((st) => (
          <a key={st} className={st === status ? "on" : ""} href={q(st, kind)}>
            {STATUS_LABEL[st]} ({c[st] ?? 0})
          </a>
        ))}
      </nav>
      <nav className="sub">
        <a className={!kind ? "on" : ""} href={q(status, null)}>Todos</a>
        {(Object.entries(CASE_KINDS) as [CaseKind, string][]).map(([k, label]) => (
          <a key={k} className={k === kind ? "on" : ""} href={q(status, k)}>{label}</a>
        ))}
      </nav>
      {status === "falta_datos" && gaps.length > 0 && (
        <section className="howto">
          <b>Actas que conviene bajar</b> (CSV desde votaciones.hcdn.gob.ar → data/import/actas/votos):{" "}
          {gaps.map((g) => (
            <a key={g.acta} className="src" href={`https://votaciones.hcdn.gob.ar/votacion/${g.acta}`}
              target="_blank" rel="noreferrer"> {g.acta} ({g.n})</a>
          ))}
        </section>
      )}
      {!rows.length && <p className="empty">No hay casos en esta lista. Corré el job detect_cases.</p>}
      <ul className="cards">
        {rows.map((r) => (
          <li key={r.id} className="card">
            <div className="head">
              <b>{r.title}</b>
              <span>{CASE_KINDS[r.kind]} · {r.bloc ?? "—"} · puntaje {r.score.toFixed(1)}</span>
            </div>
            {r.detail && <p className="note">{r.detail}</p>}
            {r.evidence.actas && r.evidence.actas.length > 0 && (
              <table>
                <tbody>
                  {r.evidence.actas.map((a) => (
                    <tr key={a.acta}>
                      <td><a className="src" href={a.url} target="_blank" rel="noreferrer">Acta {a.acta}</a></td>
                      <td>{a.fecha}</td>
                      <td className="frag">{a.descripcion}</td>
                      <td><b>{a.valor ? VALOR[a.valor] ?? a.valor : "—"}</b></td>
                      <td>{a.bloque ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {r.evidence.bloque && (
              <div className="where">
                <b>{r.evidence.bloque.nombre}</b>
                {Array.isArray(r.evidence.bloque.a_favor)
                  ? <> · a favor ({r.evidence.bloque.a_favor.length}): {r.evidence.bloque.a_favor.join("; ")}
                      {" "}· en contra ({(r.evidence.bloque.en_contra as string[]).length}): {(r.evidence.bloque.en_contra as string[]).join("; ")}</>
                  : <> · {r.evidence.bloque.a_favor} a favor, {r.evidence.bloque.en_contra} en contra
                      {r.evidence.bloque.rompieron && ` · rompieron: ${r.evidence.bloque.rompieron.join("; ")}`}</>}
              </div>
            )}
            {r.evidence.totales && (
              <div className="where">
                {r.evidence.totales.afirmativos} a favor · {r.evidence.totales.negativos} en contra ·{" "}
                {r.evidence.totales.abstenciones} abstenciones · {r.evidence.totales.ausentes} ausentes
              </div>
            )}
            {(r.evidence.speeches ?? []).map((sp) => (
              <div key={`${sp.sesion}-${sp.pagina}`} className="sample">
                <div className="where">
                  {sp.orador} · {sp.sesion} · pág. {sp.pagina}
                  {sp.vinculo !== "verificado" && " · orador sin verificar"}
                </div>
                <blockquote>{sp.texto}</blockquote>
                {sp.url && <a className="src" href={sp.url} target="_blank" rel="noreferrer">Versión taquigráfica</a>}
              </div>
            ))}
            {r.missing_actas.length > 0 && (
              <p className="note">Falta el CSV de alguna de estas actas: {r.missing_actas.join(", ")}</p>
            )}
            {r.note && <p className="note">Nota: {r.note} {r.reviewed_by ? `(${r.reviewed_by})` : ""}</p>}
            <div className="actions">
              {status !== "elegido" && status !== "usado" && (
                <form action={reviewCase}>
                  <input type="hidden" name="id" value={r.id} />
                  <input type="hidden" name="from" value={status} />
                  <input type="hidden" name="to" value="elegido" />
                  <button type="submit">Elegir para un Short</button>
                </form>
              )}
              {status === "elegido" && !r.story_slug && sameBillProblem(r.kind, r.evidence) && (
                <p className="note">{sameBillProblem(r.kind, r.evidence)}</p>
              )}
              {status === "elegido" && !r.story_slug && !sameBillProblem(r.kind, r.evidence) && (
                <form action={generateStory}>
                  <input type="hidden" name="id" value={r.id} />
                  <button type="submit">Generar guion</button>
                </form>
              )}
              {status === "elegido" && (
                <form action={reviewCase} className="row">
                  <input type="hidden" name="id" value={r.id} />
                  <input type="hidden" name="from" value={status} />
                  <input type="hidden" name="to" value="usado" />
                  <input name="story_slug" placeholder="slug del Short (ej. acta-recinto)" required />
                  <button type="submit">Marcar usado</button>
                </form>
              )}
              {status !== "descartado" && (
                <form action={reviewCase} className="row">
                  <input type="hidden" name="id" value={r.id} />
                  <input type="hidden" name="from" value={status} />
                  <input type="hidden" name="to" value="descartado" />
                  <input name="note" placeholder="Motivo del descarte" />
                  <button type="submit" className="ghost">Descartar</button>
                </form>
              )}
              {(status === "descartado" || status === "elegido") && (
                <form action={reviewCase}>
                  <input type="hidden" name="id" value={r.id} />
                  <input type="hidden" name="from" value={status} />
                  <input type="hidden" name="to" value="nuevo" />
                  <button type="submit" className="ghost">Volver a la cola</button>
                </form>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

async function Metricas() {
  const [rows, snap] = await Promise.all([shortMetrics(), lastSnapshot()]);
  if (!rows.length) return <p className="empty">Todavía no hay métricas: correr el job yt_track.</p>;
  const inter = new Map(rows.map((r) => [r.video_id, interactionsPer1000(r)]));
  const complete = rows.filter((r) => !analyticsPartial(r));
  const med = {
    views_24h: median(rows.map((r) => r.views_24h)),
    views_now: median(complete.map((r) => r.views_now)),
    engaged: median(complete.map((r) => r.engaged_views)),
    pct: median(complete.map((r) => r.avg_view_pct)),
    dur: median(complete.map((r) => r.avg_view_duration_s)),
    inter: median(complete.map((r) => inter.get(r.video_id) ?? null)),
  };
  const cell = (value: number | null, m: number | null, text: string) => (
    <td className={`num ${vsMedian(value, m)}`}>{text}</td>
  );
  return (
    <>
      <p className="rule">
        YouTube · contadores cada 6 h (último: {snap ?? "—"}) · Analytics llega con ~2 días de atraso: las filas
        en gris todavía están incompletas. Verde/rojo: 15 % arriba o abajo de la mediana. «Se quedaron viendo» no
        está en la API: sale de Studio.
      </p>
      <table className="metrics">
        <thead>
          <tr>
            <th>Short</th><th>Publicado</th><th className="num">Dur.</th><th className="num">~24 h</th>
            <th className="num">Vistas</th><th className="num">Interesadas</th><th className="num">% visto</th>
            <th className="num">Visto</th><th className="num">Interacc./1.000</th><th className="num">Me gusta</th>
            <th className="num">Coment.</th><th className="num">Compart.</th><th className="num">Subs</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r: MetricRow) => {
            const i = inter.get(r.video_id) ?? null;
            return (
              <tr key={r.video_id} className={analyticsPartial(r) ? "partial" : ""}>
                <td>
                  <a href={`https://www.youtube.com/shorts/${r.video_id}`} target="_blank" rel="noreferrer">
                    {r.title}
                  </a>
                  {r.story_slug && <div className="where">{r.story_slug}</div>}
                </td>
                <td>{r.published_at}</td>
                <td className="num">{seconds(r.duration_s)}</td>
                {cell(r.views_24h, med.views_24h, miles(r.views_24h))}
                {cell(r.views_now, med.views_now, miles(r.views_now))}
                {cell(r.engaged_views, med.engaged, miles(r.engaged_views))}
                {cell(r.avg_view_pct, med.pct, pct(r.avg_view_pct))}
                {cell(r.avg_view_duration_s, med.dur, seconds(r.avg_view_duration_s))}
                {cell(i, med.inter, per1000(i))}
                <td className="num">{miles(r.likes)}</td>
                <td className="num">{miles(r.comments)}</td>
                <td className="num">{miles(r.shares)}</td>
                <td className="num">{miles(r.subs_gained)}</td>
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr>
            <td>Mediana</td><td /><td />
            <td className="num">{miles(med.views_24h)}</td><td className="num">{miles(med.views_now)}</td>
            <td className="num">{miles(med.engaged)}</td><td className="num">{pct(med.pct)}</td>
            <td className="num">{seconds(med.dur)}</td><td className="num">{per1000(med.inter)}</td>
            <td colSpan={4} />
          </tr>
        </tfoot>
      </table>
    </>
  );
}

const STORY_LABEL: Record<StoryStatus, string> = {
  en_guion: "En guion", verificado: "Verificados (audio y render)", renderizado: "Para aprobar",
  publicado: "Publicados", descartado: "Descartados",
};

function tomorrowLocal(): string {
  const d = new Date(Date.now() + 24 * 3600 * 1000 - 3 * 3600 * 1000);
  return `${d.toISOString().slice(0, 10)}T13:30`;
}

async function Shorts({ status }: { status: StoryStatus }) {
  const [c, rows] = await Promise.all([storyCounts(), storyList(status)]);
  return (
    <>
      <p className="rule">
        El guion de plantilla es un borrador: cada dato se revisa contra su acta o página antes de verificar
        (reglas 5 y 11). Verificar dispara los audios de ElevenLabs y el render; el video llega por Telegram.
        Publicar programa la subida en YouTube, un Short cada 24 h.
      </p>
      <nav className="sub">
        {STORY_STATUSES.map((st) => (
          <a key={st} className={st === status ? "on" : ""} href={`/?tab=shorts&status=${st}`}>
            {STORY_LABEL[st]} ({c[st] ?? 0})
          </a>
        ))}
      </nav>
      {!rows.length && <p className="empty">No hay Shorts en esta lista. Elegí un caso y generá su guion.</p>}
      {status === "publicado" && rows.some((r) => r.youtube && !thumbnailOf(r)?.ok) && (
        <form action={uploadThumbnails} className="actions">
          <button type="submit">Generar y subir las miniaturas que faltan</button>
        </form>
      )}
      <StoryCards rows={rows} tab="shorts" />
    </>
  );
}

type Thumbnail = { ok: boolean; error?: string | null };
const thumbnailOf = (r: StoryRow) => (r.media as { miniatura?: Thumbnail }).miniatura;

function ThumbnailStatus({ r, tab }: { r: StoryRow; tab: "shorts" | "largos" }) {
  const th = thumbnailOf(r);
  if (th?.ok) return <p className="note">🖼 Miniatura subida a YouTube</p>;
  return (
    <div className={`row ${th?.error ? "alert error" : "where"}`}>
      <span>{th?.error ? `⚠️ Miniatura: ${th.error}` : "🖼 Miniatura sin subir (después de publicar, sale sola en unos 10 minutos)"}</span>
      <form action={uploadThumbnails}>
        <input type="hidden" name="id" value={r.id} />
        <input type="hidden" name="tab" value={tab} />
        <button type="submit" className="ghost">Subir miniatura</button>
      </form>
    </div>
  );
}

/** Tarjetas de guion: las usan Shorts y Videos largos (mismas acciones, misma verificación). */
async function StoryCards({ rows, tab }: { rows: StoryRow[]; tab: "shorts" | "largos" }) {
  // Si ya está en YouTube, un segundo intento de subida que falló no es un error (doble clic en Aprobar)
  const jobOf = (r: StoryRow) =>
    r.youtube && r.job?.type === "publish_youtube" ? { ...r.job, status: "done" as const, error: null } : r.job;
  // El estado de los pasos automáticos solo vale después de verificar (si se edita, vuelve a guion)
  const live = (r: StoryRow) => ["verificado", "renderizado", "publicado"].includes(r.status);
  const steps = new Map(rows.map((r) => [r.id, live(r) ? currentStep(jobOf(r), (r.media as { progreso?: Progress }).progreso) : null]));
  const anyActive = [...steps.values()].some((st) => st?.active);
  // Retratos: solo antes del render (en guion o verificado); se consultan al worker, no a la base
  const needPortraits = (r: StoryRow) => r.status === "en_guion" || r.status === "verificado";
  const wanted = [...new Set(rows.filter(needPortraits).flatMap((r) => portraitsOf(r.story_json)))];
  const portraits = wanted.length ? await portraitStatus(wanted) : {};
  return (
    <>
      {/* Se recarga sola solo mientras haya un paso en curso: así no se despierta la base de más */}
      {anyActive && <meta httpEquiv="refresh" content="15" />}
      <ul className="cards">
        {rows.map((r) => {
          const status = r.status;
          const missingPhotos = portraitsOf(r.story_json).filter((n) => portraits[n] === false);
          const problems = [...storyProblems(r.story_json), ...missingPhotos.map((n) => `falta el retrato ${n}`)];
          const hook = r.story_json.beats?.[0];
          return (
            <li key={r.id} className="card">
              <div className="head">
                <b>{r.format === "largo" ? "🎞 Largo · " : r.short_order ? `Short ${r.short_order} · ` : ""}{hook?.big} / {hook?.versus}</b>
                <span>{r.slug} · ~{Math.round(estimatedSeconds(r.story_json))} s · {r.updated_at}</span>
              </div>
              <p className="note">{r.story_json.question}</p>
              <div className="where">
                Fuentes:{" "}
                {r.evidence.map((e, i) => (
                  <a key={i} className="src" href={e.url ?? "#"} target="_blank" rel="noreferrer">{e.shown_as} </a>
                ))}
              </div>
              {(r.story_json._pendiente ?? []).length > 0 && (
                <ul className="note">{r.story_json._pendiente!.map((p, i) => <li key={i}>{p}</li>)}</ul>
              )}
              {needPortraits(r) && portraitsOf(r.story_json).map((n) => (
                <div key={n} className="row where">
                  <span>
                    {portraits[n] === true ? "✅" : portraits[n] === false ? "📷 Falta" : "❔"} Retrato <code>{n}</code>
                    {portraits[n] === null && " (no se pudo consultar al worker)"}
                  </span>
                  {portraits[n] !== true && (
                    <form action={uploadPortrait} className="row">
                      <input type="hidden" name="name" value={n} />
                      <input type="hidden" name="tab" value={tab} />
                      <input type="hidden" name="from" value={status} />
                      <input type="file" name="file" accept="image/png,image/jpeg,image/webp" required />
                      <button type="submit">Subir retrato</button>
                    </form>
                  )}
                </div>
              ))}
              {status === "en_guion" && problems.length > 0 && (
                <p className="alert error">Antes de verificar: {problems.join(" · ")}</p>
              )}
              {steps.get(r.id) && (
                <div className={`alert ${steps.get(r.id)!.failed ? "error" : "ok"} row`}>
                  <span>{steps.get(r.id)!.icon} {steps.get(r.id)!.text}</span>
                  {steps.get(r.id)!.retryType && (
                    <form action={retryStep}>
                      <input type="hidden" name="id" value={r.id} />
                      <input type="hidden" name="tab" value={tab} />
                      <input type="hidden" name="type" value={steps.get(r.id)!.retryType} />
                      <input type="hidden" name="from" value={status} />
                      <button type="submit">Reintentar</button>
                    </form>
                  )}
                </div>
              )}
              {r.verified_by && <p className="note">Verificado por {r.verified_by} ({r.verified_at})</p>}
              {r.publish_at && <p className="note">Programado: {r.publish_at}</p>}
              {r.youtube && <a className="src" href={r.youtube} target="_blank" rel="noreferrer">Ver en YouTube</a>}
              {r.youtube && <ThumbnailStatus r={r} tab={tab} />}
              {["en_guion", "verificado", "renderizado"].includes(status) && (
                <details>
                  <summary>Editar guion (JSON)</summary>
                  <form action={saveStory}>
                    <input type="hidden" name="id" value={r.id} />
                    <input type="hidden" name="tab" value={tab} />
                    <input type="hidden" name="from" value={status} />
                    <textarea name="json" rows={24} className="code" defaultValue={JSON.stringify(r.story_json, null, 2)} />
                    <button type="submit">Guardar (vuelve a revisión)</button>
                  </form>
                </details>
              )}
              <div className="actions">
                {status === "en_guion" && (
                  <form action={verifyStory} className="row">
                    <input type="hidden" name="id" value={r.id} />
                    <input type="hidden" name="tab" value={tab} />
                    <label className="where"><input type="checkbox" name="checked" /> Revisé cada dato contra su fuente</label>
                    <button type="submit" disabled={problems.length > 0}>Verificar y generar video</button>
                  </form>
                )}
                {status === "verificado" && !steps.get(r.id) && (
                  <form action={rerender}>
                    <input type="hidden" name="id" value={r.id} />
                    <input type="hidden" name="tab" value={tab} />
                    <button type="submit" className="ghost">Reintentar render</button>
                  </form>
                )}
                {tab === "shorts" && r.parent_id && status !== "descartado" && (
                  <p className="note">Sale con su video largo: se programa en <a href="/?tab=largos&status=produccion">Videos largos</a>.</p>
                )}
                {status === "renderizado" && tab === "shorts" && !r.parent_id && (
                  <form action={approvePublish} className="row">
                    <input type="hidden" name="id" value={r.id} />
                    <input type="hidden" name="tab" value={tab} />
                    <input type="datetime-local" name="publish_at" defaultValue={tomorrowLocal()} required />
                    <button type="submit">Aprobar y programar en YouTube</button>
                  </form>
                )}
                {["en_guion", "verificado", "renderizado"].includes(status) && (
                  <form action={discardStory}>
                    <input type="hidden" name="id" value={r.id} />
                    <input type="hidden" name="tab" value={tab} />
                    <input type="hidden" name="from" value={status} />
                    <button type="submit" className="ghost">Descartar</button>
                  </form>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}

async function Actas() {
  const rows = await pendingActas();
  const form = (acta?: number) => (
    <form action={uploadActa} className="row">
      {acta ? <input type="hidden" name="acta" value={acta} />
        : <input type="number" name="acta" min={1} placeholder="N.º de acta" required />}
      <input type="file" name="file" accept=".csv,text/csv" required />
      <button type="submit">Subir CSV</button>
    </form>
  );
  const importing = rows.some((r) => r.importacion === "queued" || r.importacion === "running");
  return (
    <>
      {/* Se recarga sola solo mientras haya una importación en curso */}
      {importing && <meta httpEquiv="refresh" content="15" />}
      <p className="rule">
        La HCDN rechaza los pedidos automáticos (regla 16): el CSV oficial se baja a mano. Abrí el acta, descargá el
        CSV y subilo acá sin modificarlo. El worker controla que los totales coincidan con el acta y lo importa;
        recién ahí el acta puede ir a pantalla.
      </p>
      {!rows.length && <p className="empty">No hay actas pendientes: todas las que usan los Shorts y los casos tienen su CSV oficial.</p>}
      <ul className="cards">
        {rows.map((r) => (
          <li key={r.acta} className="card">
            <div className="head">
              <b>{r.short ? "🎬 " : ""}Acta {r.acta}</b>
              <span>{r.fecha}</span>
            </div>
            <p className="note">{r.descripcion}</p>
            <p className="where">{r.motivos.join(" · ")}</p>
            {(r.importacion === "queued" || r.importacion === "running") && (
              <p className="alert ok">
                ⏳ CSV recibido: {r.importacion === "running" ? "importando" : "en cola para importar"}. El worker hace un
                trabajo por vez (si hay un render en curso, espera a que termine). Esta página se actualiza sola.
              </p>
            )}
            {r.importacion === "failed" && <p className="alert error">La importación falló: {r.error}</p>}
            <div className="row">
              <a className="src" href={actaUrl(r.acta)} target="_blank" rel="noreferrer">
                Abrir en votaciones.hcdn.gob.ar ↗
              </a>
              {form(r.acta)}
            </div>
          </li>
        ))}
      </ul>
      <h3>Otra acta</h3>
      {form()}
    </>
  );
}

const VIEW_LABEL: Record<LongView, string> = {
  temas: "Temas", produccion: "En producción", publicados: "Publicados", descartados: "Descartados",
};

async function Largos({ status }: { status?: string }) {
  const view = viewOf(status);
  const c = await longCounts();
  return (
    <>
      <p className="rule">
        Un tema compara dos votaciones de años distintos. De cada tema salen un video largo y sus 3 Shorts, con el mismo
        circuito que los Shorts: guion de plantilla → verificación → audios y render → aprobación. Largo el martes a las
        19:00; Shorts los días +1, +3 y +5 a las 13:30.
      </p>
      <nav className="sub">
        {(Object.keys(VIEW_LABEL) as LongView[]).map((v) => (
          <a key={v} className={v === view ? "on" : ""} href={`/?tab=largos&status=${v}`}>{VIEW_LABEL[v]} ({c[v] ?? 0})</a>
        ))}
      </nav>
      {view === "temas" ? <LongTopics /> : <LongPackages view={view} />}
    </>
  );
}

async function LongTopics() {
  const topics = await longTopics();
  const open = topics.filter((t) => t.status === "nuevo");
  const gone = topics.filter((t) => t.status === "descartado");
  const busy = open.some((t) => t.job === "queued" || t.job === "running");
  return (
    <>
      {busy && <meta httpEquiv="refresh" content="15" />}
      <div className="actions">
        <form action={findTopics}><button type="submit">Buscar temas nuevos</button></form>
      </div>
      <details>
        <summary>Cargar un tema a mano</summary>
        <form action={addTopic} className="member">
          <label>Tema<input name="title" required maxLength={40} placeholder="Jubilaciones" /></label>
          <label>Acta más vieja<input type="number" name="acta_a" min={1} required /></label>
          <label>Acta más nueva<input type="number" name="acta_b" min={1} required /></label>
          <button type="submit">Agregar</button>
        </form>
      </details>
      {!open.length && <p className="empty">No hay temas por revisar. Buscá temas nuevos o cargá uno a mano.</p>}
      <ul className="cards">{open.map((t) => <TopicCard key={t.id} t={t} />)}</ul>
      {gone.length > 0 && (
        <details>
          <summary>Temas descartados ({gone.length})</summary>
          <ul className="cards">
            {gone.map((t) => (
              <li key={t.id} className="card">
                <div className="head"><b>{t.title}</b><span>Actas {t.acta_a} y {t.acta_b} · {t.note}</span></div>
                <form action={restoreTopic}>
                  <input type="hidden" name="id" value={t.id} />
                  <button type="submit" className="ghost">Volver a la cola</button>
                </form>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function TopicCard({ t }: { t: LongTopic }) {
  const contra = t.people.filter((p) => p.side === "contra");
  const favor = t.people.filter((p) => p.side === "favor");
  const ready = [t.law_a, t.law_a_source, t.law_b, t.law_b_source].every((x) => x?.trim());
  const csv = [t.a, t.b].filter((v) => !v.oficial).map((v) => v.acta);
  const lead = (name: string, label: string, list: typeof contra, value: number | null) => (
    <label>{label}
      <select name={name} defaultValue={value ?? ""}>
        <option value="">Quien más intervino en el recinto</option>
        {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
    </label>
  );
  return (
    <li className="card">
      <div className="head">
        <b>{t.title}: {t.a.fecha.slice(6)} y {t.b.fecha.slice(6)}</b>
        <span>{t.origin === "manual" ? "Cargado a mano" : `Detectado · puntaje ${t.score.toFixed(0)}`}</span>
      </div>
      <p><b>{contra.length}</b> votaron a favor y después en contra · <b>{favor.length}</b> al revés · {t.comunes} figuran en las dos</p>
      {[t.a, t.b].map((v) => (
        <div key={v.acta} className="where">
          <a className="src" href={actaUrl(v.acta)} target="_blank" rel="noreferrer">Acta {v.acta}</a> · {v.fecha} · {v.descripcion}
        </div>
      ))}
      {contra.length + favor.length > 0 && (!contra.length || !favor.length) && (
        <p className="note">Los cambios van en un solo sentido: compensá la simetría en el próximo video.</p>
      )}
      <form action={saveTopic} className="topic">
        <input type="hidden" name="id" value={t.id} />
        <label>Tema en pantalla<input name="title" defaultValue={t.title} required maxLength={40} /></label>
        {([["a", t.a, t.law_a, t.law_a_source], ["b", t.b, t.law_b, t.law_b_source]] as const).map(([k, v, law, src]) => (
          <div key={k} className="pairfields">
            <label>Qué establece la ley de {v.fecha.slice(6)} (2 o 3 frases cortas; se leen en voz alta)
              <textarea name={`law_${k}`} rows={3} maxLength={400} defaultValue={law ?? ""} />
            </label>
            <label>Fuente (ley y artículos, u orden del día)
              <input name={`law_${k}_source`} defaultValue={src ?? ""} maxLength={160} />
            </label>
          </div>
        ))}
        <div className="pairfields">
          {contra.length > 0 && lead("lead_contra", "Abre el video: a favor → en contra", contra, t.lead_contra)}
          {favor.length > 0 && lead("lead_favor", "Abre el video: en contra → a favor", favor, t.lead_favor)}
        </div>
        <button type="submit" className="ghost">Guardar tema</button>
      </form>
      {!ready && <p className="alert error">Antes de generar: decí qué establece cada ley y su fuente. Son dos leyes distintas y el video lo tiene que explicar.</p>}
      {csv.length > 0 && <p className="alert error">Falta el CSV oficial: {csv.join(", ")}. <a href="/?tab=actas">Subilo en Actas.</a></p>}
      {t.job === "failed" && <p className="alert error">No se pudo generar: {t.job_error}</p>}
      {(t.job === "queued" || t.job === "running") && <p className="alert ok">⏳ Generando el guion largo y sus 3 Shorts…</p>}
      <div className="actions">
        <form action={generateLong}>
          <input type="hidden" name="id" value={t.id} />
          <button type="submit" disabled={!ready || csv.length > 0 || contra.length + favor.length === 0 || t.job === "queued" || t.job === "running"}>
            Generar largo + 3 Shorts
          </button>
        </form>
        <form action={discardTopic} className="row">
          <input type="hidden" name="id" value={t.id} />
          <input name="note" placeholder="Motivo del descarte" required />
          <button type="submit" className="ghost">Descartar</button>
        </form>
      </div>
    </li>
  );
}

const when = (d: Date) => new Intl.DateTimeFormat("es-AR", {
  weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  timeZone: "America/Argentina/Buenos_Aires",
}).format(d);

async function LongPackages({ view }: { view: LongView }) {
  const packages = await longPackages(view);
  if (!packages.length) return <p className="empty">No hay videos largos en esta lista. Generá uno desde Temas.</p>;
  return (
    <>
      {await Promise.all(packages.map(async ({ long, shorts }) => {
        const start = long.planned_iso ? toLocalInput(new Date(long.planned_iso)) : null;
        const dates = start ? packageDates(start) : null;
        const approved = !!long.publish_at;
        const problems = dates && !approved && view === "produccion"
          ? packageProblems(long, shorts.map((s) => ({ short_order: s.short_order!, status: s.status })), dates,
              await scheduled(long.id), new Date())
          : [];
        return (
          <section key={long.id} className="package">
            <h2>{long.story_json.question}</h2>
            <table>
              <thead><tr><th>Pieza</th><th>{approved ? "Programado" : "Fecha propuesta"}</th><th>Estado</th><th>YouTube</th></tr></thead>
              <tbody>
                {[long, ...shorts].map((r, i) => (
                  <tr key={r.id}>
                    <td>{i === 0 ? <b>Video largo</b> : `Short ${r.short_order}`}<div className="where">{r.story_json.beats[0]?.big} / {r.story_json.beats[0]?.versus}</div></td>
                    <td>{r.publish_at ?? (dates && r.status !== "descartado" ? when(dates[r.short_order ?? 0]!) : "—")}</td>
                    <td>{STORY_LABEL[r.status]}</td>
                    <td>{r.youtube ? <a className="src" href={r.youtube} target="_blank" rel="noreferrer">Ver</a> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {view === "produccion" && !approved && (
              <>
                <form action={movePackage} className="row">
                  <input type="hidden" name="id" value={long.id} />
                  <input type="datetime-local" name="start" defaultValue={start ?? ""} required />
                  <button type="submit" className="ghost">Cambiar fecha del largo (mueve los 3 Shorts)</button>
                </form>
                {problems.length > 0 && <p className="note">Para aprobar falta: {problems.join(" · ")}</p>}
                <form action={approvePackage} className="actions">
                  <input type="hidden" name="id" value={long.id} />
                  <button type="submit" disabled={!dates || problems.length > 0}>Aprobar calendario y programar en YouTube</button>
                </form>
              </>
            )}
            {view === "publicados" && (
              <p className="note">
                A mano en YouTube Studio: en cada Short, elegí el largo como «Video relacionado». La API no lo permite, y es
                el enlace que se puede tocar desde el Short.
              </p>
            )}
            <details open={view === "produccion" || shorts.some((s) => s.status === "renderizado")}>
              <summary>Guiones y verificación</summary>
              <StoryCards rows={[long, ...shorts]} tab="largos" />
            </details>
          </section>
        );
      }))}
    </>
  );
}
