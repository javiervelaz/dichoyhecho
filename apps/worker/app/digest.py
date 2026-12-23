"""Resumen diario (S4): los mejores candidatos del día, lo que falta bajar a mano y alertas, por Telegram.

Criterios de los candidatos (aprendizajes de métricas, 17/12/2026):
- casos de "Dijo / Votó", "Dijo / No votó" y "Acta / Recinto" con actas recientes (últimos 120 días);
- "Votó / Votó" solo por expediente (los de tema mezclan leyes distintas: necesitan revisión humana);
- una sola entrada por persona y no se repite a quien salió en un Short de los últimos 7 días.
"""

from __future__ import annotations

import html
from datetime import date, datetime
from zoneinfo import ZoneInfo

import asyncpg
import httpx

from .metrics.youtube import digest_lines as yt_digest_lines

KIND_LABEL = {"dijo_voto": "Dijo / Votó", "dijo_no_voto": "Dijo / No votó", "acta_recinto": "Acta / Recinto",
              "voto_voto": "Votó / Votó", "cambio_banca": "Cambio de banca", "rompio_bloque": "Rompió con su bloque",
              "general_particular": "En general / En particular", "bloque_partido": "Bloque partido",
              "margen_ajustado": "Margen ajustado"}
KIND_WEIGHT = {"dijo_voto": 0.3, "rompio_bloque": 0.3, "acta_recinto": 0.25, "general_particular": 0.25,
               "dijo_no_voto": 0.2, "bloque_partido": 0.2, "margen_ajustado": 0.2, "cambio_banca": 0.05}
CSV = "https://votaciones.hcdn.gob.ar/datos/votaciones/{period}-{reunion}-{number}.csv"


def rank(cands: list[dict], recent_people: set[int], today: date, n: int = 5) -> list[dict]:
    """Ordena por puntaje + peso del tipo + frescura; una entrada por persona."""
    out, seen = [], set(recent_people)
    def key(c):
        age = (today - c["last_date"]).days if c["last_date"] else 999
        return c["score"] + KIND_WEIGHT.get(c["kind"], 0) - min(age, 120) / 400
    for c in sorted(cands, key=key, reverse=True):
        who = c["person_id"] if c["person_id"] is not None else f"caso-{c['id']}"  # bloques y márgenes: sin persona
        if who in seen:
            continue
        if c["kind"] == "voto_voto":
            continue  # retirado el 23/12/2026
        if c["kind"] in ("bloque_partido", "margen_ajustado") and any(x["kind"] == c["kind"] for x in out):
            continue  # uno de cada tipo por resumen: son datos de una ley, no de una persona
        if not c["last_date"] or (today - c["last_date"]).days > 120:
            continue
        seen.add(who)
        out.append(c)
        if len(out) == n:
            break
    return out


def render(top: list[dict], pending_taqui: list[str], diffs: list[str], today: date,
           shorts: list[str] | None = None) -> str:
    e = html.escape
    lines = [f"<b>Dicho y Hecho · {today:%d/%m}</b>", "", "<b>Candidatos para el Short</b>"]
    if not top:
        lines.append("Sin candidatos nuevos que pasen los filtros. Ver el banco de casos.")
    for i, c in enumerate(top, 1):
        lines.append(f"{i}. [{e(KIND_LABEL.get(c['kind'], c['kind']))}] {e(c['title'])} (#{c['id']})")
        for a in c["actas"]:
            mark = "✅" if a["official"] else f"⬇️ <a href=\"{e(a['csv'])}\">CSV</a>"
            lines.append(f"   acta {a['acta']} ({a['fecha']}) {mark}")
    if pending_taqui:
        lines += ["", "<b>Taquigráficas por bajar</b> (índice de diarios de sesiones)"]
        lines += [f"• {e(p)}" for p in pending_taqui]
    if diffs:
        lines += ["", "<b>⚠️ Diferencias ArgentinaDatos / CSV oficial</b>"] + [f"• {e(d)}" for d in diffs]
    if shorts:
        lines += ["", "<b>Shorts a ~24 h</b> (YouTube)"] + [f"• {e(x)}" for x in shorts]
    else:
        lines += ["", "Recordatorio: métricas a 24 h del último Short."]
    return "\n".join(lines)


async def build(conn: asyncpg.Connection, today: date | None = None) -> dict[str, object]:
    today = today or datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    recent = {r["person_id"] for r in await conn.fetch(
        """SELECT person_id FROM case_candidates WHERE status IN ('usado', 'elegido')
           AND reviewed_at > now() - interval '7 days' AND person_id IS NOT NULL""")}
    rows = await conn.fetch("""
        SELECT c.id, c.kind, c.title, c.score, c.person_id, c.evidence ? 'tema' AS by_topic,
               (SELECT max((a->>'fecha')::date) FROM jsonb_array_elements(c.evidence->'actas') a) AS last_date
        FROM case_candidates c WHERE c.status = 'nuevo'""")
    top = rank([dict(r) for r in rows], recent, today)
    for c in top:
        acts = await conn.fetch("""
            SELECT v.hcdn_acta_id, v.period, v.reunion, v.acta_number, v.voted_at::date AS fecha,
                   v.official_verified_at IS NOT NULL AS official
            FROM case_candidates cc, jsonb_array_elements(cc.evidence->'actas') a
            JOIN votes v ON v.hcdn_acta_id = (a->>'acta')::int
            WHERE cc.id = $1 ORDER BY v.voted_at""", c["id"])
        c["actas"] = [{"acta": a["hcdn_acta_id"], "fecha": f"{a['fecha']:%d/%m/%Y}", "official": a["official"],
                       "csv": CSV.format(period=a["period"], reunion=a["reunion"], number=a["acta_number"])}
                      for a in acts]
    # sesiones con votaciones de los últimos 90 días y sin versión taquigráfica cargada
    pending = [f"p{r['period']}-r{r['reunion']} ({r['fecha']:%d/%m/%Y})" for r in await conn.fetch("""
        SELECT v.period, v.reunion, min(v.voted_at)::date AS fecha FROM votes v
        WHERE v.voted_at > now() - interval '90 days' AND v.period IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM sources s WHERE s.kind = 'version_taquigrafica'
                          AND s.external_id = 'p' || v.period || '-r' || lpad(v.reunion::text, 2, '0'))
        GROUP BY 1, 2 ORDER BY 3""")]
    diffs = [f"acta {r['hcdn_acta_id']}: {r['crosscheck_note']}" for r in await conn.fetch("""
        SELECT hcdn_acta_id, crosscheck_note FROM votes
        WHERE crosscheck_status = 'diferencia' AND crosscheck_at > now() - interval '2 days'""")]
    try:
        shorts = await yt_digest_lines(conn)
    except asyncpg.UndefinedTableError:
        shorts = []
    return {"text": render(top, pending, diffs, today, shorts), "shorts_24h": shorts, "candidatos": [c["id"] for c in top],
            "taquigraficas_pendientes": pending, "diferencias": diffs}


async def send_telegram(token: str, chat_id: str, text: str) -> None:
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": True})
        r.raise_for_status()


async def daily_digest(conn: asyncpg.Connection, token: str, chat_id: str) -> dict[str, object]:
    report = await build(conn)
    if token and chat_id:
        await send_telegram(token, chat_id, report["text"])
        report["enviado"] = True
    else:
        report["enviado"] = False
        report["aviso"] = "Falta TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en .env: el texto queda solo en el resultado del job."
    return report

