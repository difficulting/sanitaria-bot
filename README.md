# Bot de agenda – Sanitaria Tres Cruces

Bot de Telegram para agendar trabajos y presupuestos **mandando un audio**. Todo gratis: la IA es online (planes gratuitos de **Groq** y **Google Gemini**) y el bot usa menos de 100 MB de RAM en la VPS.

1. El dueño manda un audio (o un texto): *«el martes de la semana que viene a las 10, presupuesto de baño y cocina para Juan Pérez, Chaná 1186 apto 3, teléfono 099 123 456»*.
2. La IA pasa el audio a texto y saca los datos: nombre, teléfono, dirección, tipo, precio y descripción.
3. **La fecha y la hora las calcula el código** ([app/fechas.py](app/fechas.py)), no la IA, para que siempre den bien: «sábado de la semana que viene» es el sábado de la semana siguiente (semanas de lunes a domingo), no el de mañana. «A las 3» se toma como 15:00 (horario de trabajo).
4. Solo son obligatorios la **dirección** y el **día**; si falta alguno, **el bot lo pregunta**. Nombre, teléfono y hora son opcionales y se agregan después con `/editar`.
5. Muestra un resumen con la fecha escrita completa («martes 8 de diciembre») y botones **Guardar / Cancelar**. Si algo quedó mal, se corrige con otro audio («no, es a las 11»).
6. **Recordatorios por Telegram: 1 día antes y 2 horas antes**, con un botón «✅ Hecho». Si la cita no tiene hora: el día antes a las 9:00 y ese día a las 7:00.
7. **Avisos rápidos**: «avisame en 10 minutos que llame a Juan», «recordame mañana a las 8 que lleve la llave».

**Quién lo puede usar:** si `OWNER_CHAT_ID` está vacío, responde a cualquiera que le escriba y cada chat (persona o grupo) tiene su propia agenda: ve y modifica solo lo suyo, y los recordatorios llegan al chat donde se agendó. Para que sea privado, poné en `OWNER_CHAT_ID` los chat id permitidos separados por coma.

## Pensado para durar (no depende de un modelo de IA)

| Si pasa esto… | …el bot hace esto |
|---|---|
| El proveedor da de baja un modelo | **Elige otro solo.** Ningún modelo está fijo en el código: el bot consulta qué modelos hay y usa el mejor. Si el que usaba desaparece, busca otro y reintenta. No hay que tocar nada. |
| Groq se cae, se queda sin cupo o cierra el plan gratis | **Pasa a Google Gemini** (si cargaste `GEMINI_API_KEY`). |
| No responde ninguna IA | **Los mensajes de texto siguen funcionando:** los datos se sacan con reglas ([app/reglas.py](app/reglas.py)) y el bot pregunta lo que no entendió. Los audios no funcionan hasta que vuelva la IA, y el bot pide que escribas. |
| La IA deja de andar | **Te avisa por Telegram** (revisa cada 6 horas) y te avisa cuando vuelve. `/estado` muestra en cualquier momento qué proveedor y qué modelos está usando. |

Solo se usan funciones básicas que tienen todos los proveedores (texto y modo JSON simple). Si algún día aparece otro proveedor gratis, se agrega como una clase más en [app/proveedores.py](app/proveedores.py).

## Comandos

| Comando | Qué hace |
|---|---|
| `/agenda` | Lista los próximos trabajos, presupuestos y avisos, con su número |
| `/editar N` | Modifica o completa el N° N. Después mandás un audio o texto con el cambio («pasalo al jueves a las 4», «el teléfono es 099…»). También funciona `/editar 5 pasalo al jueves`. Si cambia la fecha o la hora, los recordatorios se reprograman. |
| `/avisame 10 texto` | Aviso rápido dentro de 10 minutos (también por audio: «avisame en media hora que…») |
| `/hecho N` | Lo marca como hecho y deja de mandar recordatorios |
| `/borrar N` | Lo borra (pide confirmación) |
| `/cancelar` | Descarta lo que estás cargando |
| `/estado` | Muestra si la IA está funcionando y con qué modelos |

## Puesta en marcha en la VPS (Docker)

### 1. Crear el bot en Telegram
Hablale a **@BotFather** → `/newbot` → copiá el token.

### 2. Claves gratis de IA (sin tarjeta)
- **Groq** (principal): https://console.groq.com → API Keys → Create API Key.
- **Gemini** (respaldo, recomendado): https://aistudio.google.com → Get API key.

### 3. Subir y arrancar
```bash
# en la VPS (necesita Docker y docker compose)
cd sanitaria-bot
cp .env.example .env
nano .env        # completá TELEGRAM_TOKEN y GROQ_API_KEY (y GEMINI_API_KEY si querés respaldo)
docker compose up -d --build
```

### 4. Probar
- En Telegram mandale `/estado` al bot para confirmar que la IA anda.
- Opcional, para que solo lo usen ciertos chats: `/start` te dice el **chat id**; ponelo en `OWNER_CHAT_ID` del `.env` (varios, separados por coma) y reiniciá: `docker compose up -d`.
- En un grupo, con el modo privacidad de Telegram activado el bot solo ve los comandos y las respuestas a sus mensajes. Para que escuche todos los audios del grupo: @BotFather → `/setprivacy` → Disable, y volvé a agregar el bot al grupo.

### Comandos útiles
```bash
docker compose logs -f          # ver qué está haciendo
docker compose restart          # reiniciar
docker compose up -d --build    # actualizar después de cambiar el código
docker compose cp bot:/data/agenda.db ./backup-agenda.db   # copia de seguridad
```

El bot no abre ningún puerto: solo se conecta hacia afuera (Telegram y la IA), así que no hace falta configurar firewall ni dominio.

## Límites de los planes gratis
Para una sola persona sobran: Groq permite unos 1.000 mensajes y 2.000 audios por día, y Gemini tiene su propio cupo diario aparte. Si uno se queda sin cupo, se usa el otro.

> Los audios y datos de los clientes pasan por los servidores de Groq o Google para procesarse.

## Desarrollo local
```bash
pip install -r requirements.txt
cp .env.example .env   # completar
python -m app.bot
python -X utf8 tests/prueba_local.py    # flujo completo con IA simulada: cambio de modelo, respaldo, sin IA
python -X utf8 tests/prueba_fechas.py   # fechas y horas habladas
python -X utf8 tests/prueba_reglas.py   # extracción sin IA
```

## Estructura
```
app/bot.py          Telegram: audio, preguntas, confirmación, comandos, recordatorios y aviso si cae la IA
app/ia.py           Orquesta: proveedores de IA en orden y, si no hay ninguno, reglas
app/proveedores.py  Groq y Gemini, con elección automática de modelo
app/reglas.py       Extracción de datos sin IA
app/fechas.py       "el martes de la semana que viene", "a las 3 de la tarde" → fecha y hora exactas
app/db.py           SQLite (citas y avisos)
```
