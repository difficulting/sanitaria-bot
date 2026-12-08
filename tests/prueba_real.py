"""Prueba con la IA REAL (usa las claves del .env; gasta un poco del cupo gratis).
Uso:  python -X utf8 tests/prueba_real.py [archivo de audio o video]

Sin archivo, solo prueba la extracción de datos con frases de ejemplo.
Con archivo (mp4, ogg, mp3...), además lo pasa a audio liviano y lo transcribe.
Para convertir el video necesita PyAV (pip install av); el bot en sí no lo necesita."""
import asyncio
import io
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # para leer el .env de la carpeta del bot

from app import ia  # noqa: E402
from app.config import TZ  # noqa: E402

FRASES = [
    "El martes de la semana que viene a las 10, presupuesto de baño y cocina para Juan Pérez, "
    "Chaná 1186 apartamento 3, teléfono 099 123 456",
    "Mañana a las 3 de la tarde cambiar el calefón a María Rodríguez en 18 de Julio 2050, cobrar 4500, cel 091 555 222",
    "Sábado de la semana que viene a las 9 destapar cañería en Rivera 1500",
]


def a_ogg(ruta: str, max_seg: int = 600) -> bytes:
    """Extrae el audio a Ogg/Opus mono (como las notas de voz de Telegram)."""
    import av

    salida = io.BytesIO()
    with av.open(ruta) as ent, av.open(salida, "w", format="ogg") as sal:
        st = sal.add_stream("libopus", rate=48000, layout="mono")
        st.bit_rate = 32000
        rs = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for frame in ent.decode(audio=0):
            if frame.time is not None and frame.time > max_seg:
                break
            for f in rs.resample(frame):
                for p in st.encode(f):
                    sal.mux(p)
        for p in st.encode(None):
            sal.mux(p)
    return salida.getvalue()


async def main():
    if not ia.PROVEEDORES:
        sys.exit("No hay GROQ_API_KEY ni GEMINI_API_KEY en el .env")

    print("Estado de la IA:")
    for e in await ia.chequear():
        print("  ", e)

    ahora = datetime.now(TZ)
    print(f"\nExtracción de datos (hoy es {ahora:%A %d/%m/%Y}):")
    for frase in FRASES:
        d = await ia.interpretar(frase, {}, ahora)
        print(f"\n  «{frase}»")
        for k, v in d.items():
            print(f"     {k:12} {v}")
        print("     faltan:", ", ".join(ia.faltantes(d)) or "nada")

    if len(sys.argv) > 1:
        audio = a_ogg(sys.argv[1])
        print(f"\nTranscripción de {os.path.basename(sys.argv[1])} ({len(audio) // 1024} KB de audio):")
        texto = await ia.transcribir(audio)
        print("  ", texto)


asyncio.run(main())
