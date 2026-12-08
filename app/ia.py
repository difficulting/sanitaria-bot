"""Voz a texto y extracción de datos.

Orden de uso: proveedores de IA online gratuitos (Groq y, si hay clave, Gemini), cada uno con su
modelo elegido automáticamente. Si ninguno responde, se extraen los datos con reglas (reglas.py) y
el bot pregunta lo que falte. Fechas y horas siempre las calcula fechas.py."""
import logging
import re
from datetime import datetime

from . import fechas, reglas
from .config import GEMINI_API_KEY, GROQ_API_KEY, GROQ_CHAT_MODEL, GROQ_WHISPER_MODEL, HORA_SIN_HORA, TZ
from .proveedores import FalloProveedor, Gemini, Groq

log = logging.getLogger(__name__)

# Solo dirección y día son obligatorios; nombre, teléfono y hora se pueden agregar después con /editar.
OBLIGATORIOS = ["direccion", "fecha"]
CAMPOS = ["nombre", "telefono", "direccion", "fecha", "hora", "tipo", "precio", "descripcion"]
PREGUNTAS = {
    "nombre": "¿Cómo se llama el cliente?",
    "telefono": "¿Cuál es el teléfono?",
    "direccion": "¿Cuál es la dirección?",
    "fecha": "¿Qué día?",
    "hora": "¿A qué hora?",
}
PISTA_VOZ = "Agenda de sanitaria en Montevideo: presupuesto, trabajo, dirección, apartamento, teléfono."


class IAError(Exception):
    pass


PROVEEDORES = []
if GROQ_API_KEY:
    PROVEEDORES.append(Groq(GROQ_API_KEY, GROQ_WHISPER_MODEL, GROQ_CHAT_MODEL))
if GEMINI_API_KEY:
    PROVEEDORES.append(Gemini(GEMINI_API_KEY))


# ---------------------------------------------------------------- voz a texto

async def transcribir(audio: bytes) -> str:
    errores = []
    for p in PROVEEDORES:
        try:
            return await p.transcribir(audio, PISTA_VOZ)
        except FalloProveedor as e:
            log.warning("Transcripción: %s", e)
            errores.append(e)
    if errores and all(e.cupo for e in errores):
        raise IAError("Se terminó el cupo gratis de la IA de voz por ahora. Probá en un rato o escribilo.")
    raise IAError("No pude pasar el audio a texto. Probá de nuevo o escribilo.")


# ---------------------------------------------------------------- extracción

SYSTEM = """Extraés datos de mensajes dictados por el dueño de una sanitaria (plomería) en Montevideo para agendar trabajos o presupuestos.
Respondé SOLO con un objeto JSON con exactamente estas claves (todas string):
{"nombre":"","telefono":"","direccion":"","fecha_texto":"","hora_texto":"","tipo":"","precio":"","descripcion":""}
Reglas:
- Poné SOLO los datos que aparecen en el mensaje. Si un dato no aparece, dejalo "". No inventes nada.
- nombre: nombre del cliente.
- telefono: el número de teléfono, solo dígitos.
- direccion: calle, número, apartamento, barrio. Copiá la calle tal como está escrita.
- fecha_texto: las palabras exactas que indican el día (ej. "el martes de la semana que viene", "mañana", "el 15"). NO calcules la fecha.
- hora_texto: las palabras exactas que indican la hora (ej. "a las 10", "a las 3 de la tarde"). NO conviertas nada.
- tipo: "presupuesto", "trabajo" o "".
- precio: monto si lo dice (ej. "5000 pesos"), si no "".
- descripcion: qué hay que hacer (ej. "baño y cocina", "destapar cañería").

Ejemplo
Mensaje: "El martes de la semana que viene a las 10 presupuesto en Chaná 1186 apartamento 3, baño y cocina, Juan Pérez, teléfono 099 123 456"
JSON: {"nombre":"Juan Pérez","telefono":"099123456","direccion":"Chaná 1186 apartamento 3","fecha_texto":"el martes de la semana que viene","hora_texto":"a las 10","tipo":"presupuesto","precio":"","descripcion":"baño y cocina"}
"""
CLAVES = ["nombre", "telefono", "direccion", "fecha_texto", "hora_texto", "tipo", "precio", "descripcion"]


