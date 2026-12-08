import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
# Opcional. Chats que pueden usar el bot (ids separados por coma; un grupo tiene id negativo).
# Si está vacío, el bot responde a cualquiera y cada chat tiene su propia agenda.
CHATS_PERMITIDOS = [int(x) for x in os.environ.get("OWNER_CHAT_ID", "").replace(" ", "").split(",")
                    if x.lstrip("-").isdigit()]

TZ = ZoneInfo(os.environ.get("TZ_NAME", "America/Montevideo"))
DB_PATH = os.environ.get("DB_PATH", "data/agenda.db")

# IA online gratuita. Los modelos se eligen solos según lo que cada proveedor tenga disponible.
# Groq (principal): console.groq.com → API Keys
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
# Gemini (respaldo, opcional): aistudio.google.com → Get API key
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# Preferencias opcionales (separadas por coma). Si no existen, se elige otro modelo automáticamente.
GROQ_WHISPER_MODEL = os.environ.get("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo,whisper-large-v3")
GROQ_CHAT_MODEL = os.environ.get("GROQ_CHAT_MODEL", "openai/gpt-oss-20b,openai/gpt-oss-120b")


# Recordatorios: cuántos minutos antes de cada cita (1 día y 2 horas). Para probar se pueden achicar en el .env.
AVISO_1_MINUTOS = int(os.environ.get("AVISO_1_MINUTOS") or 24 * 60)
AVISO_2_MINUTOS = int(os.environ.get("AVISO_2_MINUTOS") or 2 * 60)
# Si una cita no tiene hora, los recordatorios se calculan como si fuera a esta hora.
HORA_SIN_HORA = os.environ.get("HORA_SIN_HORA", "09:00")
