"""Extracción de datos SIN IA, con reglas. Se usa cuando la IA no está disponible y para respaldar
lo que la IA no sacó. Es menos flexible, pero no depende de nadie: el bot sigue funcionando y
pregunta lo que no entendió."""
import re

_MAY = "A-ZÁÉÍÓÚÑÜ"
_MIN = "a-záéíóúñü"
_PALABRA_NOMBRE = rf"[{_MAY}][{_MIN}]+"
_NO_NOMBRES = {
    "lunes", "martes", "miércoles", "miercoles", "jueves", "viernes", "sábado", "sabado", "domingo",
    "mañana", "hoy", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "setiembre", "octubre", "noviembre", "diciembre", "presupuesto", "trabajo", "el", "la",
}

TELEFONO = re.compile(r"(?<!\d)(\+?598[ .-]?\d(?:[ .-]?\d){7}|0?9\d(?:[ .-]?\d){6}|[24]\d(?:[ .-]?\d){6})(?!\d)")


def telefono(texto: str) -> str:
    m = TELEFONO.search(texto)
    return re.sub(r"[^\d+]", "", m[1]) if m else ""


def tipo(texto: str) -> str:
    t = texto.lower()
    if "presupuest" in t:
        return "presupuesto"
    if re.search(r"\b(trabajo|arreglo|arreglar|cambiar|instalar|instalaci[oó]n|destapar|reparar|reparaci[oó]n)\b", t):
        return "trabajo"
    return ""


def precio(texto: str) -> str:
    m = re.search(
        r"(?:(?:\$|u\$s|us\$|usd)\s*(\d[\d.,]*))"
        r"|(?:(\d[\d.,]*)\s*(pesos|d[oó]lares|usd|u\$s))"
        r"|(?:\b(?:cobrar|cobro|sale|precio(?: de)?|cuesta|son)\s+(\d[\d.,]{2,}))",
        texto, re.I,
    )
    if not m:
        return ""
    if m[1]:
        return ("US$ " if re.match(r"u", m[0], re.I) else "$ ") + m[1].rstrip(".,")
    if m[2]:
        return f"{m[2].rstrip('.,')} {m[3]}"
    return m[4].rstrip(".,")


def direccion(texto: str) -> str:
    # "en Chaná 1186 apartamento 3", "dirección: Av. Italia 2345", "calle Rivera 1500 esquina Jackson"
    m = re.search(
        rf"\b(?:en|calle|avenida|av\.?|direcci[oó]n(?: es)?:?|queda en|vive en)\s+"
        rf"((?:[{_MAY}0-9][\w.ÁÉÍÓÚÑáéíóúñü]*\s+){{0,4}}?\d{{1,5}}"
        rf"(?:\s*,?\s*(?:apto|apartamento|apt|ap|esquina|esq|y|block|torre|piso)\.?\s*[\w.]+)*)",
        texto,
    )
    return m[1].strip(" ,.") if m else ""


def nombre(texto: str) -> str:
    m = re.search(
        rf"\b(?:para|cliente|a nombre de|se llama|nombre(?: es)?|de parte de|con el señor|con la señora|"
        rf"señor|señora|sr\.?|sra\.?)\s+({_PALABRA_NOMBRE}(?:\s+{_PALABRA_NOMBRE}){{0,2}})",
        texto,
    )
    if not m:
        return ""
    palabras = [p for p in m[1].split() if p.lower() not in _NO_NOMBRES]
    return " ".join(palabras)


def descripcion(texto: str) -> str:
    m = re.search(
        r"\b(?:presupuesto|trabajo|arreglo)\s+(?:de|del|para|por)\s+(?!la semana|el |las? \d)([^,.;]+)"
        r"|\b((?:arreglar|cambiar|instalar|destapar|reparar|revisar|sacar)\s+[^,.;]+)",
        texto, re.I,
    )
    if not m:
        return ""
    d = (m[1] or m[2]).strip()
    d = re.split(r"\b(?:en|para|a las|el lunes|el martes|el mi[eé]rcoles|el jueves|el viernes|el s[aá]bado|"
                 r"el domingo|ma[ñn]ana|tel[eé]fono)\b", d, maxsplit=1, flags=re.I)[0].strip(" ,.")
    return d


def respuesta_directa(campo: str, texto: str) -> str:
    """Cuando el bot preguntó por un dato puntual, la respuesta es ese dato
    ("se llama Pedro Gómez" -> "Pedro Gómez")."""
    t = texto.strip().rstrip(".!")
    t = re.sub(
        r"^(?:(?:es|son|el|la|su)\s+)*(?:nombre|direcci[oó]n|descripci[oó]n|cliente)?\s*(?:es|son|:)?\s*"
        r"|^(?:se llama|queda en|vive en|en)\s+",
        "", t, flags=re.I,
    ).strip()
    if campo == "nombre":
        return " ".join(p[:1].upper() + p[1:] for p in t.split()) if t else ""
    return t


def extraer(texto: str) -> dict:
    return {
        "nombre": nombre(texto),
        "telefono": telefono(texto),
        "direccion": direccion(texto),
        "fecha_texto": "",
        "hora_texto": "",
        "tipo": tipo(texto),
        "precio": precio(texto),
        "descripcion": descripcion(texto),
    }
