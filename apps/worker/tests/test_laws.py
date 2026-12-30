import pytest

from app.laws import law_name, law_name_problem, part_name


@pytest.mark.parametrize(("desc", "name"), [  # descripciones reales de actas de 2025 y 2026
    (("O.D. 661 - PRESUPUESTO GENERAL DE LA ADMINISTRACIÓN NACIONAL PARA EL EJERCICIO FISCAL CORRESPONDIENTE AL "
      "AÑO 2027. DICT. DE MAY. VOT. EN GRAL."), "Presupuesto 2027"),
    ("O.D. 1 - PRESUPUESTO GENERAL DE LA ADM. NACIONAL PARA EL E.F. CORRESP. AL AÑO 2026. DICT. DE MAY.",
     "Presupuesto 2026"),
    ("O.D. 447 - CÓDIGO PENAL. MODIF. SOBRE VANDALISMO RURAL. DICT. DE MAY. VOT. EN GRAL.",
     "Código Penal: modificación sobre vandalismo rural"),
    ("O.D. 84 - RÉGIMEN DE ZONA FRÍA. MODIFICACIÓN. DICT. DE MAY. VOT. EN GRAL.", "Cambios al régimen de zona fría"),
    ("O.D. 211 -  CARTA ORGÁNICA DEL BCRA. MODIFICACIÓN. DICT. DE MAY. VOT. EN GRAL.",
     "Cambios a la Carta Orgánica del BCRA"),
    ("O.D. 350 - MODIFICACIONES A LA LEY NACIONAL DE DISCAPACIDAD. VOT. EN GRAL.",
     "Cambios a la ley nacional de discapacidad"),
    ("O.D. 698 - REFORMA ELECTORAL INTEGRAL. DICTAMEN DE MAYORÍA. CAPÍTULO II.", "Reforma electoral integral"),
    ("O.D. 448 - LEY DE INVIOLABILIDAD DE LA PROPIEDAD PRIVADA. MODIF. DE LA LEY 21.499 Y LEY 24.374. DICT. DE MAY.",
     "Ley de inviolabilidad de la propiedad privada"),
    ("O.D. 21 - TRATADO DE EXTRADICIÓN ENTRE LA REP. ARGENTINA Y LA REP. DE CHILE. APROBACIÓN. VOT. EN GRAL. Y PART.",
     "Tratado de extradición con Chile"),
    (("O.D. 511 - ACUERDO DE TRANSF. DE LA FUNCIÓN JUD. EN MATERIA CRIMINAL Y CORRECCIONAL DE MENORES DEL ÁMBITO "
      "NACIONAL A LA C.A.B.A. VOT. EN GRAL Y PART."), "Traspaso de la justicia penal de menores a la Ciudad"),
    ("O.D. 4 - RÉGIMEN PENAL JUVENIL. ESTABLECIMIENTO. DICT. DE MAY. VOT. EN GRAL.", "Régimen penal juvenil"),
])
def test_law_name(desc, name):
    assert law_name(desc) == name and law_name_problem(name) is None


def test_law_name_problem():
    assert "más corto" in law_name_problem("x" * 61)
    assert "abreviatura" in law_name_problem("Régimen de prom. industrial")


def test_part_name():
    assert part_name("LEY. DICT. DE MAY. TÍTULO I. CAP. II.") == ("Título I, cap. II", "el título 1, capítulo 2")
    assert part_name("LEY. DICT. DE MAY. TÍTULO XXVI.") == ("Título XXVI", "el título 26")
    assert part_name("O.D. 6 - LEY. ART. 12. VOT. EN PART.") == ("Art. 12", "el artículo 12")
    assert part_name("LEY. VOT. EN PART.")[0] == "En particular"
