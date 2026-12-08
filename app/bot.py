"""Bot de Telegram de agenda para Sanitaria Tres Cruces."""
import logging
from datetime import datetime, timedelta
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from . import db, fechas, ia
from .config import AVISO_1_MINUTOS, AVISO_2_MINUTOS, CHATS_PERMITIDOS, TELEGRAM_TOKEN, TZ

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

AYUDA = (
    "🎙️ <b>Mandame un audio</b> con el trabajo o presupuesto, por ejemplo:\n"
    "<i>«El martes de la semana que viene a las 10, presupuesto de baño y cocina para Juan Pérez, "
    "Chaná 1186 apartamento 3, teléfono 099 123 456»</i>\n\n"
    "Solo necesito la <b>dirección</b> y el <b>día</b>. El nombre, el teléfono y la hora son opcionales: "
    "los podés agregar después con /editar. También podés escribir en vez de mandar audio.\n\n"
    "⏰ <b>Avisos rápidos</b>: «avisame en 10 minutos que llame a Juan», "
    "«recordame mañana a las 8 que lleve la llave».\n\n"
    "<b>Comandos</b>\n"
    "/agenda – próximos trabajos, presupuestos y avisos\n"
    "/editar <i>N</i> – modificar o completar el N° <i>N</i> (ej. «el teléfono es 099…»)\n"
    "/avisame <i>10</i> <i>texto</i> – aviso en 10 minutos\n"
    "/hecho <i>N</i> – marcar como hecho (no manda más recordatorios)\n"
    "/borrar <i>N</i> – borrar\n"
    "/cancelar – descartar lo que estás cargando\n"
    "/estado – ver si la IA está funcionando\n\n"
    "⏰ Te aviso 1 día antes y 2 horas antes de cada uno (si no tiene hora, el día antes y ese mismo día a la mañana)."
)


# ---------------------------------------------------------------- formato

def fecha_larga(fecha: str) -> str:
    try:
        d = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        return "—"
    hoy = datetime.now(TZ).date()
    rel = {0: " (hoy)", 1: " (mañana)"}.get((d - hoy).days, "")
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}{rel}"


def ficha(d: dict, cita_id: int | None = None) -> str:
    tipo = (d.get("tipo") or "").capitalize() or "Trabajo/presupuesto"
    titulo = f"<b>{escape(tipo)}</b>" + (f" · N° {cita_id}" if cita_id else "")
    filas = [
        titulo,
        f"📅 {escape(fecha_larga(d.get('fecha', '')))}  🕐 {escape(d.get('hora') or 'sin hora')}",
        f"👤 {escape(d.get('nombre') or '—')}",
        f"📞 {escape(d.get('telefono') or '—')}",
        f"📍 {escape(d.get('direccion') or '—')}",
    ]
    if d.get("descripcion"):
        filas.append(f"🔧 {escape(d['descripcion'])}")
    if d.get("precio"):
        filas.append(f"💲 {escape(d['precio'])}")
    return "\n".join(filas)


# ---------------------------------------------------------------- estado del borrador
# context.user_data["borrador"] = {"datos": {...}, "editando": id | None, "transcripcion": str}

def _borrador(ctx) -> dict | None:
    return ctx.user_data.get("borrador")


def permitido(update: Update) -> bool:
    """Sin OWNER_CHAT_ID en el .env, cualquier chat puede usar el bot (cada uno con su agenda)."""
    chat = update.effective_chat
    return bool(chat) and (not CHATS_PERMITIDOS or chat.id in CHATS_PERMITIDOS)


async def _no_autorizado(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_message:
        await update.effective_message.reply_text("Este bot es privado.")


# ---------------------------------------------------------------- comandos

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Hola, soy la agenda de <b>Sanitaria Tres Cruces</b>.\n\n" + AYUDA
        + f"\n\n<i>Chat id: {update.effective_chat.id}</i>", parse_mode=ParseMode.HTML
    )


