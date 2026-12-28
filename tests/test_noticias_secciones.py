"""Secciones de noticias y alcance del redactor (Etapa 2, 28-dic-2026): entretenimiento, tecnología, cultura y eSports;
sin política ni sucesos. Estas pruebas no hablan con la red ni con el modelo."""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "scripts/news_sources.json").read_text())
NEWS_TS = (ROOT / "src/data/news.ts").read_text()
REDACTOR = (ROOT / "scripts/daily-news.py").read_text()
EXCLUIR = re.compile(CFG["excluir_regex"], re.I)

SECCIONES = dict(re.findall(r"\{ id: '([a-z]+)', slug: '([a-z0-9-]+)'", NEWS_TS))


def test_secciones_con_slug_unico_y_sin_chocar_con_notas():
    assert len(SECCIONES) == len(set(SECCIONES.values())) >= 6
    notas = {f.stem for f in (ROOT / "src/content/noticias").glob("*.md")}
    assert not (set(SECCIONES.values()) & notas), "una nota no puede tener la misma URL que una sección"


def test_el_redactor_solo_usa_secciones_que_existen():
    cats = re.findall(r"^    '([a-z]+)': \(", REDACTOR.split("CATS = {", 1)[1].split("}", 1)[0], re.M)
    assert cats and set(cats) <= set(SECCIONES)
    assert "geek" not in cats
    for f in CFG["feeds"]:
        assert f["cat"] in cats, f"{f['name']}: sección '{f['cat']}' no existe en el redactor"
        assert f["url"].startswith("https://")


def test_las_notas_usan_secciones_validas():
    validas = set(SECCIONES) | {"geek"}   # 'geek' es el id viejo; catOf lo resuelve
    for f in (ROOT / "src/content/noticias").glob("*.md"):
        m = re.search(r'^category:\s*"(\w+)"', f.read_text(), re.M)
        assert not m or m.group(1) in validas, f.name


def test_fuera_politica_y_sucesos():
    fuera = [
        "Hombre mata a una mujer y tres niños en Florida",
        "Arrestado el sospechoso del tiroteo en Bayamón",
        "Muere actor de Yellowstone a los 80 años",
        "Yellowstone Actor Marlin Southerland Dies at 80",
        "Trump Launches Military Strike on Cuba",
        "MVC y PIP buscan fortalecer la Alianza",
        "La gobernadora firma presupuesto",
        "Accidente en la PR-52 deja dos heridos",
        "Senado aprueba medida sobre estadidad",
        "Rapper found dead in hotel room",
        "Singer passed away at 90",
    ]
    for t in fuera:
        assert EXCLUIR.search(t), t


def test_no_se_lleva_noticias_buenas():
    dentro = [
        "Harry Potter mejora la escena del Sombrero Seleccionador",
        "Kingdom Hearts 4 confirma lanzamiento en 2027",
        "'The Daughter', body horror film, now shooting in Taipei",
        "Película boricua 'Braided (Trenzadas)' competirá en Sundance 2027",
        "Fatal Fury: City of the Wolves recibe nuevo luchador",
        "Bad Bunny anuncia nuevas fechas de su gira",
        "Twitch cambia las reglas de monetización para creadores",
        "Assassin's Creed Shadows llega a Switch 2",
        "Puerto Rico Comic Con anuncia invitados",
    ]
    for t in dentro:
        assert not EXCLUIR.search(t), (t, EXCLUIR.search(t).group(0))


def _eventos():
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_eventos", ROOT / "scripts/update-eventos.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def test_eventos_lista_aprobada():
    m = _eventos()
    casos = {
        "Puerto Rico Comic Con 2027": "convenciones", "Caribbean Gamic Expo|Cosplay, TCG y cómics": "convenciones",
        "Torneo de Tekken 8 con premios": "convenciones", "PR eBaseball Championship|MLB The Show 26": "convenciones",
        "Festival de Cine Internacional de San Juan": "cine", "Fiestas Patronales de Aibonito": "cultura",
        "Festival de las Flores": "cultura", "Concierto de Video Games Live": "musica", "Hackatón de IA en Mayagüez": "tecnologia",
        "Anime Locker League Cup|League Cup (TCG)": None, "Pokémon TCG — Prerelease": None, "Misa y festival de la parroquia": None,
        "Caravana del PNP": None, "Cumpleaños privado": None, "Feria de empleo": None,
    }
    for txt, esperado in casos.items():
        nombre, _, detalle = txt.partition("|")
        assert m.tipo_de({"nombre": nombre, "detalle": detalle}) == esperado, txt
    ts = (ROOT / "src/data/eventos.ts").read_text()
    bloque = ts.split("export const TIPOS", 1)[1].split("];", 1)[0]
    assert sorted(re.findall(r"\{ id: '([a-z]+)', label:", bloque)) == sorted(m.TIPOS), "los tipos de la página y del script deben ser los mismos"


def test_eventos_propios_sin_fuente_no_entran():
    m = _eventos()
    from datetime import date
    base = {"inicio": "2099-01-01", "fin": "2099-01-02", "lugar": "", "municipio": "", "confirmado": True, "fuente_nombre": "x"}
    sin = {**base, "nombre": "Puerto Rico Comic Con 2099", "fuente_url": ""}
    con = {**base, "nombre": "Puerto Rico Comic Con 2100", "fuente_url": "https://example.com"}
    salida = m.combinar([], [sin, con], date(2098, 1, 1))
    assert [e["nombre"] for e in salida] == ["Puerto Rico Comic Con 2100"] and salida[0]["tipo"] == "convenciones"
