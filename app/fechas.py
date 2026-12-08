"""Convierte expresiones habladas en español ("el martes de la semana que viene", "a las 3 de la tarde")
en fecha y hora concretas. Lo resuelve el código, no la IA, para que el cálculo de calendario sea exacto."""
import re
import unicodedata
from datetime import date, timedelta

DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}

_UNIDADES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once",
             "doce", "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho", "diecinueve", "veinte",
             "veintiuno", "veintidos", "veintitres", "veinticuatro", "veinticinco", "veintiseis", "veintisiete",
             "veintiocho", "veintinueve", "treinta"]
NUMEROS = {p: i for i, p in enumerate(_UNIDADES)}
NUMEROS.update({"un": 1, "una": 1, "primero": 1, "treinta y uno": 31, "veintiun": 21,
                "cuarenta": 40, "cincuenta": 50})
for _d in ("veinte", "treinta", "cuarenta", "cincuenta"):
    for _u in range(1, 10):
        NUMEROS.setdefault(f"{_d} y {_UNIDADES[_u]}", NUMEROS[_d] + _u)

_SEMANA_SIGUIENTE = r"(?:de |a )?(?:la )?(?:semana que viene|proxima semana|semana proxima|otra semana|semana entrante|semana siguiente)"


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")  # saca tildes
    t = re.sub(r"[^\w:/.\- ]", " ", t)
    t = re.sub(r"(?<=\d)\.(?=\d{2}\b)", ":", t)  # 10.30 -> 10:30
    t = re.sub(r"\s+", " ", t).strip()
    for palabra in sorted(NUMEROS, key=len, reverse=True):  # "tres" -> "3", "veinte y dos" -> "22"
        t = re.sub(rf"\b{palabra}\b", str(NUMEROS[palabra]), t)
    return t


