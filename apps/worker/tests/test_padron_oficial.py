from datetime import date
from pathlib import Path

from app.ingest.padron_oficial import Padron, match_person, pick_vote, read_legislador, split_name

D = Path("/mnt/user-data/uploads/Downloads")


def _p():
    p = Padron()
    for pid, sur, giv, dist in [("HCDN1", "TAILHADE", "LUIS RODOLFO", "ciudad de buenos aires"),
                                ("HCDN2", "GUTIERREZ", "CARLOS MARIO", "cordoba"),
                                ("HCDN3", "GUTIERREZ", "CARLOS RAMIRO", "buenos aires"),
                                ("HCDN4", "GUTIERREZ", "RAMIRO", "buenos aires")]:
        p.names[pid] = (sur, giv)
        p.by_surname[sur.lower()].append(pid)
        p.districts[pid].add(dist)
    return p


def test_split_name():
    assert split_name("TAILHADE, RODOLFO") == ("tailhade", ["rodolfo"])
    assert split_name("TAILHADE Luis Rodolfo") == ("tailhade", ["luis", "rodolfo"])
    assert split_name("RODRÍGUEZ MACHADO Laura") == ("rodriguez machado", ["laura"])


def test_match_person():
    p = _p()
    assert match_person("TAILHADE, RODOLFO", set(), p) == "HCDN1"
    assert match_person("TAILHADE Luis Rodolfo", set(), p) == "HCDN1"
    assert match_person("GUTIERREZ, RAMIRO", {"buenos aires"}, p) == "HCDN4"          # exacto gana
    assert match_person("GUTIERREZ, CARLOS", {"cordoba"}, p) == "HCDN2"               # desempata el distrito
    assert match_person("GUTIERREZ, CARLOS", set(), p) is None                        # ambiguo: no adivina


def test_pick_vote():
    a = {"id": 1, "description": "O.D. 71 - LEY X. DICTAMEN DE MINORIA 2. ART. 3."}
    b = {"id": 2, "description": "O.D. 71 - LEY X. DICTAMEN DE MINORIA 2. ART. 4."}
    assert pick_vote([a, b], "O.D. 71 - LEY X. DICTAMEN DE MINORIA 2. ART. 4.")["id"] == 2
    assert pick_vote([a], "otra cosa")["id"] == 1
    assert pick_vote([], "x") is None


def test_archivo_real_de_estadisticas():
    f = D / "Estadística - TOURNIER, JOSE FEDERICO - Total.csv"
    if not f.exists():
        return
    name, rows = read_legislador(f)
    assert name == "TOURNIER, JOSE FEDERICO" and len(rows) > 300
    assert rows[-1][0].date() == date(2024, 8, 14)


def test_bloque_repetido_al_cambiar_de_mandato(tmp_path):
    from app.ingest.padron_oficial import read_padron
    head = "ID,APELLIDO,NOMBRE,GENERO,DISTRITO,INICIO,FIN,JURAMENTO,CESE,BLOQUE,BLOQUE_INICIO,BLOQUE_FIN\n"
    f = tmp_path / "diputados.csv"
    f.write_text(head
                 + "HCDN9,X,Y,F,BA,2021-12-10,2025-12-09,,,UXP,2025-12-10,2025-12-09\n"
                 + "HCDN9,X,Y,F,BA,2025-12-10,2029-12-09,,,UXP,2025-12-10,2029-12-09\n", encoding="utf-8")
    p = read_padron(f)
    assert p.blocs == {("HCDN9", "UXP", date(2025, 12, 10)): date(2029, 12, 9)}


def test_particulas_y_apostrofos():
    assert split_name("Del CERRO Gonzalo Pedro Antonio") == ("del cerro", ["gonzalo", "pedro", "antonio"])
    assert split_name("di TULLIO Juliana") == ("di tullio", ["juliana"])
    assert split_name("D'ALESSANDRO Marcelo Silvio") == ("d alessandro", ["marcelo", "silvio"])
