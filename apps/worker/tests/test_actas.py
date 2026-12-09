from pathlib import Path

from app.ingest.actas import check_totals, parse_sitemap, to_rows
from app.ingest.actas_pdf import read_acta

FIX = Path(__file__).parent / "fixtures" / "acta_online_6091.pdf"

INDEX = """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://votaciones.hcdn.gob.ar/sitemap-2026.xml</loc></sitemap>
</sitemapindex>"""
URLS = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://votaciones.hcdn.gob.ar/</loc></url>
  <url><loc>https://votaciones.hcdn.gob.ar/votacion/6091</loc><lastmod>2026-11-27</lastmod></url>
  <url><loc>https://votaciones.hcdn.gob.ar/votacion/6090</loc></url>
</urlset>"""


def test_sitemap_indice_y_urls():
    assert parse_sitemap(INDEX) == (["https://votaciones.hcdn.gob.ar/sitemap-2026.xml"], {})
    assert parse_sitemap(URLS) == ([], {6091: "2026-11-27", 6090: None})


def test_filas_normalizadas_y_totales():
    acta = read_acta(FIX)
    check_totals(acta)
    rows = to_rows(6091, acta)
    assert {r.value for r in rows} == {"afirmativo", "ausente"}
    assert rows[0].full_name == "AGUERO, GUILLERMO CESAR" and rows[0].person_ext_id is None
