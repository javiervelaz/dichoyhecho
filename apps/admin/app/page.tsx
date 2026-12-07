import { addMember, assignSpeaker, confirmProposal, markNotDeputy, rejectProposal } from "./actions";
import { listedSurnameKey, speakerSurnameKey } from "@/lib/names";
import { counts, members, PERIOD, pendingGroups, proposedGroups, roster } from "@/lib/queries";

export const dynamic = "force-dynamic";

/** "p144-r09" → "reunión 9" (cómo figura en el índice de la Cámara). */
function reunion(externalId: string): string {
  const m = externalId.match(/-r(\d+)$/);
  return m ? `reunión ${Number(m[1])}` : externalId;
}

type Props = {
  searchParams: Promise<{ tab?: string; period?: string; error?: string; ok?: string }>;
};

export default async function Page({ searchParams }: Props) {
  const params = await searchParams;
  const period = PERIOD.test(params.period ?? "") ? params.period! : "p144";
  const tab = params.tab === "propuestos" || params.tab === "nomina" ? params.tab : "pendientes";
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
        </nav>
        <p className="rule">
          Un vínculo automático es una propuesta. Solo pasa a verificado cuando alguien lo confirma acá.
        </p>
      </header>
      {tab === "pendientes" && <Pending period={period} />}
      {tab === "propuestos" && <Proposed period={period} />}
      {params.error && <p className="alert error">{params.error}</p>}
      {params.ok && <p className="alert ok">Agregado a la nómina: {params.ok}</p>}
      {tab === "nomina" && <Nomina period={period} />}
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
