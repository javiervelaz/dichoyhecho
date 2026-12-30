"""Un voto corregido en el recinto no puede sostener un caso de otro tipo (Cisneros, acta 6068)."""

from datetime import UTC, datetime

from app.detect.blocs import detect_bloc_breaks, detect_general_vs_article, detect_tight_margins
from app.detect.cases import Candidate, corrected_votes, drop_corrected
from app.stories.generate import build_bloc_story

T = datetime(2026, 11, 27, 6, tzinfo=UTC)
NAMES = {i: f"DIP, {i}" for i in range(1, 30)} | {1: "CISNEROS, CARLOS"}


def vote(acta, desc, values):
    return {"vote_id": acta, "acta": acta, "voted_at": T, "description": desc, "official": True,
            "records": [{"person_id": p, "value": v, "bloc": "UxP"} for p, v in values.items()]}


def recinto(pid, vote_id, status="nuevo"):
    return Candidate("acta_recinto", f"acta_recinto:{pid}:9", pid, "t", "d", 0.9,
                     {"actas": [{"vote_id": vote_id}]} if status == "nuevo" else {}, status=status)


def test_descarta_a_quien_corrigio_su_voto():
    gral = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.", {1: "afirmativo"} | dict.fromkeys(range(2, 12), "negativo"))
    cap = vote(6069, "O.D. 661 - PRESUPUESTO. CAPÍTULO I.", dict.fromkeys(range(1, 12), "negativo"))
    cands = [recinto(1, 6068), *detect_bloc_breaks([gral], NAMES), *detect_general_vs_article([gral, cap], NAMES)]
    assert {c.kind for c in cands} == {"acta_recinto", "rompio_bloque", "general_particular"}
    kept, dropped = drop_corrected(cands, corrected_votes(cands, {}), {}, NAMES)
    assert [c.kind for c in kept] == ["acta_recinto"] and dropped == 2


def test_otra_persona_queda_con_aviso():
    gral = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.",
                {1: "afirmativo", 2: "afirmativo"} | dict.fromkeys(range(3, 13), "negativo"))
    cands = [recinto(1, 6068), *detect_bloc_breaks([gral], NAMES)]
    kept, dropped = drop_corrected(cands, corrected_votes(cands, {}), {}, NAMES)
    assert dropped == 1 and [c.person_id for c in kept] == [1, 2]
    assert kept[1].evidence["corrigieron"] == ["CISNEROS, CARLOS"] and "CISNEROS" in kept[1].detail
    story = build_bloc_story({"kind": kept[1].kind, "evidence": kept[1].evidence}, {"full_name": NAMES[2]})
    assert any("CISNEROS" in p for p in story["_pendiente"])


def test_corregir_otra_votacion_no_descarta():
    gral = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.", {1: "afirmativo"} | dict.fromkeys(range(2, 12), "negativo"))
    cands = [recinto(1, 7000), recinto(1, 6068, status="falta_datos"), *detect_bloc_breaks([gral], NAMES)]
    kept, dropped = drop_corrected(cands, corrected_votes(cands, {}), {}, NAMES)
    assert dropped == 0 and len(kept) == 3 and "corrigieron" not in kept[2].evidence


def test_persona_duplicada_se_compara_unificada():
    """El discurso puede estar vinculado a un duplicado (50) de la persona que votó (1)."""
    gral = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.", {1: "afirmativo"} | dict.fromkeys(range(2, 12), "negativo"))
    canonical = {50: 1}
    cands = [recinto(50, 6068), *detect_bloc_breaks([gral], NAMES)]
    kept, dropped = drop_corrected(cands, corrected_votes(cands, canonical), canonical, NAMES)
    assert dropped == 1 and [c.kind for c in kept] == ["acta_recinto"]


def test_sin_aviso_si_el_caso_no_nombra_a_quien_corrigio():
    otro = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.",
                {20: "negativo"} | dict.fromkeys(range(21, 30), "afirmativo"))
    cands = [recinto(1, 6068), *detect_bloc_breaks([otro], NAMES)]
    kept, dropped = drop_corrected(cands, corrected_votes(cands, {}), {}, NAMES)
    assert dropped == 0 and "corrigieron" not in kept[1].evidence


def test_margen_ajustado_lleva_aviso():
    v = vote(6068, "O.D. 661 - PRESUPUESTO. VOT. EN GRAL.",
             {1: "afirmativo", 2: "afirmativo", 3: "negativo", 4: "ausente", 5: "ausente"})
    cands = [recinto(1, 6068), *detect_tight_margins([v])]
    kept, dropped = drop_corrected(cands, corrected_votes(cands, {}), {}, NAMES)
    assert dropped == 0 and kept[1].evidence["corrigieron"] == ["CISNEROS, CARLOS"]
