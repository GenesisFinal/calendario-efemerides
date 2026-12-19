#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Clasificador determinista de efemérides:
  - 10 áreas temáticas (multi-etiqueta: 1 a 2 por efeméride)
  - 3 ámbitos geográficos (ar / latam / mundo)
  - Extracción robusta del año histórico (incluyendo a. C.)
  - Soporte para overrides manuales (data/overrides.json)
"""
from __future__ import annotations

import re
from typing import Any

AREAS_DEF: list[dict[str, str]] = [
    {"id": "historia", "emoji": "🏛️", "label": "Historia y Política", "short": "Historia"},
    {"id": "economia", "emoji": "💵", "label": "Economía, Finanzas y Empresas", "short": "Economía"},
    {"id": "ciencia", "emoji": "🔬", "label": "Ciencia, Matemática y Medicina", "short": "Ciencia"},
    {"id": "tecnologia", "emoji": "💻", "label": "Tecnología, Espacio e Industria", "short": "Tecnología"},
    {"id": "deportes", "emoji": "⚽", "label": "Deportes", "short": "Deportes"},
    {"id": "musica", "emoji": "🎵", "label": "Música", "short": "Música"},
    {"id": "cine_medios", "emoji": "🎬", "label": "Cine, TV y Medios", "short": "Cine y Medios"},
    {"id": "literatura_arte", "emoji": "📚", "label": "Literatura, Arte y Filosofía", "short": "Arte y Letras"},
    {"id": "derecho_sociedad", "emoji": "⚖️", "label": "Derecho, Sociedad y Educación", "short": "Derecho y Soc."},
    {"id": "catastrofes_crimen", "emoji": "✈️", "label": "Catástrofes, Crímenes y Misterios", "short": "Catástrofes"},
]

AMBITOS_DEF: list[dict[str, str]] = [
    {"id": "ar", "emoji": "🇦🇷", "label": "Argentina"},
    {"id": "latam", "emoji": "🌎", "label": "Latinoamérica"},
    {"id": "mundo", "emoji": "🌍", "label": "Mundo"},
]

_ACCENT_TRANS = str.maketrans(
    "áéíóúàèìòùäëïöüâêîôûñçÁÉÍÓÚÀÈÌÒÙÄËÏÖÜÂÊÎÔÛÑÇ",
    "aeiouaeiouaeiouaeiouncAEIOUAEIOUAEIOUAEIOUNC",
)


def normalize_text(text: str) -> str:
    t = (text or "").translate(_ACCENT_TRANS).lower()
    t = re.sub(r"\s+", " ", t).strip()
    return t


def override_key(mmdd: str, title: str) -> str:
    clean = normalize_text(title)
    clean = re.sub(r"[^a-z0-9\s]", "", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    return f"{mmdd}::{clean}"


# ---------------------------------------------------------------------------
# Extracción de año histórico
# ---------------------------------------------------------------------------
def extract_year(title: str, paragraphs: list[str]) -> tuple[int | None, str]:
    """Devuelve (year_num, year_label). Ej: (-153, '153 a. C.') o (1986, '1986')."""
    t = title or ""
    p0 = (paragraphs[0] if paragraphs else "") or ""
    # Tomar primeras 2-3 oraciones de p0 para evitar confundir con fechas de muerte/referencias tardías
    p0_sentences = re.split(r"(?<=[.!?])\s+", p0)
    lead = " ".join(p0_sentences[:3])

    def _search_in(text: str) -> tuple[int | None, str]:
        if not text:
            return None, ""
        # 1) Años antes de Cristo (a. C., a.C., a. de C., BCE)
        m_bc = re.search(
            r"\b(\d{1,4})\s*(?:a\.\s*de\s*c\.?|a\.\s*c\.?|ac\b|bce\b)",
            text,
            flags=re.IGNORECASE,
        )
        if m_bc:
            yr = int(m_bc.group(1))
            if 1 <= yr <= 4000:
                return -yr, f"{yr} a. C."

        # 2) Año entre paréntesis en el título: "(1986)"
        m_par = re.search(r"\((\d{3,4})\)", text)
        if m_par:
            yr = int(m_par.group(1))
            if 100 <= yr <= 2026:
                return yr, str(yr)

        # 3) Patrón de fecha española completa: "de <mes> de 1986" / "del 1986"
        m_full = re.search(
            r"\bde\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            r"septiembre|setiembre|octubre|noviembre|diciembre)\s+(?:de|del)\s+(\d{3,4})\b",
            text,
            flags=re.IGNORECASE,
        )
        if m_full:
            yr = int(m_full.group(1))
            if 100 <= yr <= 2026:
                return yr, str(yr)

        # 4) "en 1986", "de 1986", "del año 1986", "desde 1986", "hasta 1986"
        for m_ctx in re.finditer(
            r"\b(?:en|de|del|ano|año|hacia|desde|entre)\s+(?:el\s+ano\s+|el\s+año\s+)?(\d{3,4})\b",
            text,
            flags=re.IGNORECASE,
        ):
            # Evitar falsos positivos: "ley 20631", "2026 metros", "1986 personas", "1500 dolares"
            yr = int(m_ctx.group(1))
            if not (300 <= yr <= 2026):
                continue
            start = max(0, m_ctx.start() - 12)
            end = min(len(text), m_ctx.end() + 18)
            before = text[start:m_ctx.start()].lower()
            after = text[m_ctx.end():end].lower()
            if re.search(r"\b(ley|decreto|resolucion|resolución|articulo|artículo|pagina|página|numero|número|n°|nro\.?|km|m|kg)\s*$", before):
                continue
            if re.match(r"^\s*(?:metros|km|kilometros|kilómetros|dolares|dólares|pesos|euros|soldados|personas|muertos|victimas|víctimas|habitantes|anos|años|dias|días|millones|mil|ejemplares|discos|copias|votos|autos|barcos|aviones|toneladas|puntos|goles|partidos)\b", after):
                continue
            if re.match(r"^\.\d", after):  # evitar 1.500 o 26.618
                continue
            return yr, str(yr)

        # 5) Fallback: año suelto de 4 dígitos 1000..2026 que no sea ley/cantidad/decimal
        for m_any in re.finditer(r"(?<![.\d])(\d{4})(?![.\d])", text):
            yr = int(m_any.group(1))
            if not (1000 <= yr <= 2026):
                continue
            before = text[max(0, m_any.start() - 14):m_any.start()].lower()
            after = text[m_any.end():min(len(text), m_any.end() + 18)].lower()
            if re.search(r"\b(ley|decreto|resolucion|resolución|vuelo|apollo|apolo|articulo|artículo|n°|nro\.?|num\.?)\s*$", before):
                continue
            if re.match(r"^\s*(?:metros|km|kilometros|kilómetros|dolares|dólares|pesos|euros|soldados|personas|muertos|victimas|víctimas|habitantes|anos|años|dias|días|millones|mil|ejemplares|discos|copias|votos|toneladas|puntos|goles|partidos|minutos|horas|kcal|hz|mw|gw|mb|gb)\b", after):
                continue
            return yr, str(yr)

        return None, ""

    yr, label = _search_in(t)
    if yr is not None:
        return yr, label
    yr, label = _search_in(lead)
    if yr is not None:
        return yr, label
    # Último intento sobre todo p0
    return _search_in(p0)


# ---------------------------------------------------------------------------
# Señales por emoji y por palabras clave / frases
# ---------------------------------------------------------------------------
EMOJI_SIGNALS: dict[str, dict[str, float]] = {
    "deportes": {
        "⚽": 4.0, "🏀": 4.0, "🎾": 4.0, "🥊": 4.0, "🏎": 4.0, "🏁": 3.5, "🏆": 3.0,
        "🥇": 3.0, "🥈": 2.5, "🥉": 2.5, "🏅": 2.5, "🏈": 4.0, "⚾": 4.0, "🏉": 4.0,
        "🏐": 4.0, "🚴": 4.0, "🏊": 4.0, "⛷": 4.0, "⛳": 4.0, "🥋": 3.5, "🏹": 3.5,
        "🤺": 3.5, "♟": 3.5, "🏟": 2.5, "🥅": 3.5, "👹": 1.2, "🔵": 0.6,
    },
    "musica": {
        "🎵": 4.0, "🎶": 4.0, "🎸": 4.0, "🎹": 4.0, "🎤": 3.8, "🎼": 4.0, "🎷": 4.0,
        "🎺": 4.0, "🥁": 4.0, "🎻": 4.0, "🎧": 3.2, "💿": 3.5, "📀": 3.0, "📻": 1.8,
        "🎙": 1.5,
    },
    "cine_medios": {
        "🎬": 4.0, "🎥": 4.0, "📺": 4.0, "🎞": 4.0, "🍿": 4.0, "📰": 3.8, "🎙": 2.2,
        "📻": 2.4, "📡": 1.8, "📷": 1.8, "📹": 3.0, "🎭": 1.5, "🗞": 3.8,
    },
    "literatura_arte": {
        "📚": 3.8, "📖": 3.8, "✍": 3.5, "🖋": 3.5, "🪶": 3.2, "🎨": 4.0, "🖼": 3.8,
        "🗿": 3.5, "🎭": 2.8, "🏛": 0.4, "📜": 1.8, "🧠": 1.2, "🤔": 1.5, "💭": 1.2,
        "📕": 3.5, "📘": 3.2, "📙": 3.2,
    },
    "ciencia": {
        "🔬": 4.0, "🧬": 4.0, "⚛": 4.0, "🧪": 4.0, "🔭": 3.8, "🧠": 2.8, "🩺": 4.0,
        "💉": 4.0, "💊": 3.8, "🦠": 4.0, "🏥": 3.0, "❤": 0.5, "📐": 3.8, "∑": 4.0,
        "π": 4.0, "🌍": 0.3, "☄": 3.0, "🌋": 1.0, "🦴": 3.2, "🦖": 3.5, "🧮": 3.5,
    },
    "tecnologia": {
        "💻": 4.0, "🖥": 4.0, "📱": 4.0, "🌐": 3.5, "🚀": 4.0, "🛰": 4.0, "🛸": 3.0,
        "🚂": 3.8, "🚄": 3.8, "⚡": 2.2, "🔌": 3.5, "💡": 3.5, "⚙": 3.5, "🔧": 3.2,
        "🏭": 3.5, "🤖": 4.0, "📡": 2.8, "📞": 3.8, "☎": 3.8, "✈": 1.5, "🚢": 1.5,
        "🚗": 2.8, "🌉": 3.2, "🏗": 2.8, "🗼": 2.5, "🌙": 2.2, "🔋": 3.5, "🖨": 3.5,
        "☢": 2.2, "📷": 1.8,
    },
    "economia": {
        "💵": 4.0, "💶": 4.0, "💷": 4.0, "💴": 4.0, "💰": 4.0, "💳": 4.0, "📈": 4.0,
        "📉": 4.0, "🏦": 4.0, "💹": 4.0, "🧾": 3.8, "🪙": 4.0, "📊": 3.0, "💼": 2.8,
        "🛢": 3.2, "⛏": 2.2, "🤝": 1.0, "💎": 2.0, "🏪": 2.5, "🛒": 2.5,
    },
    "derecho_sociedad": {
        "⚖": 4.0, "🎓": 4.0, "🏫": 3.8, "🗳": 2.5, "📜": 1.8, "🏳": 1.8, "♀": 2.8,
        "✊": 2.5, "🕊": 1.8, "🗽": 2.0, "👥": 1.5, "⛪": 2.0, "✝": 2.0, "✡": 1.8,
        "☪": 1.8, "🙏": 1.5, "❤": 0.4, "🩺": 1.0, "👩‍": 2.2,
    },
    "catastrofes_crimen": {
        "💥": 3.8, "🔥": 3.8, "🌊": 2.2, "🌋": 3.2, "⚠": 2.8, "☠": 3.8, "💀": 3.2,
        "🚨": 3.5, "🕵": 3.8, "🔫": 3.5, "💣": 3.2, "🪓": 3.5, "🚢": 1.2, "✈": 1.2,
        "🌪": 3.8, "☄": 2.0, "🧊": 2.0, "🩸": 3.2, "🔒": 2.0, "🚔": 3.5, "⛓": 2.5,
    },
    "historia": {
        "🏛": 2.4, "👑": 3.2, "⚔": 3.5, "🛡": 3.2, "🏴": 2.0, "🚩": 2.5, "🎗": 1.5,
        "⚜": 2.6, "🎖": 2.8, "🔔": 2.2, "🗺": 2.8, "🧭": 2.6, "⚓": 1.8, "🏰": 3.0,
        "🗳": 2.0, "🤝": 1.6, "🕊": 1.6, "🪖": 3.5,
    },
}

# Cada entrada: (texto_normalizado, peso)
# Si comienza con "=" se busca con match exacto por palabra \b...\b; si tiene espacios, por frase.
KEYWORD_RULES: dict[str, list[tuple[str, float]]] = {
    "deportes": [
        ("futbol", 3.2), ("football", 2.8), ("copa del mundo", 4.0), ("mundial de futbol", 4.2),
        ("mundial de clubes", 4.2), ("copa mundial", 4.0), ("campeonato mundial", 3.8),
        ("titulo mundial", 3.8), ("subcampeon mundial", 3.8), ("record mundial", 3.0),
        ("copa america", 4.0), ("copa libertadores", 4.2), ("copa intercontinental", 4.2),
        ("champions league", 4.0), ("balon de oro", 4.2), ("bota de oro", 3.8), ("sextete", 4.0),
        ("gol", 2.0), ("goles", 2.0), ("goleada", 3.2), ("hat-trick", 3.5), ("penal", 2.0),
        ("arquero", 3.0), ("delantero", 3.0), ("dt", 1.8), ("director tecnico", 2.6),
        ("seleccion argentina", 3.8), ("clasico rosarino", 4.2), ("superclasico", 4.2),
        ("boca juniors", 3.8), ("river plate", 3.8), ("club atletico independiente", 4.2), ("racing club", 3.6),
        ("san lorenzo de almagro", 4.0), ("club atletico huracan", 4.0), ("velez sarsfield", 2.2), ("estudiantes de la plata", 3.6),
        ("gimnasia y esgrima", 3.2), ("rosario central", 3.8), ("newell's", 3.8), ("newells", 3.8),
        ("argentinos juniors", 3.8), ("club atletico lanus", 3.8), ("banfield", 1.8), ("ferro carril oeste", 2.8),
        ("bombonera", 4.0), ("monumental", 2.2), ("estadio", 2.8), ("maradona", 4.2), ("messi", 4.2),
        ("pele", 3.6), ("di stefano", 3.6), ("cruyff", 3.8), ("zidane", 3.8), ("ronaldo", 3.6),
        ("palomita", 3.5), ("chilena", 1.8), ("boxeo", 4.0), ("boxeador", 4.0), ("pugil", 4.0),
        ("tricampeon", 3.8), ("campeon mundial", 3.2), ("campeon olimpico", 4.0), ("peso pesado", 3.5),
        ("monzon", 3.6), ("locche", 3.8), ("coggi", 3.8), ("muhammad ali", 4.0), ("tyson", 3.8),
        ("formula 1", 4.2), ("f1", 3.5), ("gran premio", 2.8), ("fangio", 4.0), ("ayrton senna", 4.2),
        ("reutemann", 3.8), ("automovilismo", 3.8), ("turismo carretera", 4.0), ("rally", 3.2),
        ("juegos olimpicos", 4.2), ("olimpico", 3.0), ("olimpiada", 3.2), ("medalla de oro", 3.6),
        ("tenis", 3.8), ("tenista", 3.8), ("wimbledon", 4.0), ("roland garros", 4.0), ("us open", 3.8),
        ("guillermo vilas", 4.2), ("sabatini", 3.8), ("del potro", 3.8), ("copa davis", 4.0),
        ("basquet", 3.8), ("baloncesto", 3.8), ("nba", 4.0), ("ginobili", 4.0), ("nfl", 4.0),
        ("super bowl", 4.0), ("rugby", 4.0), ("pumas", 2.4), ("beisbol", 4.0), ("ciclismo", 3.8),
        ("tour de france", 4.0), ("natacion", 3.5), ("atletismo", 3.5), ("maraton", 2.6),
        ("ajedrez", 3.8), ("ajedrecista", 3.8), ("kasparov", 4.0), ("fischer", 3.0), ("golf", 3.6),
        ("hockey", 3.6), ("leonas", 3.2), ("voley", 3.8), ("polo", 2.5), ("club atletico", 3.6),
        ("campeonato", 2.4), ("torneo", 2.0), ("deportista", 3.2), ("deporte", 2.6), ("record mundial", 3.0),
        ("nba", 3.5), ("fifa", 3.5), ("afa", 3.0), ("coi", 2.5), ("esgrima", 3.5), ("arqueria", 3.5),
        ("vela", 1.2), ("remo", 2.2), ("judo", 3.6), ("karate", 3.6), ("gimnasia artistica", 3.8),
    ],
    "musica": [
        ("musica", 2.6), ("musico", 3.0), ("musical", 2.4), ("banda", 2.2), ("banda de rock", 4.0),
        ("rock", 2.8), ("rock nacional", 4.0), ("pop", 2.0), ("jazz", 3.5), ("blues", 3.5),
        ("tango", 3.8), ("folklore", 3.5), ("folclore", 3.5), ("cumbia", 3.5), ("salsa", 3.2),
        ("bolero", 3.5), ("regueton", 3.5), ("reggae", 3.5), ("heavy metal", 3.8), ("punk", 3.2),
        ("rap", 2.5), ("hip hop", 3.5), ("opera", 3.5), ("sinfonia", 3.8), ("sinfonica", 3.5),
        ("orquesta", 3.2), ("filarmonica", 3.5), ("concierto", 2.8), ("recital", 3.8), ("gira", 2.0),
        ("album", 3.8), ("disco", 2.8), ("discos vendidos", 3.8), ("single", 3.2), ("sencillo", 2.6),
        ("cancion", 3.4), ("canciones", 3.2), ("hit", 1.8), ("compositor", 3.5), ("cantante", 3.6),
        ("cantautor", 3.8), ("cantautora", 3.8), ("vocalista", 3.8), ("guitarrista", 3.8),
        ("baterista", 3.8), ("bajista", 3.8), ("pianista", 3.8), ("violinista", 3.8), ("bandoneon", 4.0),
        ("guitarra", 2.6), ("piano", 2.4), ("violin", 2.6), ("sello discografico", 4.0), ("grammy", 3.8),
        ("festival de cosquin", 4.0), ("woodstock", 4.0), ("live aid", 4.0), ("billboard", 3.8),
        ("soda stereo", 4.4), ("cerati", 4.2), ("seru giran", 4.4), ("charly garcia", 4.4),
        ("spinetta", 4.4), ("sui generis", 4.4), ("patricio rey", 4.2), ("redonditos", 4.2),
        ("indio solari", 4.2), ("sumo", 2.5), ("virus", 1.2), ("fito paez", 4.2), ("calamaro", 4.0),
        ("piazzolla", 4.4), ("gardel", 4.4), ("atahualpa yupanqui", 4.4), ("mercedes sosa", 4.2),
        ("leo dan", 4.0), ("sandro", 3.8), ("palito ortega", 4.0), ("serra lima", 4.0),
        ("the beatles", 4.4), ("beatles", 4.2), ("john lennon", 4.2), ("mccartney", 4.0),
        ("rolling stones", 4.2), ("queen", 3.2), ("freddie mercury", 4.2), ("pink floyd", 4.4),
        ("led zeppelin", 4.4), ("david bowie", 4.2), ("michael jackson", 4.2), ("elvis presley", 4.2),
        ("bob dylan", 4.0), ("madonna", 3.8), ("edith piaf", 4.2), ("sinatra", 4.0),
        ("mozart", 4.2), ("beethoven", 4.2), ("bach", 3.6), ("chopin", 4.2), ("vivaldi", 4.2),
        ("verdi", 4.0), ("tchaikovsky", 4.2), ("stravinsky", 4.2), ("debussy", 4.2), ("pugliese", 4.0),
        ("troilo", 4.0), ("horacio guarany", 4.0), ("discografia", 4.0), ("estreno de el condor pasa", 4.2),
        ("audicion", 2.4), ("melodia", 2.8), ("himno", 2.0), ("zarzuela", 3.6),
    ],
    "cine_medios": [
        ("cine", 3.2), ("pelicula", 3.8), ("film", 3.4), ("filme", 3.4), ("largometraje", 3.8),
        ("cortometraje", 3.8), ("documental", 3.0), ("cineasta", 3.8), ("director de cine", 4.0),
        ("actriz", 3.6), ("actor", 3.4), ("guionista", 3.5), ("premios oscar", 4.2), ("oscar", 2.8),
        ("festival de cannes", 4.0), ("hollywood", 3.8), ("disney", 3.5), ("pixar", 3.8),
        ("netflix", 3.8), ("taquilla", 3.8), ("estreno comercial", 3.6), ("estreno en cines", 4.0),
        ("titanic", 2.2), ("star wars", 4.0), ("el padrino", 4.0), ("chaplin", 4.0), ("hitchcock", 4.0),
        ("kubrick", 4.0), ("spielberg", 4.0), ("tarantino", 4.0), ("kurosawa", 4.0), ("fellini", 4.0),
        ("bergman", 3.6), ("darin", 3.8), ("campanella", 4.0), ("favio", 3.4), ("sandrini", 3.8),
        ("olmedo", 3.8), ("porcel", 3.6), ("television", 3.8), ("televisiva", 3.5), ("canal", 1.8),
        ("atc", 2.6), ("telefe", 3.8), ("canal 13", 3.6), ("telenovela", 3.8), ("serie de tv", 4.0),
        ("sitcom", 3.8), ("los simpson", 4.2), ("chavo del 8", 4.2), ("noticia rebelde", 4.2),
        ("videomatch", 4.2), ("cadena nacional", 1.2), ("emision", 1.8), ("transmision televisiva", 3.8),
        ("radio", 3.0), ("radiodifusion", 3.8), ("emisora", 3.0), ("locutor", 3.6), ("conductor", 2.2),
        ("periodismo", 3.4), ("periodista", 3.4), ("diario", 2.2), ("periodico", 3.4), ("revista", 2.6),
        ("primera edicion impresa", 3.8), ("le monde", 3.8), ("new york times", 3.8), ("clarin", 2.2),
        ("la nacion", 1.8), ("pagina/12", 3.4), ("time", 1.2), ("bbc", 3.5), ("cnn", 3.5),
        ("noticiero", 3.6), ("cronista", 2.4), ("editorial", 1.5), ("dibujos animados", 3.8),
        ("animacion", 2.8), ("comic", 3.0), ("historieta", 3.4), ("mafalda", 4.0), ("quino", 3.8),
        ("television argentina", 4.0), ("antonio carrizo", 3.8), ("guinzburg", 3.8),
    ],
    "literatura_arte": [
        ("literatura", 3.8), ("escritor", 3.6), ("escritora", 3.6), ("novelista", 3.8), ("novela", 3.8),
        ("poeta", 3.8), ("poesia", 3.8), ("poemario", 3.8), ("cuento", 3.4), ("cuentos", 3.2),
        ("libro", 2.6), ("publicacion de", 2.0), ("primera edicion", 2.6), ("ensayista", 3.6),
        ("dramaturgo", 3.8), ("teatro", 3.0), ("obra teatral", 3.8), ("cronica", 1.8),
        ("premio nobel de literatura", 4.6), ("premio cervantes", 4.2), ("borges", 4.4),
        ("cortazar", 4.4), ("sabato", 4.2), ("bioy casares", 4.4), ("alfonsina storni", 4.2),
        ("lugones", 4.0), ("jose hernandez", 4.2), ("martin fierro", 4.2), ("sarmiento escritor", 3.0),
        ("garcia marquez", 4.4), ("neruda", 4.2), ("octavio paz", 4.2), ("vargas llosa", 4.2),
        ("ruben dario", 4.2), ("lezama lima", 4.2), ("mistral", 3.4), ("shakespeare", 4.4),
        ("cervantes", 4.0), ("dante", 3.8), ("tolstoi", 4.2), ("dostoievski", 4.2), ("kafka", 4.2),
        ("hemingway", 4.2), ("dickens", 4.2), ("bronte", 4.2), ("mary shelley", 4.2), ("frankenstein", 4.0),
        ("orwell", 4.2), ("tolkien", 4.2), ("joyce", 4.0), ("proust", 4.0), ("verne", 3.8),
        ("sociedad literaria", 3.6), ("pintor", 4.0), ("pintora", 4.0), ("pintura", 3.6),
        ("oleo", 3.6), ("cuadro", 2.6), ("fresco", 3.4), ("mural", 3.6), ("muralista", 3.8),
        ("escultor", 4.0), ("escultura", 3.8), ("museo", 3.0), ("louvre", 3.8), ("bellas artes", 3.8),
        ("impresionismo", 4.0), ("surrealismo", 4.0), ("cubismo", 4.0), ("renacimiento", 2.8),
        ("barroco", 3.0), ("picasso", 4.2), ("van gogh", 4.2), ("da vinci", 4.2), ("miguel angel", 4.2),
        ("botticelli", 4.2), ("rembrandt", 4.2), ("goya", 4.2), ("velazquez", 4.2), ("monet", 4.2),
        ("dali", 4.0), ("frida kahlo", 4.4), ("xilografia", 3.8), ("berni", 3.6), ("quiquela", 4.0),
        ("quinquela", 4.0), ("xular", 3.5), ("xul solar", 4.2), ("turner", 3.6), ("arquitecto", 3.4),
        ("arquitectura", 3.2), ("catedral", 2.4), ("palacio", 1.2), ("filosofo", 4.0),
        ("filosofa", 4.0), ("filosofia", 3.8), ("platon", 4.0), ("aristoteles", 4.0), ("kant", 4.0),
        ("nietzsche", 4.2), ("hegel", 4.0), ("descartes", 4.0), ("socrates", 4.0), ("sartre", 4.0),
        ("mecenas", 3.0), ("fotografia artistica", 3.8), ("academia francesa", 3.2), ("rae", 3.0),
        ("el principito", 4.2), ("don quijote", 4.2), ("rayuela", 4.0), ("ficciones", 3.2),
        ("cien anos de soledad", 4.4), ("biblioteca", 2.8),
    ],
    "ciencia": [
        ("ciencia", 2.8), ("cientifico", 3.4), ("cientifica", 3.4), ("investigador", 3.0),
        ("descubrimiento", 2.8), ("experimento", 3.2), ("laboratorio", 3.2), ("nobel de fisica", 4.8),
        ("nobel de quimica", 4.8), ("nobel de medicina", 4.8), ("nobel de fisiologia", 4.8),
        ("fisica", 3.4), ("fisico", 3.2), ("cuantica", 4.0), ("relatividad", 4.2), ("einstein", 4.4),
        ("newton", 4.0), ("galileo", 4.0), ("copernico", 4.0), ("kepler", 4.0), ("faraday", 4.0),
        ("maxwell", 4.0), ("bohr", 4.0), ("heisenberg", 4.0), ("feynman", 4.2), ("hawking", 4.2),
        ("curie", 4.4), ("quimica", 3.6), ("quimico", 3.4), ("bioquimico", 4.0), ("bioquimica", 4.0),
        ("tabla periodica", 4.2), ("elemento quimico", 4.0), ("radiactividad", 4.2), ("atomo", 3.4),
        ("particula", 3.2), ("boson", 4.2), ("cern", 4.0), ("biologia", 3.8), ("biologo", 3.8),
        ("adn", 4.2), ("genetica", 4.0), ("genoma", 4.2), ("evolucion", 3.0), ("darwin", 4.2),
        ("celula", 3.6), ("bacteria", 3.8), ("virus", 2.8), ("vacuna", 4.2), ("vacunacion", 4.2),
        ("penicilina", 4.4), ("antibiotico", 4.2), ("insulina", 4.2), ("pasteur", 4.2), ("fleming", 4.2),
        ("salk", 4.2), ("sabin", 4.2), ("medicina", 3.8), ("medico", 3.4), ("medica", 3.0),
        ("cirujano", 3.8), ("trasplante", 4.0), ("cardiologia", 4.0), ("favaloro", 4.4), ("bypass", 4.0),
        ("houssay", 4.4), ("leloir", 4.4), ("milstein", 4.4), ("alzheimer", 4.2), ("neurologia", 4.0),
        ("neurologo", 4.0), ("psiquiatria", 3.6), ("psicoanalisis", 4.0), ("freud", 4.2),
        ("enfermedad", 3.0), ("epidemia", 3.2), ("pandemia", 3.4), ("oms", 3.4), ("epidemiologia", 4.0),
        ("anatomia", 3.8), ("fisiologia", 4.0), ("hospital", 2.0), ("clinica", 2.0),
        ("matematica", 4.0), ("matematicas", 4.0), ("matematico", 4.0), ("teorema", 4.2),
        ("ecuacion", 3.8), ("calculo", 2.6), ("algebra", 4.0), ("geometria", 3.8), ("probabilidad", 3.4),
        ("estadistica", 3.6), ("gauss", 4.2), ("euler", 4.2), ("fermat", 4.2), ("hilbert", 4.2),
        ("ramanujan", 4.4), ("turing", 3.6), ("riemann", 4.2), ("poincare", 4.0), ("logica", 2.4),
        ("astronomia", 4.0), ("astronomo", 4.0), ("observatorio", 3.8), ("telescopio", 3.8),
        ("planeta", 3.6), ("estrella", 2.8), ("galaxia", 3.8), ("cometa", 3.6), ("eclipse", 3.8),
        ("agujero negro", 4.2), ("heliocentrico", 4.2), ("geologia", 3.8), ("paleontologia", 4.0),
        ("fosil", 4.0), ("dinosaurio", 4.0), ("botanica", 3.6), ("zoologia", 3.6), ("clonacion", 4.2),
        ("oveja dolly", 4.4), ("anticuerpos", 4.2), ("monoclonales", 4.2), ("conicet", 3.8),
        ("expedicion cientifica", 3.8), ("farmacia", 3.4), ("anestesia", 4.0), ("rayos x", 4.2),
    ],
    "tecnologia": [
        ("tecnologia", 3.6), ("tecnologico", 3.4), ("invento", 3.8), ("inventor", 3.8), ("invencion", 3.6),
        ("patente", 3.8), ("patentó", 3.8), ("patento", 3.8), ("internet", 4.2), ("web", 3.6),
        ("arpanet", 4.6), ("tcp/ip", 4.8), ("protocolo", 3.0), ("computadora", 4.0), ("ordenador", 4.0),
        ("informatica", 4.0), ("software", 4.0), ("hardware", 4.0), ("microprocesador", 4.4),
        ("transistor", 4.4), ("chip", 3.8), ("ibm", 3.8), ("microsoft", 4.0), ("apple", 3.8),
        ("google", 4.0), ("linux", 4.2), ("windows", 3.8), ("iphone", 4.2), ("smartphone", 4.0),
        ("telefono", 3.8), ("telegrafo", 4.0), ("codigo morse", 4.2), ("imprenta", 3.8),
        ("gutenberg", 4.0), ("electricidad", 3.8), ("lampara", 3.2), ("bombilla", 3.8), ("edison", 4.0),
        ("nikola tesla", 4.4), ("tesla", 3.4), ("central hidroelectrica", 4.2), ("represa", 3.6),
        ("turbina", 3.8), ("el chocon", 4.0), ("yacyreta", 4.0), ("energia nuclear", 4.0),
        ("central nuclear", 4.0), ("reactor", 3.8), ("espacio", 2.8), ("espacial", 3.6),
        ("nasa", 4.2), ("apolo", 4.2), ("apollo", 4.2), ("sputnik", 4.4), ("satelite", 4.0),
        ("cohete", 4.0), ("astronauta", 4.2), ("cosmonauta", 4.2), ("luna", 2.8), ("marte", 3.0),
        ("estacion espacial", 4.2), ("amerizaje", 4.4), ("alunizaje", 4.4), ("hubble", 4.2),
        ("voyager", 4.2), ("gagarin", 4.2), ("armstrong", 3.8), ("arsat", 4.2), ("ferrocarril", 3.8),
        ("ferroviaria", 3.4), ("ferrea", 3.6), ("locomotora", 4.0), ("tren", 2.8), ("subte", 3.6),
        ("metro", 2.0), ("aviacion", 3.8), ("avion", 2.6), ("aeronave", 3.0), ("aeropuerto", 2.8),
        ("vuelo inaugural", 4.0), ("hermanos wright", 4.4), ("concorde", 4.2), ("dirigible", 3.8),
        ("barco a vapor", 3.8), ("submarino", 3.0), ("canal de panama", 3.8), ("canal de suez", 3.8),
        ("puente", 2.8), ("tunel", 2.8), ("automovil", 3.8), ("coche", 2.2), ("ford", 3.0),
        ("motor", 3.0), ("industria", 2.8), ("industrial", 2.6), ("fabrica", 2.8), ("ingenieria", 3.6),
        ("ingeniero", 3.2), ("fotografia", 3.0), ("camara", 2.6), ("robot", 4.0), ("inteligencia artificial", 4.2),
        ("red social", 3.8), ("twitter", 3.8), ("facebook", 3.8), ("youtube", 3.8), ("wikipedia", 4.0),
        ("correo electronico", 4.2), ("email", 3.8), ("videojuego", 4.0), ("atari", 4.0), ("nintendo", 4.0),
        ("radar", 3.8), ("laser", 4.0), ("fibra optica", 4.2), ("energia", 2.4), ("gasoducto", 3.6),
        ("oleoducto", 3.6), ("refineria", 3.4), ("telecomunicaciones", 3.8), ("bluetooth", 4.2),
        ("wifi", 4.2), ("gps", 4.0), ("criptografia", 3.8), ("enigma", 3.4), ("transatlantico", 2.4),
    ],
    "economia": [
        ("economia", 3.6), ("economico", 3.0), ("economica", 3.0), ("economista", 4.0),
        ("finanzas", 4.0), ("financiero", 3.6), ("financiera", 3.6), ("banco", 3.6), ("bancario", 3.6),
        ("banco central", 4.4), ("bcra", 4.4), ("reserva federal", 4.4), ("fmi", 4.4),
        ("banco mundial", 4.2), ("moneda", 3.8), ("monetario", 3.8), ("billetes", 3.4),
        ("peso convertible", 4.6), ("convertibilidad", 4.4), ("austral", 3.8), ("dolar", 3.6),
        ("euro", 3.8), ("libra esterlina", 3.8), ("patron oro", 4.4), ("paridad", 3.8),
        ("devaluacion", 4.2), ("hiperinflacion", 4.4), ("inflacion", 4.0), ("deflacion", 4.0),
        ("tipo de cambio", 4.0), ("cepo", 3.8), ("corralito", 4.4), ("default", 4.0),
        ("deuda externa", 4.2), ("bono", 2.8), ("bonos", 3.2), ("bolsa", 3.4), ("wall street", 4.4),
        ("acciones", 2.8), ("accionista", 3.6), ("mercado bursatil", 4.4), ("dow jones", 4.4),
        ("crash", 4.0), ("burbuja", 3.8), ("gran depresion", 4.2), ("jueves negro", 4.4),
        ("martes negro", 4.4), ("lunes negro", 4.4), ("crisis financiera", 4.4), ("crisis economica", 4.0),
        ("crisis de 2001", 3.2), ("quiebra", 4.0), ("bancarrota", 4.0), ("lehman", 4.4), ("enron", 4.4),
        ("impuesto", 4.0), ("impuestos", 3.8), ("iva", 4.4), ("valor agregado", 4.2), ("tributo", 3.6),
        ("tributario", 3.6), ("arancel", 4.0), ("aranceles", 4.0), ("aduana", 3.2), ("aduanera", 3.2),
        ("comercio", 2.8), ("comercial", 2.2), ("libre comercio", 4.2), ("tlcan", 4.4), ("nafta", 4.4),
        ("mercosur", 3.8), ("omc", 4.4), ("gatt", 4.4), ("opep", 4.2), ("exportacion", 3.4),
        ("importacion", 3.2), ("balanza", 3.2), ("pbi", 4.0), ("pib", 4.0), ("recesion", 4.0),
        ("empresa", 2.8), ("compania", 2.4), ("corporacion", 3.2), ("multinacional", 3.6),
        ("startup", 3.8), ("monopolio", 3.6), ("ypf", 4.2), ("petroleo", 3.2), ("petrolera", 3.4),
        ("privatizacion", 3.8), ("nacionalizacion", 3.4), ("expropiacion", 3.4), ("estatizacion", 3.6),
        ("ferrocarriles", 1.8), ("mercado", 2.2), ("capitalismo", 3.8), ("keynes", 4.2),
        ("adam smith", 4.2), ("friedman", 4.0), ("hayek", 4.2), ("nobel de economia", 4.8),
        ("salario", 3.0), ("sueldo", 2.6), ("inversion", 3.2), ("credito", 3.0), ("hipoteca", 3.6),
        ("seguro", 2.4), ("aseguradora", 3.6), ("actuario", 4.0), ("cotizacion", 3.6),
        ("tasa de interes", 4.0), ("presupuesto", 2.4), ("fiscal", 3.2), ("deficit", 3.8),
        ("superavit", 3.8), ("reforma monetaria", 4.4), ("plan austral", 4.4), ("plan primavera", 4.2),
        ("bitcoin", 4.4), ("criptomoneda", 4.4), ("goldman", 4.0), ("morgan", 2.4), ("rothschild", 3.8),
        ("banco nacion", 4.0), ("union europea", 1.4), ("tratado de maastricht", 3.8),
        ("zona euro", 4.2), ("bretton woods", 4.4), ("subprime", 4.4), ("feria", 1.4),
        ("subasta", 2.8), ("aerolineas argentinas", 3.2), ("mercado libre", 4.0), ("amazon", 3.8),
    ],
    "derecho_sociedad": [
        ("derecho", 2.8), ("codigo civil", 4.4), ("codigo penal", 4.4), ("codigo de comercio", 4.0),
        ("constitucion", 3.6), ("constitucional", 3.2), ("ley", 2.4), ("legislacion", 3.4),
        ("sanciono", 2.2), ("promulgo", 2.2), ("decreto", 1.8), ("tribunal", 3.4), ("corte suprema", 4.0),
        ("juicio", 2.6), ("juez", 2.8), ("jurista", 4.0), ("abogado", 3.0), ("velez sarsfield", 4.2),
        ("derechos humanos", 4.2), ("derechos civiles", 4.2), ("derechos laborales", 4.0),
        ("sufragio femenino", 4.4), ("voto femenino", 4.4), ("ley saenz pena", 4.2),
        ("matrimonio igualitario", 4.4), ("divorcio vincular", 4.4), ("abolicion de la esclavitud", 4.4),
        ("esclavitud", 3.4), ("feminismo", 3.8), ("martin luther king", 4.0), ("mandela", 3.4),
        ("inmigracion", 3.6), ("inmigrantes", 3.6), ("ellis island", 4.2), ("refugiados", 3.4),
        ("sindicato", 3.4), ("sindical", 3.2), ("huelga", 3.2), ("trabajo", 1.6), ("ocho horas", 3.6),
        ("beneficencia", 3.8), ("sociedad de beneficencia", 4.0), ("cruz roja", 4.0), ("unicef", 4.0),
        ("onu", 2.4), ("unesco", 3.2), ("educacion", 3.8), ("universidad", 3.8), ("universitaria", 3.8),
        ("reforma universitaria", 4.4), ("uba", 3.6), ("escuela", 2.8), ("escuelas", 2.8),
        ("educacion publica", 4.2), ("ley 1420", 4.4), ("alfabetizacion", 3.8), ("pedagogo", 3.8),
        ("sociologia", 4.0), ("sociologo", 3.8), ("antropologia", 3.6), ("censo", 3.6),
        ("iglesia", 2.0), ("papa", 2.4), ("canonizacion", 4.0), ("canonizo", 4.0), ("beatificacion", 4.0),
        ("santo oficio", 2.8), ("inquisicion", 2.8), ("concilio", 3.4),
        ("reforma protestante", 3.8), ("lutero", 3.6), ("patrimonio de la humanidad", 3.0),
        ("nobel de la paz", 3.4), ("dia internacional", 3.0), ("dia mundial", 2.0), ("fundacion de la u", 3.8),
    ],
    "catastrofes_crimen": [
        ("accidente aereo", 4.8), ("tragedia aerea", 4.8), ("se estrello", 4.6), ("estrello", 4.4),
        ("derribo", 4.6), ("derribado", 4.2), ("derribaron", 4.2), ("naufragio", 4.8), ("hundimiento", 4.6), ("se hundio", 4.4), ("hundio", 4.0),
        ("titanic", 3.8), ("ara san juan", 4.8), ("belgrano", 1.5), ("colision", 4.2), ("choque", 3.4),
        ("descarrilamiento", 4.8), ("tragedia de once", 4.8), ("tragedia ferroviaria", 4.8),
        ("terremoto", 4.6), ("sismo", 4.4), ("tsunami", 4.6), ("maremoto", 4.6), ("erupcion", 4.2),
        ("huracan", 3.8), ("ciclon", 4.0), ("tornado", 4.2), ("inundacion", 4.2), ("avalancha", 4.2),
        ("incendio", 4.4), ("cromanon", 4.8), ("explosion", 4.4), ("estallo", 3.6), ("volo por los aires", 4.2),
        ("derrumbe", 4.4), ("colapso", 3.4), ("tragedia", 4.0), ("catastrofe", 4.6), ("desastre", 4.2),
        ("chernobil", 4.8), ("chernobyl", 4.8), ("fukushima", 4.6), ("chalenger", 4.4), ("challenger", 4.6),
        ("columbia", 2.2), ("atentado", 4.8), ("bomba", 3.0), ("amia", 4.8), ("embajada de israel", 4.6),
        ("torres gemelas", 4.8), ("11-s", 4.6), ("terrorismo", 4.2), ("terrorista", 4.0),
        ("asesinato", 4.4), ("asesinado", 4.2), ("asesino", 4.0), ("magnicidio", 4.6), ("homicidio", 4.4),
        ("crimen", 4.2), ("criminal", 3.4), ("masacre", 4.4), ("secuestro", 4.4), ("desaparicion", 3.6),
        ("robo", 3.8), ("asalto", 3.4), ("estafa", 3.8), ("fuga", 3.4), ("prision", 2.0),
        ("carcel", 2.0), ("alcatraz", 3.6), ("policial", 3.0), ("detective", 3.6), ("fbi", 3.4),
        ("cia", 2.2), ("hoover", 2.8), ("espias", 3.4), ("espionaje", 3.8), ("narcotrafico", 4.0),
        ("mafia", 4.0), ("al capone", 4.4), ("pablo escobar", 4.4), ("jack el destripador", 4.6),
        ("envenenamiento", 4.2), ("suicidio", 3.8), ("ejecutado", 2.8), ("fusilado", 2.8),
        ("desaparecido", 2.4), ("muertos en", 3.0), ("victimas", 3.0), ("sobrevivientes", 3.4),
    ],
    "historia": [
        ("batalla", 3.8), ("combate", 3.2), ("guerra", 3.6), ("revolucion", 3.6), ("independencia", 3.6),
        ("emancipacion", 3.6), ("golpe de estado", 4.0), ("dictadura", 3.8), ("presidente", 2.8),
        ("presidencia", 3.0), ("presidenciales", 3.2), ("asamblea legislativa", 3.4), ("congreso", 2.4),
        ("parlamento", 2.8), ("elecciones", 3.0), ("comicios", 3.2), ("senado", 2.4), ("diputados", 2.4),
        ("constituyente", 3.2), ("tratado", 3.4), ("pacto", 3.0), ("armisticio", 4.0), ("rendicion", 3.8),
        ("invasion", 3.6), ("conquista", 3.6), ("colonia", 2.8), ("colonial", 2.6), ("virrey", 3.8),
        ("virreinato", 3.8), ("imperio", 3.4), ("emperador", 3.4), ("rey", 3.0), ("reina", 2.8),
        ("monarquia", 3.6), ("corona", 2.8), ("dinastia", 3.4), ("principado", 3.2), ("republica", 2.8),
        ("estado de sitio", 3.8), ("rebelion", 3.4), ("sublevacion", 3.6), ("asonada", 3.8),
        ("levantamiento", 3.4), ("alzamiento", 3.6), ("exilio", 2.8), ("general", 1.8), ("almirante", 3.0),
        ("ejercito", 3.0), ("flota", 3.0), ("armada", 2.8), ("brigadier", 3.4), ("caudillo", 3.6),
        ("gob", 1.5), ("gobernador", 2.6), ("ministro", 2.2), ("estadista", 3.2), ("politico", 2.6),
        ("partido", 2.4), ("cabildo", 3.6), ("fundacion de", 2.0), ("fundo", 2.2), ("ciudad", 1.4),
        ("devolucion de", 3.0), ("restitucion de", 3.0), ("anexion", 3.6), ("muro de berlin", 4.2),
        ("guerra fria", 4.0), ("primera guerra", 4.2), ("segunda guerra", 4.2), ("malvinas", 4.0),
        ("san martin", 4.0), ("belgrano", 3.0), ("rivadavia", 3.6), ("rosas", 3.0), ("mitre", 3.4),
        ("urquiza", 3.4), ("peron", 3.8), ("evita", 3.6), ("alfonsin", 3.6), ("campora", 3.8),
        ("duhalde", 3.4), ("napoleon", 4.0), ("bolivar", 4.0), ("lincoln", 3.6), ("churchill", 3.8),
        ("roosevelt", 3.4), ("gandhi", 3.8), ("julio cesar", 4.0), ("roma", 2.4), ("consules", 3.8),
        ("edad media", 3.4), ("absolutismo", 3.8), ("comunista", 3.2), ("fascismo", 3.8), ("nazi", 3.8),
        ("holocausto", 4.0), ("soberania", 3.2), ("frontera", 2.0), ("exploracion", 3.0), ("expedicion", 2.4),
        ("tratado de paz", 3.8), ("declaracion de", 2.4), ("fort sumter", 4.2), ("secesion", 3.8),
        ("senador", 2.2), ("diplomatico", 3.0), ("embajador", 2.6), ("canciller", 2.8),
    ],
}

# Precompilar regex para eficiencia (sobre texto ya normalizado)
_COMPILED_KW: dict[str, list[tuple[re.Pattern[str], float]]] = {}
for _area, _rules in KEYWORD_RULES.items():
    compiled_list = []
    for _kw, _weight in _rules:
        norm_kw = normalize_text(_kw)
        # Usar fronteras de palabra al inicio y final cuando corresponde
        pat = re.compile(r"\b" + re.escape(norm_kw) + r"\b")
        compiled_list.append((pat, _weight))
    _COMPILED_KW[_area] = compiled_list

# ---------------------------------------------------------------------------
# Clasificación de ámbito geográfico (ar / latam / mundo)
# ---------------------------------------------------------------------------
FLAG_TO_AMBITO = {
    "🇦🇷": "ar",
    "🇧🇷": "latam", "🇺🇾": "latam", "🇨🇱": "latam", "🇵🇾": "latam", "🇧🇴": "latam",
    "🇵🇪": "latam", "🇪🇨": "latam", "🇨🇴": "latam", "🇻🇪": "latam", "🇲🇽": "latam",
    "🇨🇺": "latam", "🇩🇴": "latam", "🇵🇷": "latam", "🇬🇹": "latam", "🇭🇳": "latam",
    "🇸🇻": "latam", "🇳🇮": "latam", "🇨🇷": "latam", "🇵🇦": "latam", "🇭🇹": "latam",
}

AR_TERMS = [
    "argentina", "argentino", "argentinos", "argentinas", "buenos aires", "porteño", "porteno",
    "portena", "rosario", "mendoza", "tucuman", "jujuy", "santa fe", "la plata",
    "mar del plata", "bahia blanca", "bariloche", "neuquen", "ushuaia", "patagonia", "chaco",
    "corrientes", "misiones", "entre rios", "san luis", "la rioja",
    "catamarca", "santiago del estero", "chubut", "santa cruz", "tierra del fuego", "formosa",
    "rio negro", "la pampa", "floresta", "avellaneda", "lanus", "quilmes", "caballito",
    "boedo", "san telmo", "recoleta", "plaza de mayo", "casa rosada", "malvinas",
    "rio de la plata", "boca juniors", "river plate", "club atletico independiente", "racing club",
    "san lorenzo de almagro", "velez sarsfield", "rosario central", "newell", "estudiantes de la plata",
    "gimnasia y esgrima", "club atletico huracan", "banfield", "ferro carril oeste", "bombonera",
    "estadio monumental", "afa", "uba", "conicet", "ypf", "bcra", "atc", "telefe", "clarin",
    "pagina/12", "iva", "peso convertible", "plan austral", "maradona", "messi", "fangio",
    "borges", "cortazar", "sabato", "peron", "evita", "alfonsin", "duhalde", "campora",
    "sarmiento", "mitre", "urquiza", "juan manuel de rosas", "san martin", "manuel belgrano",
    "rivadavia", "cornelio saavedra", "liniers", "alzaga", "azcuenaga", "guemes", "alberdi",
    "julio argentino roca", "yrigoyen", "frondizi", "illia", "menem", "kirchner", "macri", "milei",
    "favaloro", "houssay", "leloir", "milstein", "piazzolla", "gardel", "charly garcia", "spinetta",
    "soda stereo", "seru giran", "cerati", "fito paez", "mercedes sosa", "atahualpa yupanqui",
    "leo dan", "landriscina", "coggi", "monzon", "locche", "guillermo vilas", "ginobili", "reutemann",
    "del potro", "sabatini", "antonio carrizo", "guinzburg", "olmedo", "porcel", "darin", "quino",
    "mafalda", "el chocon", "yacyreta", "cromanon", "amia", "ara san juan", "tragedia de once",
    "rio tercero", "arsat", "invap", "marplatense", "cordobes", "cordobesa", "rosarino", "rosarina",
    "mendocino", "tucumano", "santiagueno", "salteno", "bonaerense", "nacion argentina",
    "republica argentina", "ejercito argentino", "seleccion argentina", "rock nacional", "tango",
    "martin fierro", "corralito", "ley saenz pena", "reforma universitaria", "serra lima",
    "cacho castana", "diegote", "congreso nacional", "corte suprema de justicia",
]

LATAM_TERMS = [
    "mexico", "mexicano", "mexicana", "veracruz", "guadalajara", "monterrey", "yucatan", "maya", "azteca",
    "brasil", "brasileno", "brasilena", "rio de janeiro", "sao paulo", "brasilia", "bahia", "amazonas",
    "chile", "chileno", "chilena", "santiago de chile", "valparaiso", "atacam", "neruda", "allende",
    "uruguay", "uruguayo", "uruguaya", "montevideo", "artigas", "penarol", "punta del este",
    "paraguay", "paraguayo", "paraguaya", "asuncion", "triple alianza",
    "bolivia", "boliviano", "boliviana", "la paz", "potosi", "sucre", "cochabamba", "santa cruz de la sierra",
    "peru", "peruano", "peruana", "lima", "cuzco", "cusco", "inca", "incas", "tahuantinsuyo", "machu picchu",
    "ecuador", "ecuatoriano", "ecuatoriana", "quito", "guayaquil", "cuenca", "galapagos",
    "colombia", "colombiano", "colombiana", "bogota", "medellin", "cartagena", "garcia marquez",
    "venezuela", "venezolano", "venezolana", "caracas", "bolivar", "maracaibo", "orinoco",
    "cuba", "cubano", "cubana", "la habana", "fidel castro", "marti", "lezama lima",
    "puerto rico", "republica dominicana", "santo domingo", "haiti", "guatemala", "honduras",
    "el salvador", "nicaragua", "costa rica", "panama", "canal de panama",
    "latinoamerica", "america latina", "sudamerica", "sudamericano", "centroamerica", "hispanoamerica",
    "tlcan", "nafta", "mercosur", "celac", "unión de naciones", "andes", "andino", "andina",
    "gran colombia", "caribe", "antillas", "pele", "senna", "chavo del 8", "frida kahlo",
    "diego rivera", "octavio paz", "vargas llosa", "ruben dario", "el condor pasa", "santa rosa de lima",
    "garcilaso de la vega", "pablo escobar", "sandino", "zapata", "pancho villa", "túpac", "tupac",
]

_AR_PATS = [re.compile(r"\b" + re.escape(normalize_text(x)) + r"\b") for x in set(AR_TERMS)]
_LATAM_PATS = [re.compile(r"\b" + re.escape(normalize_text(x)) + r"\b") for x in set(LATAM_TERMS)]


def classify_ambito(emoji: str, title: str, paragraphs: list[str], geo_hint: str | None = None) -> str:
    # 1) Si el artículo tenía separador explícito de sección geográfica
    if geo_hint in ("ar", "latam", "mundo"):
        return geo_hint

    # 2) Bandera explícita en el emoji
    if emoji:
        for flag, amb in FLAG_TO_AMBITO.items():
            if flag in emoji:
                return amb

    # 3) Puntuación sobre título (peso alto) y primera oración (peso medio)
    t_norm = normalize_text(title)
    first_sent = normalize_text(re.split(r"(?<=[.!?])\s+", paragraphs[0])[0]) if paragraphs else ""
    p_norm = normalize_text(" ".join(paragraphs[:2]))

    ar_title = sum(1 for pat in _AR_PATS if pat.search(t_norm))
    lt_title = sum(1 for pat in _LATAM_PATS if pat.search(t_norm))

    if ar_title > 0 and ar_title >= lt_title:
        return "ar"
    if lt_title > 0 and lt_title > ar_title:
        return "latam"

    ar_first = sum(1 for pat in _AR_PATS if pat.search(first_sent))
    lt_first = sum(1 for pat in _LATAM_PATS if pat.search(first_sent))
    if ar_first > 0 and ar_first > lt_first:
        return "ar"
    if lt_first > 0 and lt_first > ar_first:
        return "latam"

    # Evitar falsos positivos por menciones secundarias (ej. "su gira pasó por Argentina" o "cenizas llegaron a Buenos Aires")
    # y evitar que biografías de extranjeros nacidos en Europa/EE.UU./Asia se marquen como AR por conciertos/visitas.
    foreign_origin = re.search(
        r"\b(?:en|de)\s+(?:los\s+)?(?:estados unidos|reino unido|inglaterra|gran bretana|escocia|irlanda|francia|paris|londres|liverpool|manchester|alemania|berlin|italia|roma|espana|madrid|barcelona|rusia|union sovietica|moscu|japon|tokio|china|pekin|india|australia|canada|polonia|suecia|noruega|suiza|holanda|paises bajos|belgica|portugal|grecia|egipto|sudafrica|austria|viena|hungria|nueva york|california|chicago|los angeles|texas|boston)\b",
        f"{t_norm} {first_sent}",
    )
    if ar_first == 0 and lt_first == 0 and not foreign_origin:
        ar_body = sum(1 for pat in _AR_PATS if pat.search(p_norm))
        lt_body = sum(1 for pat in _LATAM_PATS if pat.search(p_norm))
        if ar_body >= 2 and ar_body > lt_body:
            return "ar"
        if lt_body >= 2 and lt_body > ar_body:
            return "latam"

    return "mundo"


def classify_areas(emoji: str, title: str, paragraphs: list[str]) -> list[str]:
    t_norm = normalize_text(title)
    p0_norm = normalize_text(paragraphs[0] if paragraphs else "")
    rest_norm = normalize_text(" ".join(paragraphs[1:3]))

    scores: dict[str, float] = {a["id"]: 0.0 for a in AREAS_DEF}

    # 1) Emojis
    if emoji:
        for area, em_map in EMOJI_SIGNALS.items():
            for em, weight in em_map.items():
                if em in emoji:
                    scores[area] += weight

    # 2) Keywords en título (3.5x), primer párrafo (1.5x) y resto (0.8x)
    for area, pat_list in _COMPILED_KW.items():
        for pat, w in pat_list:
            if pat.search(t_norm):
                scores[area] += w * 1.15
            elif p0_norm and pat.search(p0_norm):
                scores[area] += w * 0.55
            elif rest_norm and pat.search(rest_norm):
                scores[area] += w * 0.25

    # 3) Reglas explícitas de desambiguación (Nobel, deporte/historia, catástrofes)
    combined = f"{t_norm} {p0_norm}"
    if "nobel de economia" in combined:
        scores["economia"] += 6.0
    if "nobel de literatura" in combined:
        scores["literatura_arte"] += 6.0
    if any(x in combined for x in ("nobel de fisica", "nobel de quimica", "nobel de medicina", "nobel de fisiologia")):
        scores["ciencia"] += 6.0
    if "nobel de la paz" in combined:
        scores["historia"] += 4.5
        scores["derecho_sociedad"] += 4.0

    # Si es muerte/nacimiento de un artista/deportista/científico, no dejar que palabras genéricas de "guerra" o "presidente" dominen
    if re.search(r"\b(?:fallecimiento|muerte|muere|nacimiento|nace|nacio)\b", t_norm):
        if scores["deportes"] >= 3.5:
            scores["deportes"] += 1.5
        if scores["musica"] >= 3.5:
            scores["musica"] += 1.5
        if scores["cine_medios"] >= 3.5:
            scores["cine_medios"] += 1.5
        if scores["literatura_arte"] >= 3.5:
            scores["literatura_arte"] += 1.5
        if scores["ciencia"] >= 3.5:
            scores["ciencia"] += 1.5

    # Desambiguar "estreno comercial de Titanic" -> cine_medios por sobre catastrofes
    if "estreno comercial" in combined or "en los cines" in combined or "pelicula" in t_norm:
        scores["cine_medios"] += 4.5
        if "titanic" in t_norm:
            scores["catastrofes_crimen"] = max(0.0, scores["catastrofes_crimen"] - 3.5)

    # Desambiguar "ley de ..." -> derecho_sociedad
    if re.search(r"\b(?:ley|codigo civil|codigo penal|constitucion|canoniz|matrimonio igualitario|sufragio femenino)\b", t_norm):
        scores["derecho_sociedad"] += 3.5

    # Desambiguar "fundacion del club ..." -> deportes
    if re.search(r"\b(?:club atletico|club social y deportivo|boca juniors|river plate|independiente|velez sarsfield|racing club)\b", t_norm):
        scores["deportes"] += 4.5
        scores["historia"] = max(0.0, scores["historia"] - 1.5)

    # Ordenar por puntaje descendente
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_area, top_score = ranked[0]

    if top_score < 2.2:
        return ["historia"]

    result = [top_area]
    if len(ranked) > 1:
        second_area, second_score = ranked[1]
        if second_score >= 3.4 and second_score >= top_score * 0.56:
            result.append(second_area)

    return result


def classify_item(mmdd: str, raw_item: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Devuelve el ítem enriquecido con year_num, year_label, areas y ambito."""
    emoji = raw_item.get("emoji") or ""
    title = raw_item.get("title") or ""
    paragraphs = raw_item.get("paragraphs") or []
    images = raw_item.get("images") or []
    geo_hint = raw_item.get("geo_hint")

    year_num, year_label = extract_year(title, paragraphs)
    areas = classify_areas(emoji, title, paragraphs)
    ambito = classify_ambito(emoji, title, paragraphs, geo_hint=geo_hint)

    # Overrides manuales opcionales
    if overrides:
        ok = override_key(mmdd, title)
        ov = overrides.get(ok)
        if isinstance(ov, dict):
            if isinstance(ov.get("areas"), list) and ov["areas"]:
                areas = [str(a) for a in ov["areas"][:2]]
            if ov.get("ambito") in ("ar", "latam", "mundo"):
                ambito = ov["ambito"]
            if "year_num" in ov:
                year_num = ov["year_num"]
            if "year_label" in ov:
                year_label = str(ov["year_label"])

    return {
        "order": raw_item.get("order", 0),
        "emoji": emoji,
        "title": title,
        "paragraphs": paragraphs,
        "images": images,
        "year_num": year_num,
        "year_label": year_label,
        "areas": areas,
        "ambito": ambito,
    }
