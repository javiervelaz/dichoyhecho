from app.ingest.taquigrafia_pdf import parse_header, parse_speeches

SAMPLE = (
    "                VERSIÓN TAQUIGRÁFICA PROVISORIA\n"
    "          11° REUNIÓN – 8° Sesión Ordinaria (Especial)\n"
    "                    26 DE NOVIEMBRE DE 2026\n\f"
    "                                                               2\n"
    "                      -1-\n"
    "        IZAMIENTO DE LA BANDERA NACIONAL\n"
    "Sr. Presidente (Menem).- Queda abierta la sesión.\n"
    "          Invito al señor diputado a izar la bandera. (Aplausos.)\n"
    "\n"
    "                          - Puestos de pie los señores\n"
    "                            diputados, se iza la bandera.\n"
    "\n"
    "                    -2-\n"
    "      PRESUPUESTO GENERAL\n"
    "Sra. Del   Plá.- Señor presidente: no vamos a\n"
    "acompañar   este   presupuesto.\n"
    "Sr.   Secretario  (Pagán).- Se va a votar.\n"
)


def test_parse_speeches():
    s = parse_speeches(SAMPLE)
    assert [x.speaker_label for x in s] == ["Sr. Presidente (Menem)", "Sra. Del Plá",
                                            "Sr. Secretario (Pagán)"]
    assert s[0].speaker_role == "presidente" and s[0].speaker_name == "Menem"
    assert s[0].text == "Queda abierta la sesión. Invito al señor diputado a izar la bandera. (Aplausos.)"
    assert s[0].section == "IZAMIENTO DE LA BANDERA NACIONAL" and s[0].page == 2
    assert s[1].text == "Señor presidente: no vamos a acompañar este presupuesto."
    assert s[1].section == "PRESUPUESTO GENERAL" and s[1].speaker_role is None
    assert s[2].speaker_role == "secretario" and s[2].speaker_name == "Pagán"


def test_parse_header():
    h = parse_header(SAMPLE, "version-taquigrafica-p144-r11.pdf")
    assert h.external_id == "p144-r11" and h.date == "2026-11-26"
    assert h.title.startswith("11° REUNIÓN")


DIARIO = (
    "REPÚBLICA\nARGENTINA\nDIARIO DE SESIONES\nCÁMARA DE DIPUTADOS DE LA NACIÓN\n"
    "8ª REUNIÓN – EXPRESIONES EN MINORÍA\nOCTUBRE 15 DE 2026\nPERÍODO 144º\n\f"
    "4\n\nCÁMARA DE DIPUTADOS DE LA NACIÓN\n"
    "HOMENAJE A LA MEMORIA DE NORBERTO\nDI PRÓSPERO\n"
    "Sr. Presidente (Menem). – La Presidencia invita\na guardar un minuto de silencio.\n"
    "–Puestos de pie los señores diputados, guar-\ndan un minuto de silencio.\n"
    "Sra. Moreau. – Señor presidente: Norberto escu-\nchaba el reclamo.\n"
    "Reunión 8ª\n"
    "Defendía los derechos de los trabajadores.\n"
)


def test_parse_diario():
    from app.ingest.taquigrafia_pdf import parse_diario
    s = parse_diario(DIARIO)
    assert [x.speaker_label for x in s] == ["Sr. Presidente (Menem)", "Sra. Moreau"]
    assert s[0].section == "HOMENAJE A LA MEMORIA DE NORBERTO DI PRÓSPERO"
    assert s[0].text == "La Presidencia invita a guardar un minuto de silencio."
    assert s[1].text == ("Señor presidente: Norberto escuchaba el reclamo. "
                         "Defendía los derechos de los trabajadores.")
    h = parse_header(DIARIO, "version-taquigrafica-p144-r06.pdf")
    assert (h.external_id, h.date) == ("p144-r08", "2026-10-15")  # manda la portada


def test_separador_con_raya():
    text = ("Sr. Lousteau.- La economía no crece. (Aplausos.)\n"
            "Sr. Presidente (Menem).– Tiene la palabra la señora diputada Olmos.\n"
            "Sra. Olmos.— Señor presidente: gracias.\n")
    s = parse_speeches(text)
    assert [x.speaker_label for x in s] == ["Sr. Lousteau", "Sr. Presidente (Menem)", "Sra. Olmos"]
    assert s[0].text == "La economía no crece. (Aplausos.)"


def test_diario_separador_guion():
    from app.ingest.taquigrafia_pdf import parse_diario
    text = ("portada\f"
            "Sr. Presidente (Menem). – Tiene la palabra el señor\ndiputado Paulón.\n"
            "Sr. Paulón.- Señor presidente: gracias.\n")
    s = parse_diario(text)
    assert [x.speaker_label for x in s] == ["Sr. Presidente (Menem)", "Sr. Paulón"]


def test_orador_a_mitad_de_renglon():
    from app.ingest.taquigrafia_pdf import embedded_speakers, parse_diario, split_inline_speakers
    text = ("portada\f"
            "Sr. Leiva. – ¡¿De dónde sacó la plata?! Sr. Jefe de Gabinete de Ministros de la Nación. –\n"
            "Además, intervino la Dirección Nacional.\n")
    s = parse_diario(split_inline_speakers(text))
    assert [x.speaker_label for x in s] == ["Sr. Leiva", "Sr. Jefe de Gabinete de Ministros de la Nación"]
    assert s[0].text == "¡¿De dónde sacó la plata?!" and embedded_speakers(s) == []


def test_orador_a_mitad_de_renglon_con_nombre_en_dos_renglones():
    from app.ingest.taquigrafia_pdf import embedded_speakers, parse_diario, split_inline_speakers
    text = ("portada\f"
            "Sr. Leiva. – ¡¿De dónde sacó la plata?! Sr. Jefe de Gabinete de Ministros de la\n"
            "Nación. – Además, intervino la Dirección Nacional.\n")
    s = parse_diario(split_inline_speakers(text))
    assert [x.speaker_label for x in s] == ["Sr. Leiva", "Sr. Jefe de Gabinete de Ministros de la Nación"]
    assert s[1].text == "Además, intervino la Dirección Nacional." and embedded_speakers(s) == []


def test_orador_partido_al_comienzo_de_renglon():
    from app.ingest.taquigrafia_pdf import embedded_speakers, parse_diario, split_inline_speakers
    text = ("portada\f"
            "Sr. Leiva. – ¡¿De dónde sacó la plata?!\n"
            "–Varios señores diputados hablan a la vez.\n\n"
            "Sr. Jefe de Gabinete de Ministros de la\n"
            "Nación. – Además, intervino la Dirección Nacional.\n")
    s = parse_diario(split_inline_speakers(text))
    assert [x.speaker_label for x in s] == ["Sr. Leiva", "Sr. Jefe de Gabinete de Ministros de la Nación"]
    assert s[0].text == "¡¿De dónde sacó la plata?!" and embedded_speakers(s) == []
