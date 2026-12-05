from app.ingest.padron import Listed, match_speaker, parse_roster

ROSTER_TXT = (
    "2                              CÁMARA DE DIPUTADOS DE LA NACIÓN                Reunión 8ª\n"
    "     DIPUTADOS PRESENTES          MENEM, Martín                      AVICO, Belén\n"
    "BENEGAS LYNCH, Bertie             GARCÍA, Álvaro                     GARCÍA, Carlos\n"
    "MARTÍNEZ, Germán Pedro            DEL PLÁ, Romina\n"
    "        AUSENTES CON LICENCIA\n"
    "Borgatta, Alejandrina Belén       BORGATTA, Alejandrina\n"
    "                          SUMARIO\n"
    "ZZZ, No Cuenta\n"
)


def test_parse_roster():
    r = {p.slug: p for p in parse_roster(ROSTER_TXT)}
    assert r["benegas-lynch-bertie"].status == "presente"
    assert r["borgatta-alejandrina-belen"].status == "ausente_con_licencia"
    assert "zzz-no-cuenta" not in r
    assert r["del-pla-romina"].full_name == "DEL PLÁ Romina"


def test_match_speaker():
    roster = parse_roster(ROSTER_TXT)
    assert match_speaker("Benegas Lynch", "Sr. Benegas Lynch", None, roster)[1].given == "Bertie"
    assert match_speaker("Martínez (G. P.)", "Sr. Martínez (G. P.)", None, roster)[0] == "propuesto"
    roster2 = roster + [Listed("MARTÍNEZ", "Álvaro", "presente")]
    st, p, _ = match_speaker("Martínez (A.)", "Sr. Martínez (A.)", None, roster2)
    assert st == "propuesto" and p.given == "Álvaro"  # inicial sin tilde contra nombre con tilde
    st, p, note = match_speaker("García", "Sr. García", None, roster)
    assert st == "pendiente" and p is None and "ambiguo" in note
    st, p, _ = match_speaker("Borgatta", "Sra. Borgatta", None, roster)
    assert st == "propuesto" and p.given == "Alejandrina Belén"  # misma persona, dos grafías
    assert match_speaker("Pagán", "Sr. Secretario (Pagán)", "secretario", roster)[0] == "no_aplica"
    assert match_speaker("Menem", "Sr. Presidente (Menem)", "presidente", roster)[0] == "propuesto"
    assert match_speaker("X", "Sr. Jefe de Gabinete de Ministros", None, [Listed("X", "Y", "presente")])[0] == "no_aplica"
