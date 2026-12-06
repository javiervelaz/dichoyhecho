import { assignSpeaker, confirmProposal, markNotDeputy, rejectProposal } from "./actions";
import { listedSurnameKey, speakerSurnameKey } from "@/lib/names";
import { counts, PERIOD, pendingGroups, proposedGroups, roster } from "@/lib/queries";

export const dynamic = "force-dynamic";

/** "p144-r09" → "reunión 9" (cómo figura en el índice de la Cámara). */
function reunion(externalId: string): string {
  const m = externalId.match(/-r(\d+)$/);
  return m ? `reunión ${Number(m[1])}` : externalId;
}

type Props = { searchParams: Promise<{ tab?: string; period?: string }> };

export default async function Page({ searchParams }: Props) {
  const params = await searchParams;
  const period = PERIOD.test(params.period ?? "") ? params.period! : "p144";
  const tab = params.tab === "propuestos" ? "propuestos" : "pendientes";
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
        </nav>
        <p className="rule">
          Un vínculo automático es una propuesta. Solo pasa a verificado cuando alguien lo confirma acá.
        </p>
      </header>
      {tab === "pendientes" ? <Pending period={period} /> : <Proposed period={period} />}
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
        const options = cands.length ? cands : people;
        return (
          <li key={`${g.source_id}-${g.speaker_label}`} className="card">
            <div className="head">
              <b>{g.speaker_label}</b>
              <span>{g.n} intervención{g.n === 1 ? "" : "es"} · {g.external_id} · {g.fecha} · pág. {g.page}</span>
            </div>
            <p className="note">{g.link_note}</p>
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
    <table>
      <thead>
        <tr><th>Orador en el PDF</th><th>Persona propuesta</th><th>Interv.</th><th>Fragmento</th><th /></tr>
      </thead>
      <tbody>
        {groups.map((g) => (
          <tr key={`${g.speaker_label}-${g.person_id}`}>
            <td>{g.speaker_label}</td>
            <td><b>{g.full_name}</b></td>
            <td>{g.n} en {g.sesiones} ses.</td>
            <td className="frag">
              {g.muestra}…
              <br />
              <a className="src" href={g.url} target="_blank" rel="noreferrer">
                {reunion(g.external_id)} ({g.fecha}), pág. {g.page}
              </a>
            </td>
            <td className="actions">
              {[["Confirmar", confirmProposal, ""], ["Rechazar", rejectProposal, "ghost"]].map(
                ([label, action, cls]) => (
                  <form key={label as string} action={action as (f: FormData) => Promise<void>}>
                    <input type="hidden" name="period" value={period} />
                    <input type="hidden" name="speaker_label" value={g.speaker_label} />
                    <input type="hidden" name="person_id" value={g.person_id} />
                    <button type="submit" className={cls as string}>{label as string}</button>
                  </form>
                ),
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
