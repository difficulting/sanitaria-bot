"""Pruebas sin Telegram ni IA reales (todo simulado, no gasta nada).
Correr con: python -X utf8 tests/prueba_local.py"""
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

tmp = tempfile.mkdtemp()
os.environ.update(DB_PATH=os.path.join(tmp, "t.db"),
                  TELEGRAM_TOKEN="123:abc", OWNER_CHAT_ID="42", GROQ_API_KEY="gsk_falsa", GEMINI_API_KEY="gem_falsa")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aiohttp import web as w  # noqa: E402  (solo para simular Groq y Gemini)

from app import bot, db, ia  # noqa: E402
from app.config import TZ  # noqa: E402

ahora = datetime(2026, 12, 4, 15, 58, tzinfo=TZ)  # viernes

# ---------------------------------------------------------------- base de datos y recordatorios
db.init()
d = dict(nombre="Juan", telefono="099123456", direccion="Chaná 1186 apto 3", fecha="2026-12-08",
         hora="10:00", tipo="presupuesto", precio="", descripcion="baño y cocina")
i = db.crear(d, "audio")
assert ia.faltantes(d) == [] and ia.faltantes({**d, "telefono": "", "nombre": "", "hora": ""}) == []
assert ia.faltantes({**d, "direccion": ""}) == ["direccion"] and ia.faltantes({**d, "fecha": ""}) == ["fecha"]
inicio = ia.inicio_cita(d)
c = db.obtener(i)
assert bot.avisos_debidos([c], inicio - timedelta(hours=30)) == []
assert bot.avisos_debidos([c], inicio - timedelta(hours=23))[0][1] == 1
db.marcar_aviso(i, 1); c = db.obtener(i)
assert bot.avisos_debidos([c], inicio - timedelta(hours=23)) == []
assert bot.avisos_debidos([c], inicio - timedelta(hours=1, minutes=59))[0][1] == 2
db.marcar_aviso(i, 2); c = db.obtener(i)
assert bot.avisos_debidos([c], inicio - timedelta(minutes=30)) == []
db.actualizar(i, {**d, "hora": "16:00"}); c = db.obtener(i)  # /editar de la hora reinicia los avisos
assert c["aviso_1"] == 0 and c["aviso_2"] == 0
assert [x[1] for x in bot.avisos_debidos([c], ia.inicio_cita(c) - timedelta(minutes=90))] == [2]
print("1. Recordatorios y base de datos ok")

# citas sin hora: avisos el día antes y ese día a la mañana (HORA_SIN_HORA = 09:00)
sin_hora = db.obtener(db.crear({**d, "hora": "", "fecha": "2026-12-10"}))
base = datetime(2026, 12, 10, 9, 0, tzinfo=TZ)
assert bot.avisos_debidos([sin_hora], base - timedelta(hours=25)) == []
assert bot.avisos_debidos([sin_hora], base - timedelta(hours=23))[0][1] == 1
assert bot.avisos_debidos([sin_hora], base - timedelta(hours=1))[0][1] == 2
db.borrar(sin_hora["id"])

# avisos rápidos
from app import fechas  # noqa: E402
cuando, que = fechas.resolver_aviso("avisame en 10 minutos que llame a Juan", ahora)
assert cuando == ahora + timedelta(minutes=10) and que == "Llame a Juan"
assert fechas.resolver_aviso("el martes presupuesto en Chaná 1186", ahora) is None
a = db.crear_aviso(cuando, que)
assert db.avisos_vencidos(ahora + timedelta(minutes=9)) == []
assert [x["id"] for x in db.avisos_vencidos(ahora + timedelta(minutes=10))] == [a]
db.marcar_aviso_enviado(a)
assert db.avisos_vencidos(ahora + timedelta(hours=1)) == []
print("1b. Citas sin hora y avisos rápidos ok")

# cada chat tiene su agenda: un chat no ve ni toca las citas de otro
c1 = db.crear(d, "", chat_id=-100)
c2 = db.crear(d, "", chat_id=200)
assert db.obtener(c1, -100) and db.obtener(c1, 200) is None and db.obtener(c1)["chat_id"] == -100
assert [c["id"] for c in db.proximas("2026-01-01", chat_id=200)] == [c2]
db.crear_aviso(ahora, "x", 200)
assert len(db.avisos_pendientes(200)) == 1 and db.avisos_pendientes(-100) == []
assert {-100, 200} <= db.chats()