async def _extraer_con_ia(mensaje: str, preguntando: str | None) -> dict | None:
    usuario = (f"(el bot le había preguntado: {PREGUNTAS[preguntando]})\n" if preguntando else "") + \
        f'Mensaje: "{mensaje}"'
    for p in PROVEEDORES:
        try:
            return await p.extraer(SYSTEM, usuario)
        except FalloProveedor as e:
            log.warning("Extracción: %s", e)
    return None  # ninguna IA disponible: se usan las reglas


def _limpio(v) -> str:
    v = "" if v is None else str(v)
    return v.strip().strip('"').strip()


async def interpretar(mensaje: str, datos_actuales: dict | None = None, ahora: datetime | None = None,
                      preguntando: str | None = None) -> dict:
    """Combina lo que ya se sabía con lo que dice el nuevo mensaje. Lo que el mensaje no menciona, se mantiene.
    `preguntando` es el dato que el bot acaba de preguntar (la respuesta corta se asigna a ese dato)."""
    ahora = ahora or datetime.now(TZ)
    actuales = {k: (datos_actuales or {}).get(k, "") or "" for k in CAMPOS}

    extraido = await _extraer_con_ia(mensaje, preguntando)
    por_reglas = reglas.extraer(mensaje)
    if extraido is None:
        log.info("Sin IA disponible: extracción por reglas")
        extraido = por_reglas
    nuevos = {k: _limpio(extraido.get(k)) for k in CLAVES}
    if nuevos["tipo"] not in ("trabajo", "presupuesto"):
        nuevos["tipo"] = ""
    # lo que la IA no sacó y las reglas sí
    for k in ("telefono", "tipo", "precio"):
        nuevos[k] = nuevos[k] or por_reglas[k]

    # Fecha y hora: las calcula el código, con lo que marcó la IA o con el resto del mensaje
    # (sin la dirección ni el teléfono, para no tomar "18 de Julio" como una fecha).
    resto = mensaje
    for quitar in (nuevos["direccion"], nuevos["telefono"]):
        if quitar:
            resto = re.sub(re.escape(quitar), " ", resto, flags=re.I)
    f = fechas.resolver_fecha(nuevos["fecha_texto"], ahora.date()) or fechas.resolver_fecha(resto, ahora.date())
    h = fechas.resolver_hora(nuevos["hora_texto"]) or fechas.resolver_hora(
        resto, estricto=preguntando != "hora")

    tel = re.sub(r"[^\d+]", "", nuevos["telefono"])
    resultado = dict(actuales)
    for k, v in {"nombre": nuevos["nombre"], "telefono": tel, "direccion": nuevos["direccion"],
                 "fecha": f.isoformat() if f else "", "hora": h or "", "tipo": nuevos["tipo"],
                 "precio": nuevos["precio"], "descripcion": nuevos["descripcion"]}.items():
        if v:
            resultado[k] = v

    # Respuesta corta a una pregunta del bot ("Pedro Gómez", "Chaná 1186"): es ese dato.
    if preguntando in ("nombre", "direccion") and resultado[preguntando] == actuales[preguntando]:
        directo = reglas.respuesta_directa(preguntando, mensaje)
        if directo:
            resultado[preguntando] = directo
    return resultado


def faltantes(datos: dict) -> list[str]:
    return [k for k in OBLIGATORIOS if not str(datos.get(k, "")).strip()]


def inicio_cita(datos: dict) -> datetime | None:
    try:
        return datetime.strptime(f"{datos['fecha']} {datos['hora']}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except (KeyError, ValueError):
        return None


def inicio_para_avisos(datos: dict) -> datetime | None:
    """Como inicio_cita, pero si no tiene hora usa HORA_SIN_HORA (los avisos se mandan igual)."""
    return inicio_cita(datos) or inicio_cita({**datos, "hora": HORA_SIN_HORA})


async def chequear() -> list[str]:
    """Estado de cada proveedor, para avisar al dueño si la IA deja de andar."""
    estado = []
    for p in PROVEEDORES:
        try:
            estado.append("✅ " + await p.chequear())
        except FalloProveedor as e:
            estado.append(f"❌ {p.nombre}: {e}")
    return estado
