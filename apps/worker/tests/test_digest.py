from datetime import date

from app.digest import rank, render

T = date(2026, 12, 19)


def c(id, kind, person, score=0.6, last=date(2026, 12, 17), by_topic=False):
    return {"id": id, "kind": kind, "title": f"caso {id}", "score": score, "person_id": person,
            "last_date": last, "by_topic": by_topic}


def test_rank_filtra_y_diversifica():
    cands = [
        c(1, "voto_voto", 10, 0.9, by_topic=True),          # tema: afuera
        c(2, "dijo_voto", 11, 0.8),
        c(3, "dijo_voto", 11, 0.7),                          # misma persona: afuera
        c(4, "dijo_no_voto", 12, 0.6, last=date(2024, 5, 1)),  # viejo: afuera
        c(5, "acta_recinto", 13, 0.6),
        c(6, "dijo_no_voto", 14, 0.6),                       # salió hace poco: afuera
    ]
    assert [x["id"] for x in rank(cands, recent_people={14}, today=T)] == [2, 5]


def test_render_marca_csv_pendiente_y_escapa():
    top = [{**c(2, "dijo_voto", 11), "title": "A <b> & B", "actas": [
        {"acta": 6118, "fecha": "17/12/2026", "official": True, "csv": "x"},
        {"acta": 6119, "fecha": "17/12/2026", "official": False, "csv": "https://v/144-13-21.csv"}]}]
    txt = render(top, ["p144-r13 (16/12/2026)"], [], T)
    assert "A &lt;b&gt; &amp; B" in txt and "✅" in txt and "144-13-21.csv" in txt and "p144-r13" in txt