async def cmd_agenda(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    hoy = datetime.now(TZ).date().isoformat()
    chat = update.effective_chat.id
    citas = db.proximas(hoy, chat_id=chat)
    avisos = db.avisos_pendientes(chat)
    if not citas and not avisos:
        await update.message.reply_text("No hay trabajos, presupuestos ni avisos pendientes. 🎉")
        return
    bloques, dia_actual = [], None
    for c in citas[:40]:
        if c["fecha"] != dia_actual:
            dia_actual = c["fecha"]
            bloques.append(f"\n<b>📅 {escape(fecha_larga(c['fecha']).capitalize())}</b>")
        tipo = "💲" if c["tipo"] == "presupuesto" else "🔧"
        quien = f" {escape(c['nombre'])} –" if c["nombre"] else ""
        bloques.append(
            f"<b>N° {c['id']}</b> · {escape(c['hora'] or 'sin hora')} {tipo}{quien} "
            f"{escape(c['direccion'])}" + (f" ({escape(c['descripcion'])})" if c["descripcion"] else "")
        )
    if len(citas) > 40:
        bloques.append(f"\n… y {len(citas) - 40} más.")
    if avisos:
        bloques.append("\n<b>⏰ Avisos</b>")
        for a in avisos[:20]:
            cuando = datetime.fromisoformat(a["cuando"]).astimezone(TZ)
            bloques.append(f"{escape(fecha_larga(cuando.date().isoformat()))} {cuando:%H:%M} – {escape(a['texto'])}")
    await update.message.reply_text("\n".join(bloques).strip(), parse_mode=ParseMode.HTML)


async def agendar_aviso(msg, cuando: datetime, que: str):
    db.crear_aviso(cuando, que, msg.chat_id)
    minutos = max(1, round((cuando - datetime.now(TZ)).total_seconds() / 60))
    en = f"en {minutos} min" if minutos < 60 else f"en {minutos // 60} h {minutos % 60:02d} min" \
        if minutos < 24 * 60 else fecha_larga(cuando.date().isoformat())
    await msg.reply_text(f"⏰ Listo, te aviso {en} (a las {cuando:%H:%M}):\n<b>{escape(que)}</b>",
                         parse_mode=ParseMode.HTML)


async def cmd_avisame(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/avisame 10 llamar a Juan  |  /avisame en media hora sacar presupuesto"""
    args = list(ctx.args)
    if args and args[0].isdigit():
        minutos, que = int(args[0]), " ".join(args[1:]).strip() or "Recordatorio"
        if 0 < minutos <= 60 * 24 * 60:
            await agendar_aviso(update.message, datetime.now(TZ) + timedelta(minutes=minutos), que)
            return
    r = fechas.resolver_aviso("avisame " + " ".join(args), datetime.now(TZ))
    if not r:
        await update.message.reply_text(
            "Decime en cuánto: /avisame 10 llamar a Juan (en minutos), "
            "o mandá un audio: «avisame en media hora que…»")
        return
    await agendar_aviso(update.message, *r)


def _id_de_args(ctx) -> int | None:
    try:
        return int(ctx.args[0].lstrip("#N°n°"))
    except (IndexError, ValueError):
        return None


async def cmd_editar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cita_id = _id_de_args(ctx)
    cita = db.obtener(cita_id, update.effective_chat.id) if cita_id else None
    if not cita:
        await update.message.reply_text("Decime cuál: /editar N (el número lo ves en /agenda).")
        return
    ctx.user_data["borrador"] = {
        "datos": {k: cita.get(k) or "" for k in db.CAMPOS},
        "editando": cita_id,
        "transcripcion": cita.get("transcripcion") or "",
    }
    cambio = " ".join(ctx.args[1:]).strip()
    if cambio:
        await procesar(update, ctx, cambio)
        return
    await update.message.reply_text(
        ficha(cita, cita_id) + "\n\n✏️ Mandame un audio o texto con lo que querés cambiar "
        "(ej. «pasalo al jueves a las 4 de la tarde»).",
        parse_mode=ParseMode.HTML,
    )


async def cmd_hecho(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cita_id = _id_de_args(ctx)
    if not cita_id or not db.obtener(cita_id, update.effective_chat.id):
        await update.message.reply_text("Decime cuál: /hecho N")
        return
    db.marcar_hecho(cita_id)
    await update.message.reply_text(f"✅ N° {cita_id} marcado como hecho.")


async def cmd_borrar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cita_id = _id_de_args(ctx)
    cita = db.obtener(cita_id, update.effective_chat.id) if cita_id else None
    if not cita:
        await update.message.reply_text("Decime cuál: /borrar N")
        return
    botones = InlineKeyboardMarkup([[
        InlineKeyboardButton("🗑️ Sí, borrar", callback_data=f"borrar:{cita_id}"),
        InlineKeyboardButton("No", callback_data="nada"),
    ]])
    await update.message.reply_text(
        ficha(cita, cita_id) + "\n\n¿Lo borro?", parse_mode=ParseMode.HTML, reply_markup=botones
    )


async def cmd_cancelar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.pop("borrador", None)
    await update.message.reply_text("Listo, descartado.")


# ---------------------------------------------------------------- audio y texto

async def on_voz(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    archivo = msg.voice or msg.audio
    aviso = await msg.reply_text("🎧 Escuchando…")
    if archivo.file_size and archivo.file_size > 20 * 1024 * 1024:
        await aviso.edit_text("El audio es muy largo. Mandá uno más corto.")
        return
    try:
        audio = bytes(await (await archivo.get_file()).download_as_bytearray())
        texto = await ia.transcribir(audio)
    except ia.IAError as e:
        await aviso.edit_text(str(e))
        return
    except Exception:
        log.exception("Error transcribiendo")
        await aviso.edit_text("No pude pasar el audio a texto. Probá de nuevo o escribilo.")
        return
    if not texto:
        await aviso.edit_text("No escuché nada en el audio. 🤔 Probá de nuevo.")
        return
    await aviso.edit_text(f"📝 <i>{escape(texto)}</i>", parse_mode=ParseMode.HTML)
    await procesar(update, ctx, texto)


async def on_texto(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await procesar(update, ctx, update.message.text)


async def procesar(update: Update, ctx: ContextTypes.DEFAULT_TYPE, texto: str):
    msg = update.effective_message
    aviso = fechas.resolver_aviso(texto, datetime.now(TZ))
    if aviso:  # "avisame en 10 minutos que…": aviso rápido, no toca lo que se esté cargando
        await agendar_aviso(msg, *aviso)
        return
    b = _borrador(ctx) or {"datos": {}, "editando": None, "transcripcion": ""}
    try:
        await ctx.bot.send_chat_action(msg.chat_id, "typing")
        datos = await ia.interpretar(texto, b["datos"], preguntando=b.get("preguntando"))
    except ia.IAError as e:
        await msg.reply_text(str(e))
        return

    b["datos"] = datos
    b["transcripcion"] = (b["transcripcion"] + "\n" + texto).strip()
    ctx.user_data["borrador"] = b

    falta = ia.faltantes(datos)
    nota = ""
    if falta:
        # se pregunta de a un dato: así la respuesta corta ("Pedro", "Chaná 1186") se asigna sin dudas
        b["preguntando"] = falta[0]
        await msg.reply_text(
            ficha(datos, b["editando"]) + f"\n\n❓ <b>{escape(ia.PREGUNTAS[falta[0]])}</b>"
            "\n(/cancelar para descartar)",
            parse_mode=ParseMode.HTML,
        )
        return
    b["preguntando"] = None

    inicio = ia.inicio_cita(datos)
    if (inicio and inicio < datetime.now(TZ)) or datos["fecha"] < datetime.now(TZ).date().isoformat():
        nota += "\n\n⚠️ Esa fecha y hora ya pasaron. Revisalo."
    opcionales = [n for k, n in (("nombre", "nombre"), ("telefono", "teléfono"), ("hora", "hora")) if not datos.get(k)]
    if opcionales and not b["editando"]:
        nota += f"\n\n<i>Sin {' ni '.join(opcionales)}: lo podés agregar después con /editar.</i>"
    botones = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Guardar", callback_data="guardar"),
        InlineKeyboardButton("❌ Cancelar", callback_data="cancelar"),
    ]])
    pie = "\n\n¿Guardo los cambios? Si algo está mal, mandame la corrección." if b["editando"] else \
        "\n\n¿Lo agendo? Si algo está mal, mandame la corrección."
    await msg.reply_text(ficha(datos, b["editando"]) + nota + pie, parse_mode=ParseMode.HTML, reply_markup=botones)


# ---------------------------------------------------------------- botones

async def on_boton(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not permitido(update):
        return
    chat = q.message.chat_id
    accion = q.data
    if accion.startswith(("borrar:", "hecho:")) and not db.obtener(int(accion.split(":")[1]), chat):
        await q.edit_message_reply_markup(None)
        return

    if accion == "guardar":
        b = _borrador(ctx)
        if not b or ia.faltantes(b["datos"]):
            await q.edit_message_reply_markup(None)
            await q.message.reply_text("No hay nada para guardar (o faltan datos).")
            return
        if b["editando"]:
            db.actualizar(b["editando"], b["datos"])
            cita_id, texto = b["editando"], "✏️ Cambios guardados"
        else:
            cita_id = db.crear(b["datos"], b["transcripcion"], chat)
            texto = "✅ Agendado"
        ctx.user_data.pop("borrador", None)
        await q.edit_message_text(
            f"{texto}\n\n" + ficha(db.obtener(cita_id), cita_id), parse_mode=ParseMode.HTML
        )
    elif accion == "cancelar":
        ctx.user_data.pop("borrador", None)
        await q.edit_message_text("❌ Descartado.")
    elif accion.startswith("borrar:"):
        db.borrar(int(accion.split(":")[1]))
        await q.edit_message_text("🗑️ Borrado.")
    elif accion.startswith("hecho:"):
        db.marcar_hecho(int(accion.split(":")[1]))
        await q.edit_message_reply_markup(None)
        await q.message.reply_text("✅ Marcado como hecho.")
    else:
        await q.edit_message_reply_markup(None)


# ---------------------------------------------------------------- recordatorios

def avisos_debidos(citas: list[dict], ahora: datetime) -> list[tuple[dict, int]]:
    """Devuelve (cita, 1|2) para cada recordatorio que toca mandar ahora."""
    salida = []
    for c in citas:
        inicio = ia.inicio_para_avisos(c)
        if not inicio or inicio <= ahora:
            continue
        faltan_min = (inicio - ahora).total_seconds() / 60
        if faltan_min <= AVISO_2_MINUTOS and not c["aviso_2"]:
            salida.append((c, 2))
        elif faltan_min <= AVISO_1_MINUTOS and not c["aviso_1"]:
            salida.append((c, 1))
    return salida


async def job_recordatorios(ctx: ContextTypes.DEFAULT_TYPE):
    ahora = datetime.now(TZ)
    for a in db.avisos_vencidos(ahora):
        if a["chat_id"] is None:  # no se sabe a quién mandarlo
            db.marcar_aviso_enviado(a["id"])
            continue
        try:
            await ctx.bot.send_message(a["chat_id"], f"⏰ <b>Aviso</b>\n\n{escape(a['texto'])}", parse_mode=ParseMode.HTML)
            db.marcar_aviso_enviado(a["id"])
        except Exception:
            log.exception("No se pudo mandar el aviso %s", a["id"])

    for cita, cual in avisos_debidos(db.pendientes_de_aviso(), ahora):
        if cita["chat_id"] is None:
            db.marcar_aviso(cita["id"], cual)
            continue
        inicio = ia.inicio_para_avisos(cita)
        minutos = int((inicio - ahora).total_seconds() // 60)
        cuando = f"en {minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"en {minutos} min"
        if not cita["hora"]:
            cuando = "hoy" if inicio.date() == ahora.date() else "mañana"
        titulo = "⏰ <b>Recordatorio – mañana</b>" if cual == 1 and inicio.date() != ahora.date() \
            else f"⏰ <b>Recordatorio – {cuando}</b>"
        botones = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Hecho", callback_data=f"hecho:{cita['id']}")]])
        try:
            await ctx.bot.send_message(
                cita["chat_id"], f"{titulo}\n\n{ficha(cita, cita['id'])}",
                parse_mode=ParseMode.HTML, reply_markup=botones,
            )
            db.marcar_aviso(cita["id"], cual)
        except Exception:
            log.exception("No se pudo mandar el recordatorio de la cita %s", cita["id"])


# ---------------------------------------------------------------- estado de la IA

async def cmd_estado(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    estado = await ia.chequear()
    texto = "\n".join(estado) if estado else "❌ No hay ninguna clave de IA configurada."
    await update.message.reply_text(
        f"🤖 <b>Estado de la IA</b>\n{escape(texto)}\n\n"
        "Si la IA no anda, los mensajes de texto siguen funcionando: saco los datos con reglas "
        "y te pregunto lo que falte.",
        parse_mode=ParseMode.HTML,
    )


async def job_chequeo_ia(ctx: ContextTypes.DEFAULT_TYPE):
    """Avisa solo cuando la IA deja de funcionar o vuelve, a los chats configurados y a los que usan la agenda."""
    estado = await ia.chequear()
    anda = any(e.startswith("✅") for e in estado)
    antes = ctx.bot_data.get("ia_anda", True)
    ctx.bot_data["ia_anda"] = anda
    if anda == antes:
        return
    if anda:
        texto = "✅ La IA volvió a funcionar."
    else:
        texto = ("⚠️ <b>La IA de voz no está respondiendo.</b>\n"
                 + escape("\n".join(estado) or "Sin claves configuradas.")
                 + "\n\nMientras tanto mandame los datos por texto. Revisá las claves en el .env "
                 "o agregá GEMINI_API_KEY como respaldo.")
    for chat in set(CHATS_PERMITIDOS) | db.chats():
        try:
            await ctx.bot.send_message(chat, texto, parse_mode=ParseMode.HTML)
        except Exception:
            log.exception("No se pudo avisar al chat %s", chat)


# ---------------------------------------------------------------- arranque

async def _post_init(app: Application):
    await app.bot.set_my_commands([
        ("agenda", "Próximos trabajos y presupuestos"),
        ("editar", "Modificar o completar uno: /editar N"),
        ("avisame", "Aviso rápido: /avisame 10 llamar a Juan"),
        ("hecho", "Marcar como hecho: /hecho N"),
        ("borrar", "Borrar uno: /borrar N"),
        ("cancelar", "Descartar lo que estás cargando"),
        ("estado", "Ver si la IA está funcionando"),
        ("start", "Ayuda"),
    ])


def crear_app() -> Application:
    app = Application.builder().token(TELEGRAM_TOKEN).post_init(_post_init).build()

    # sin OWNER_CHAT_ID en el .env: abierto a cualquier chat
    dueno = filters.Chat(chat_id=CHATS_PERMITIDOS) if CHATS_PERMITIDOS else filters.ALL
    app.add_handler(CommandHandler(["start", "ayuda", "help"], cmd_start, filters=dueno))
    app.add_handler(CommandHandler("agenda", cmd_agenda, filters=dueno))
    app.add_handler(CommandHandler(["editar", "modificar"], cmd_editar, filters=dueno))
    app.add_handler(CommandHandler("hecho", cmd_hecho, filters=dueno))
    app.add_handler(CommandHandler("borrar", cmd_borrar, filters=dueno))
    app.add_handler(CommandHandler("cancelar", cmd_cancelar, filters=dueno))
    app.add_handler(CommandHandler("estado", cmd_estado, filters=dueno))
    app.add_handler(CommandHandler(["avisame", "recordame"], cmd_avisame, filters=dueno))
    app.add_handler(MessageHandler(dueno & (filters.VOICE | filters.AUDIO), on_voz))
    app.add_handler(MessageHandler(dueno & filters.TEXT & ~filters.COMMAND, on_texto))
    app.add_handler(CallbackQueryHandler(on_boton))  # on_boton revisa el chat y de quién es la cita
    if CHATS_PERMITIDOS:
        app.add_handler(MessageHandler(~dueno, _no_autorizado))

    app.job_queue.run_repeating(job_recordatorios, interval=30, first=10)
    app.job_queue.run_repeating(job_chequeo_ia, interval=6 * 3600, first=30)
    return app


def main():
    if not TELEGRAM_TOKEN:
        raise SystemExit("Falta TELEGRAM_TOKEN en el .env")
    if not ia.PROVEEDORES:
        log.warning("Sin GROQ_API_KEY ni GEMINI_API_KEY: solo funcionan los mensajes de texto (sin audios).")
    db.init()
    app = crear_app()
    log.info("Bot iniciado")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