def _fecha_valida(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _proxima_con_dia_mes(hoy: date, dia: int, mes: int, anio: int | None) -> date | None:
    if anio:
        return _fecha_valida(anio + 2000 if anio < 100 else anio, mes, dia)
    f = _fecha_valida(hoy.year, mes, dia)
    if f and f < hoy:
        f = _fecha_valida(hoy.year + 1, mes, dia)
    return f


def resolver_fecha(texto: str, hoy: date) -> date | None:
    if not texto:
        return None
    t = normalizar(texto)
    # "de la mañana" / "a la mañana" hablan de la hora, no de "mañana" (el día siguiente)
    t = re.sub(r"\b(?:de|por|a|en) la (?:manana|tarde|noche)\b", " ", t)

    # 15/12, 15-12-2026
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        return _proxima_con_dia_mes(hoy, int(m[1]), int(m[2]), int(m[3]) if m[3] else None)

    # 15 de diciembre
    # (si sigue un número que no es este año o el próximo, es una dirección: "18 de Julio 2050")
    for m in re.finditer(rf"\b(\d{{1,2}}) (?:de )?({'|'.join(MESES)})\b(?: (?:de )?(\d+))?", t):
        anio = int(m[3]) if m[3] else None
        if anio is not None and anio not in (hoy.year, hoy.year + 1):
            continue
        return _proxima_con_dia_mes(hoy, int(m[1]), MESES[m[2]], anio)

    if re.search(r"\bpasado manana\b", t):
        return hoy + timedelta(days=2)
    if re.search(r"\bmanana\b", t):
        return hoy + timedelta(days=1)
    if re.search(r"\bhoy\b", t):
        return hoy

    m = re.search(r"\b(?:dentro de|en) (\d{1,2}) dias?\b", t)
    if m:
        return hoy + timedelta(days=int(m[1]))

    # "el martes 15": manda el número
    m = re.search(rf"\b(?:{'|'.join(DIAS)}) (\d{{1,2}})\b", t)
    if m:
        return _dia_del_mes(hoy, int(m[1]))

    m = re.search(rf"\b({'|'.join(DIAS)})\b", t)
    if m:
        dia = DIAS[m[1]]
        if re.search(_SEMANA_SIGUIENTE, t):
            # semanas de lunes a domingo: el día pedido de la semana calendario siguiente
            lunes_siguiente = hoy - timedelta(days=hoy.weekday()) + timedelta(days=7)
            return lunes_siguiente + timedelta(days=dia)
        delta = (dia - hoy.weekday()) % 7
        if delta == 0 and not re.search(rf"\beste {m[1]}\b", t):
            delta = 7  # "el martes" dicho un martes = el de la próxima semana
        return hoy + timedelta(days=delta)

    # "el 15", "el dia 15"
    m = re.search(r"\b(?:el|dia) (?:dia )?(\d{1,2})\b", t)
    if m:
        return _dia_del_mes(hoy, int(m[1]))
    return None


def _dia_del_mes(hoy: date, dia: int) -> date | None:
    if not 1 <= dia <= 31:
        return None
    f = _fecha_valida(hoy.year, hoy.month, dia)
    if f and f >= hoy:
        return f
    m, y = (1, hoy.year + 1) if hoy.month == 12 else (hoy.month + 1, hoy.year)
    return _fecha_valida(y, m, dia)


def resolver_hora(texto: str, estricto: bool = False) -> str | None:
    """Devuelve HH:MM. Con estricto=True (texto completo del mensaje) exige "a las ..." para no
    confundir números de calle o teléfono con una hora."""
    if not texto:
        return None
    t = normalizar(texto)
    if re.search(r"\bmediodia\b", t):
        h, mi, periodo = 12, 0, None
        m = re.search(r"\bmediodia y (media|cuarto)\b", t)
        if m:
            mi = 30 if m[1] == "media" else 15
        return f"{h:02d}:{mi:02d}"

    prefijo = r"\b(?:a las|a la|las|la|tipo|eso de las)\s+" if estricto else r"\b(?:a las |a la |las |la |tipo |eso de las )?"
    m = re.search(
        prefijo + r"(\d{1,2})(?:(?::|h)(\d{2})| y (media|cuarto|\d{1,2})| menos (cuarto|\d{1,2}))?"
        r"(?:\s*(?:hs|horas|hrs|h)\b)?(?:\s*(?:de la |por la |a la )?(manana|tarde|noche|pm|am)\b)?",
        t,
    )
    if not m:
        return None
    h = int(m[1])
    mi = 0
    if m[2]:
        mi = int(m[2])
    elif m[3]:
        mi = 30 if m[3] == "media" else 15 if m[3] == "cuarto" else int(m[3])
    elif m[4]:
        h -= 1
        mi = 60 - (15 if m[4] == "cuarto" else int(m[4]))
    periodo = m[5]
    if periodo in ("tarde", "noche", "pm") and h < 12:
        h += 12
    elif periodo is None and 1 <= h <= 7:
        h += 12  # horario de trabajo: "a las 3" es de la tarde
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return f"{h:02d}:{mi:02d}"


# ---------------------------------------------------------------- avisos rápidos

_PIDE_AVISO = re.compile(r"\b(?:avisame|avisarme|recordame|recordarme|acordame|haceme acordar|recordatorio)\b")
_PIDE_AVISO_ORIG = re.compile(
    r"\b(?:av[ií]same|avisarme|record[aá]me|recordarme|acord[aá]me|hac[eé]me acordar|recordatorio)\b", re.I)


def _minutos_relativos(t: str) -> int | None:
    pre = r"\b(?:en|dentro de)\s+(?:1\s+)?"
    if re.search(pre + r"media hora\b", t):
        return 30
    if re.search(pre + r"cuarto de hora\b", t):
        return 15
    m = re.search(r"\b(?:en|dentro de)\s+(\d+)\s*(?:minutos?|mins?|min)\b", t)
    if m:
        return int(m[1])
    m = re.search(r"\b(?:en|dentro de)\s+(\d+)\s*(?:horas?|hs|h)\b(\s+y\s+(?:media|cuarto))?", t)
    if m:
        extra = 0 if not m[2] else 30 if "media" in m[2] else 15
        return int(m[1]) * 60 + extra
    return None


def resolver_aviso(texto: str, ahora) -> tuple | None:
    """Detecta pedidos como "avisame en 10 minutos que llame a Juan" o "recordame mañana a las 8 comprar caños".
    Devuelve (cuándo, qué) o None si el mensaje no es un pedido de aviso."""
    from datetime import datetime, timedelta  # noqa: F401

    t = normalizar(texto)
    if not _PIDE_AVISO.search(t):
        return None
    minutos = _minutos_relativos(t)
    if minutos is None:
        from . import reglas
        if reglas.direccion(texto):
            return None  # "recordame el martes a las 10 presupuesto en Chaná 1186" es una cita, no un aviso
    if minutos is not None:
        if minutos <= 0:
            return None
        cuando = ahora + timedelta(minutes=minutos)
    else:
        hora = resolver_hora(texto, estricto=True)
        if not hora:
            return None
        dia = resolver_fecha(texto, ahora.date()) or ahora.date()
        h, mi = map(int, hora.split(":"))
        cuando = datetime(dia.year, dia.month, dia.day, h, mi, tzinfo=ahora.tzinfo)
        if cuando <= ahora:
            if dia != ahora.date():
                return None
            cuando += timedelta(days=1)  # "avisame a las 8" ya pasadas las 8 -> mañana

    # Qué recordar: el mensaje sin el pedido ni el tiempo
    que = _PIDE_AVISO_ORIG.sub(" ", texto)
    que = re.sub(r"\b(?:en|dentro de)\s+(?:un|una|1)?\s*(?:media hora|cuarto de hora)\b", " ", que, flags=re.I)
    que = re.sub(r"\b(?:en|dentro de)\s+[\wáéíóú]+(?:\s+y\s+(?:media|cuarto))?\s*(?:minutos?|mins?|min|horas?|hs|h)\b"
                 r"(?:\s+y\s+(?:media|cuarto))?", " ", que, flags=re.I)
    if minutos is None:
        que = re.sub(r"\ba\s+las?\s+[\wáéíóú:.]+(?:\s+y\s+(?:media|cuarto))?(?:\s+de la\s+(?:mañana|tarde|noche))?",
                     " ", que, flags=re.I)
        que = re.sub(r"\b(?:hoy|pasado mañana|mañana)\b", " ", que, flags=re.I)
    que = re.sub(r"\s+", " ", que).strip(" ,.;:!¡¿?")
    que = re.sub(r"^(?:que|de|para|a)\s+", "", que, flags=re.I).strip()
    return cuando, (que[:1].upper() + que[1:]) if que else "Recordatorio"
