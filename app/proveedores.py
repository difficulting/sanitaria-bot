"""Proveedores de IA online gratuitos, intercambiables.

Para que el bot no dependa de un modelo puntual:
- Ningún modelo está fijo en el código: cada proveedor consulta qué modelos tiene disponibles y elige
  el mejor según preferencias. Si un modelo desaparece, elige otro solo y reintenta.
- Si un proveedor falla (caído, sin cupo, cerró el plan gratis), se pasa al siguiente.
- Solo se usan funciones básicas que todos los proveedores tienen (texto y modo JSON simple)."""
import base64
import json
import logging
import re
import time

import aiohttp

log = logging.getLogger(__name__)


class FalloProveedor(Exception):
    def __init__(self, msg: str, cupo: bool = False, modelo: bool = False):
        super().__init__(msg)
        self.cupo = cupo        # se agotó el cupo gratis (429)
        self.modelo = modelo    # el modelo ya no existe / no sirve


def _es_error_de_modelo(status: int, cuerpo: str) -> bool:
    c = cuerpo.lower()
    return status == 404 or (status == 400 and "model" in c and any(
        p in c for p in ("decommission", "not found", "does not exist", "not supported", "deprecated", "unknown")))


def _version(nombre: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)", nombre)
    return float(m[1]) if m else 0.0


class Proveedor:
    nombre = "?"
    REFRESCO = 24 * 3600  # se vuelve a consultar la lista de modelos una vez por día

    def __init__(self, clave: str, voz_pref: str = "", chat_pref: str = ""):
        self.clave = clave
        self.voz_pref = [m for m in voz_pref.split(",") if m]
        self.chat_pref = [m for m in chat_pref.split(",") if m]
        self._modelos: list[str] = []
        self._cuando = 0.0
        self.descartados: set[str] = set()

    async def _http(self, metodo, url, **kw):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
                async with s.request(metodo, url, **kw) as r:
                    cuerpo = await r.text()
                    if r.status == 429:
                        raise FalloProveedor(f"{self.nombre}: sin cupo gratis por ahora", cupo=True)
                    if _es_error_de_modelo(r.status, cuerpo):
                        raise FalloProveedor(f"{self.nombre}: modelo no disponible ({cuerpo[:200]})", modelo=True)
                    if r.status >= 400:
                        raise FalloProveedor(f"{self.nombre}: HTTP {r.status} {cuerpo[:300]}")
                    return json.loads(cuerpo)
        except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError) as e:
            raise FalloProveedor(f"{self.nombre}: error de conexión ({e})") from e

    async def modelos(self, forzar=False) -> list[str]:
        vencido = time.time() - self._cuando > self.REFRESCO
        if forzar or not self._modelos or vencido:
            if vencido:
                self.descartados.clear()  # un error pasajero no bloquea un modelo para siempre
            self._modelos = await self._listar()
            self._cuando = time.time()
            log.info("%s: %d modelos disponibles", self.nombre, len(self._modelos))
        return self._modelos

    async def _elegir(self, preferidos: list[str], filtro, orden) -> list[str]:
        disponibles = [m for m in await self.modelos() if m not in self.descartados]
        candidatos = [m for m in preferidos if m in disponibles]
        candidatos += sorted((m for m in disponibles if filtro(m) and m not in candidatos), key=orden, reverse=True)
        if not candidatos:
            raise FalloProveedor(f"{self.nombre}: no hay ningún modelo que sirva", modelo=True)
        return candidatos

    async def _con_reintento(self, preferidos, filtro, orden, llamada):
        """Prueba el mejor modelo; si ya no existe, refresca la lista y prueba el siguiente."""
        ultimo = None
        for intento in range(3):
            candidatos = await self._elegir(preferidos, filtro, orden)
            modelo = candidatos[0]
            try:
                return await llamada(modelo)
            except FalloProveedor as e:
                if not e.modelo:
                    raise
                log.warning("%s: el modelo %s no está disponible, busco otro", self.nombre, modelo)
                self.descartados.add(modelo)
                await self.modelos(forzar=True)
                ultimo = e
        raise ultimo

    async def chequear(self) -> str:
        """Devuelve qué modelos usaría (o lanza FalloProveedor)."""
        await self.modelos(forzar=True)
        voz = (await self._elegir(self.voz_pref, self._es_voz, self._orden_voz))[0]
        chat = (await self._elegir(self.chat_pref, self._es_chat, self._orden_chat))[0]
        return f"{self.nombre}: voz={voz}, datos={chat}"

    async def transcribir(self, audio: bytes, pista: str) -> str:
        return await self._con_reintento(self.voz_pref, self._es_voz, self._orden_voz,
                                         lambda m: self._transcribir(m, audio, pista))

    async def extraer(self, sistema: str, usuario: str) -> dict:
        return await self._con_reintento(self.chat_pref, self._es_chat, self._orden_chat,
                                         lambda m: self._extraer(m, sistema, usuario))

    # a implementar por cada proveedor
    async def _listar(self) -> list[str]: ...
    def _es_voz(self, m: str) -> bool: ...
    def _es_chat(self, m: str) -> bool: ...
    def _orden_voz(self, m: str): return _version(m)
    def _orden_chat(self, m: str): return _version(m)