# base vieja sin la columna chat_id: se agrega sola y se asigna al primer chat permitido (OWNER_CHAT_ID=42)
import sqlite3  # noqa: E402
vieja = os.path.join(tmp, "vieja.db")
with sqlite3.connect(vieja) as cx:
    cx.execute("CREATE TABLE citas (id INTEGER PRIMARY KEY, nombre TEXT, telefono TEXT, direccion TEXT, fecha TEXT, "
               "hora TEXT, tipo TEXT, precio TEXT, descripcion TEXT, estado TEXT DEFAULT 'pendiente', aviso_1 INTEGER "
               "DEFAULT 0, aviso_2 INTEGER DEFAULT 0, transcripcion TEXT, creado TEXT)")
    cx.execute("CREATE TABLE avisos (id INTEGER PRIMARY KEY, cuando TEXT, texto TEXT, enviado INTEGER DEFAULT 0)")
    cx.execute("INSERT INTO citas (nombre, fecha) VALUES ('viejo', '2026-12-20')")
db.DB_PATH, actual = vieja, db.DB_PATH
db.init()
assert db.obtener(1)["chat_id"] == 42
db.DB_PATH = actual
print("1c. Agenda por chat y migración de bases viejas ok")


# ---------------------------------------------------------------- IA simulada
BASE = dict(nombre="", telefono="", direccion="", fecha_texto="", hora_texto="", tipo="", precio="", descripcion="")
MSG1 = "El martes de la semana que viene a las 10 presupuesto en Chaná 1186 apto 3, baño y cocina, Juan Pérez"
RESPUESTAS = {
    MSG1: dict(nombre="Juan Pérez", direccion="Chaná 1186 apto 3", fecha_texto="el martes de la semana que viene",
               hora_texto="a las 10", tipo="presupuesto", descripcion="baño y cocina"),
    "099 123 456": {},
    "no, pasalo a las 3 de la tarde": dict(hora_texto="a las 3 de la tarde"),
}
groq = {"modelos": ["whisper-large-v3-turbo", "whisper-large-v3", "openai/gpt-oss-20b", "llama-guard-4-12b",
                    "nuevo/modelo-70b"], "baja": set(), "caido": False, "usados": []}
gemini = {"caido": False, "usados": []}


def _msg(texto):
    return texto.split('Mensaje: "', 1)[1][:-1]


async def groq_models(req):
    if groq["caido"]:
        return w.json_response({}, status=503)
    return w.json_response({"data": [{"id": m, "active": True} for m in groq["modelos"]]})


async def groq_chat(req):
    if groq["caido"]:
        return w.json_response({"error": "sin cupo"}, status=429)
    cuerpo = await req.json()
    groq["usados"].append(cuerpo["model"])
    if cuerpo["model"] in groq["baja"]:
        return w.json_response({"error": {"message": f"The model `{cuerpo['model']}` has been decommissioned"}}, status=400)
    assert cuerpo["response_format"] == {"type": "json_object"}
    contenido = json.dumps({**BASE, **RESPUESTAS[_msg(cuerpo["messages"][-1]["content"])]})
    return w.json_response({"choices": [{"message": {"content": contenido}}]})


async def groq_audio(req):
    if groq["caido"]:
        return w.json_response({}, status=429)
    form = await req.post()
    groq["usados"].append(form["model"])
    if form["model"] in groq["baja"]:
        return w.json_response({"error": {"message": "model_not_found"}}, status=404)
    assert form["file"].filename == "audio.ogg" and form["language"] == "es"
    return w.json_response({"text": " El martes de la semana que viene a las 10. "})


async def gemini_models(req):
    if gemini["caido"]:
        return w.json_response({}, status=503)
    return w.json_response({"models": [
        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-9.0-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.0-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
    ]})


async def gemini_generar(req):
    if gemini["caido"]:
        return w.json_response({}, status=503)
    gemini["usados"].append(req.match_info["modelo"])
    cuerpo = await req.json()
    partes = cuerpo["contents"][0]["parts"]
    if "inline_data" in partes[0]:
        texto = "Mañana a las 9 presupuesto."
    else:
        texto = "```json\n" + json.dumps({**BASE, **RESPUESTAS[_msg(partes[0]["text"])]}) + "\n```"
    return w.json_response({"candidates": [{"content": {"parts": [{"text": texto}]}}]})


async def servidor(rutas, puerto):
    app = w.Application()
    for metodo, ruta, f in rutas:
        app.router.add_route(metodo, ruta, f)
    r = w.AppRunner(app); await r.setup(); await w.TCPSite(r, "127.0.0.1", puerto).start()


