"""PWA: agenda web de solo consulta (más marcar hecho). Corre en el mismo proceso que el bot."""
import hmac
import logging
import os
from datetime import datetime, timedelta

from aiohttp import web

from . import db
from .config import TZ, WEB_PORT, WEB_TOKEN

log = logging.getLogger("web")
STATIC = os.path.join(os.path.dirname(__file__), "static")


def _autorizado(req: web.Request) -> bool:
    token = req.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    return bool(WEB_TOKEN) and hmac.compare_digest(token, WEB_TOKEN)


@web.middleware
async def _auth(req: web.Request, handler):
    if req.path.startswith("/api/") and not _autorizado(req):
        return web.json_response({"error": "no autorizado"}, status=401)
    return await handler(req)


async def api_citas(req: web.Request):
    desde = (datetime.now(TZ).date() - timedelta(days=7)).isoformat()
    return web.json_response({"hoy": datetime.now(TZ).date().isoformat(), "citas": db.proximas(desde, incluir_hechas=True)})


async def api_hecho(req: web.Request):
    cita_id = int(req.match_info["id"])
    cuerpo = await req.json() if req.can_read_body else {}
    db.marcar_hecho(cita_id, bool(cuerpo.get("hecho", True)))
    return web.json_response({"ok": True})


async def index(req: web.Request):
    return web.FileResponse(os.path.join(STATIC, "index.html"))


async def iniciar():
    if not WEB_TOKEN:
        log.warning("WEB_TOKEN vacío: la PWA queda desactivada.")
        return
    app = web.Application(middlewares=[_auth])
    app.router.add_get("/", index)
    app.router.add_get("/api/citas", api_citas)
    app.router.add_post("/api/citas/{id:\\d+}/hecho", api_hecho)
    app.router.add_static("/", STATIC)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEB_PORT).start()
    log.info("PWA en el puerto %s", WEB_PORT)