def _json_de(texto: str) -> dict:
    texto = texto.strip()
    m = re.search(r"\{.*\}", texto, re.S)  # por si el modelo agrega texto o ``` alrededor
    if not m:
        raise FalloProveedor("respuesta sin JSON")
    try:
        return json.loads(m[0])
    except json.JSONDecodeError as e:
        raise FalloProveedor("JSON inválido") from e


# ---------------------------------------------------------------- Groq (API estilo OpenAI)

class Groq(Proveedor):
    nombre = "Groq"
    URL = "https://api.groq.com/openai/v1"
    _NO_CHAT = re.compile(r"whisper|guard|tts|orpheus|playai|distil|compound|embed|vision|audio|allam", re.I)

    def _h(self):
        return {"Authorization": f"Bearer {self.clave}"}

    async def _listar(self):
        datos = await self._http("GET", f"{self.URL}/models", headers=self._h())
        return [m["id"] for m in datos.get("data", []) if m.get("active", True)]

    def _es_voz(self, m):
        return "whisper" in m.lower()

    def _orden_voz(self, m):
        return ("turbo" in m, "large" in m, _version(m))

    def _es_chat(self, m):
        return not self._NO_CHAT.search(m)

    def _orden_chat(self, m):
        # preferir modelos conocidos por seguir bien instrucciones; después, los más nuevos
        familia = 3 if "gpt-oss" in m else 2 if "llama" in m else 1 if "qwen" in m else 0
        tam = re.search(r"(\d+)b", m.lower())
        return (familia, -abs(int(tam[1]) - 30) if tam else -999, _version(m))

    async def _transcribir(self, modelo, audio, pista):
        form = aiohttp.FormData()
        form.add_field("file", audio, filename="audio.ogg", content_type="audio/ogg")
        form.add_field("model", modelo)
        form.add_field("language", "es")
        form.add_field("response_format", "json")
        form.add_field("prompt", pista)
        datos = await self._http("POST", f"{self.URL}/audio/transcriptions", headers=self._h(), data=form)
        return (datos.get("text") or "").strip()

    async def _extraer(self, modelo, sistema, usuario):
        cuerpo = {
            "model": modelo,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
            "response_format": {"type": "json_object"},  # modo JSON simple: lo soportan todos los modelos
            "temperature": 0,
        }
        datos = await self._http("POST", f"{self.URL}/chat/completions", headers=self._h(), json=cuerpo)
        try:
            return _json_de(datos["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError) as e:
            raise FalloProveedor("respuesta inesperada") from e


# ---------------------------------------------------------------- Google Gemini (plan gratis)

class Gemini(Proveedor):
    nombre = "Gemini"
    URL = "https://generativelanguage.googleapis.com/v1beta"
    _NO = re.compile(r"tts|image|live|embed|audio|robotics|computer|learnlm|gemma|aqa|veo|imagen|nano", re.I)

    def _h(self):
        return {"x-goog-api-key": self.clave}

    async def _listar(self):
        datos = await self._http("GET", f"{self.URL}/models?pageSize=200", headers=self._h())
        return [m["name"].removeprefix("models/") for m in datos.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]

    def _sirve(self, m):
        return m.startswith("gemini") and "flash" in m and not self._NO.search(m)

    _es_voz = _sirve
    _es_chat = _sirve

    def _orden(self, m):
        # estable antes que preview/experimental, después la versión más nueva; "lite" tiene más cupo gratis
        estable = not re.search(r"preview|exp|latest", m)
        return (estable, _version(m), "lite" in m)

    _orden_voz = _orden
    _orden_chat = _orden

    async def _generar(self, modelo, partes, sistema=None, json_salida=False):
        cuerpo = {"contents": [{"parts": partes}], "generationConfig": {"temperature": 0}}
        if sistema:
            cuerpo["systemInstruction"] = {"parts": [{"text": sistema}]}
        if json_salida:
            cuerpo["generationConfig"]["responseMimeType"] = "application/json"
        datos = await self._http("POST", f"{self.URL}/models/{modelo}:generateContent", headers=self._h(), json=cuerpo)
        try:
            return "".join(p.get("text", "") for p in datos["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError) as e:
            raise FalloProveedor("respuesta inesperada de Gemini") from e

    async def _transcribir(self, modelo, audio, pista):
        partes = [
            {"inline_data": {"mime_type": "audio/ogg", "data": base64.b64encode(audio).decode()}},
            {"text": "Transcribí este audio en español de Uruguay, palabra por palabra. "
                     f"Contexto: {pista} Respondé solo con la transcripción, sin comentarios."},
        ]
        return (await self._generar(modelo, partes)).strip()

    async def _extraer(self, modelo, sistema, usuario):
        return _json_de(await self._generar(modelo, [{"text": usuario}], sistema=sistema, json_salida=True))