async def pruebas_async():
    await servidor([("GET", "/models", groq_models), ("POST", "/chat/completions", groq_chat),
                    ("POST", "/audio/transcriptions", groq_audio)], 18081)
    await servidor([("GET", "/models", gemini_models), ("POST", "/models/{modelo}:generateContent", gemini_generar)], 18082)
    g, gm = ia.PROVEEDORES
    g.URL, gm.URL = "http://127.0.0.1:18081", "http://127.0.0.1:18082"

    # flujo normal con Groq
    assert await ia.transcribir(b"OggS") == "El martes de la semana que viene a las 10."
    d1 = await ia.interpretar(MSG1, {}, ahora)
    assert d1["fecha"] == "2026-12-08" and d1["hora"] == "10:00" and ia.faltantes(d1) == [] and d1["telefono"] == "", d1
    d2 = await ia.interpretar("099 123 456", d1, ahora, preguntando="telefono")
    d3 = await ia.interpretar("no, pasalo a las 3 de la tarde", d2, ahora)
    assert d3["hora"] == "15:00" and d3["telefono"] == "099123456" and not ia.faltantes(d3), d3
    assert groq["usados"][-1] == "openai/gpt-oss-20b"
    print("2. Groq normal ok")

    # Groq da de baja los modelos que usábamos: el bot elige otros solo, sin tocar nada
    groq["baja"] = {"openai/gpt-oss-20b", "whisper-large-v3-turbo"}
    groq["usados"].clear()
    assert await ia.transcribir(b"OggS") == "El martes de la semana que viene a las 10."
    d = await ia.interpretar(MSG1, {}, ahora)
    assert d["nombre"] == "Juan Pérez"
    assert groq["usados"] == ["whisper-large-v3-turbo", "whisper-large-v3", "openai/gpt-oss-20b", "nuevo/modelo-70b"], groq["usados"]
    groq["usados"].clear()
    await ia.interpretar(MSG1, {}, ahora)
    assert groq["usados"] == ["nuevo/modelo-70b"]  # recuerda el cambio
    print("3. Cambio automático de modelo ok:", g.descartados)

    # Groq sin cupo / caído: pasa a Gemini (y elige el flash estable más nuevo, no el de voz TTS)
    groq["caido"] = True
    assert await ia.transcribir(b"OggS") == "Mañana a las 9 presupuesto."
    d = await ia.interpretar(MSG1, {}, ahora)
    assert d["nombre"] == "Juan Pérez" and d["fecha"] == "2026-12-08"
    assert set(gemini["usados"]) == {"gemini-3.0-flash"}, gemini["usados"]
    print("4. Respaldo con Gemini ok")

    # todo caído: el texto se procesa con reglas y el bot pregunta lo que falte
    gemini["caido"] = True
    try:
        await ia.transcribir(b"OggS"); raise AssertionError("debía fallar")
    except ia.IAError as e:
        print("   audio sin IA ->", e)
    d = await ia.interpretar("mañana a las 10 presupuesto de baño para Ana López en Rivera 1500, cel 099 555 111", {}, ahora)
    assert d == dict(nombre="Ana López", telefono="099555111", direccion="Rivera 1500", fecha="2026-12-05",
                     hora="10:00", tipo="presupuesto", precio="", descripcion="baño"), d
    d = await ia.interpretar("el jueves de la semana que viene presupuesto", {}, ahora)
    assert ia.faltantes(d) == ["direccion"]
    d = await ia.interpretar("Pedro Gómez", d, ahora, preguntando="nombre")
    d = await ia.interpretar("098 765 432", d, ahora, preguntando="telefono")
    d = await ia.interpretar("Chaná 1186 apto 3", d, ahora, preguntando="direccion")
    d = await ia.interpretar("a las 4", d, ahora, preguntando="hora")
    assert d["nombre"] == "Pedro Gómez" and d["telefono"] == "098765432" and d["direccion"] == "Chaná 1186 apto 3" \
        and d["fecha"] == "2026-12-10" and d["hora"] == "16:00" and not ia.faltantes(d), d
    estado = await ia.chequear()
    assert all(e.startswith("❌") for e in estado), estado
    print("5. Sin ninguna IA (solo reglas) ok")
    groq["caido"] = gemini["caido"] = False
    assert any(e.startswith("✅") for e in await ia.chequear())


asyncio.run(pruebas_async())

app = bot.crear_app()
print("6. Bot arma", sum(len(h) for h in app.handlers.values()), "handlers")
print("TODO OK")
