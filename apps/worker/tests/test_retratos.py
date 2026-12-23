from app.retratos import image_kind, valid_name


def test_nombres_validos():
    assert valid_name("schiaretti-juan.png")
    assert valid_name("de-la-rosa-maria-graciela.png")
    for bad in ("../x.png", "Schiaretti.png", "juan.jpg", "a--b.png", "a/b.png", "nuñez.png", ".png"):
        assert not valid_name(bad), bad


def test_firma_de_imagen():
    assert image_kind(b"\x89PNG\r\n\x1a\n...") == "png"
    assert image_kind(b"\xff\xd8\xff\xe0...") == "jpeg"
    assert image_kind(b"RIFF\x00\x00\x00\x00WEBPVP8") == "webp"
    assert image_kind(b"<svg>") is None
