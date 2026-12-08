import os
import sqlite3
from datetime import datetime

from .config import CHATS_PERMITIDOS, DB_PATH, TZ

CAMPOS = ["nombre", "telefono", "direccion", "fecha", "hora", "tipo", "precio", "descripcion"]


def _conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS citas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT, telefono TEXT, direccion TEXT,
                fecha TEXT, hora TEXT,            -- YYYY-MM-DD / HH:MM, hora de Uruguay
                tipo TEXT, precio TEXT, descripcion TEXT,
                estado TEXT NOT NULL DEFAULT 'pendiente',   -- pendiente | hecho
                aviso_1 INTEGER NOT NULL DEFAULT 0,          -- 1 día antes enviado
                aviso_2 INTEGER NOT NULL DEFAULT 0,          -- 2 horas antes enviado
                transcripcion TEXT,
                creado TEXT,
                chat_id INTEGER                              -- chat al que se mandan los recordatorios
            )"""
        )
        # avisos rápidos: "avisame en 10 minutos que llame a Juan"
        c.execute(
            """CREATE TABLE IF NOT EXISTS avisos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cuando TEXT NOT NULL,      -- ISO con zona horaria
                texto TEXT,
                enviado INTEGER NOT NULL DEFAULT 0,
                chat_id INTEGER
            )"""
        )
        # bases creadas antes de guardar el chat: se agrega la columna y se asignan al primer chat permitido
        for tabla in ("citas", "avisos"):
            if "chat_id" not in {r[1] for r in c.execute(f"PRAGMA table_info({tabla})")}:
                c.execute(f"ALTER TABLE {tabla} ADD COLUMN chat_id INTEGER")
            if CHATS_PERMITIDOS:
                c.execute(f"UPDATE {tabla} SET chat_id = ? WHERE chat_id IS NULL", (CHATS_PERMITIDOS[0],))


def _de_chat(chat_id) -> tuple[str, list]:
    return (" AND chat_id = ?", [chat_id]) if chat_id is not None else ("", [])


def chats() -> set[int]:
    """Chats que tienen algo agendado (para avisarles si se cae la IA)."""
    with _conn() as c:
        return {r[0] for r in c.execute(
            "SELECT chat_id FROM citas WHERE chat_id IS NOT NULL UNION SELECT chat_id FROM avisos WHERE chat_id IS NOT NULL")}


def crear_aviso(cuando: datetime, texto: str, chat_id: int | None = None) -> int:
    with _conn() as c:
        return c.execute("INSERT INTO avisos (cuando, texto, chat_id) VALUES (?, ?, ?)",
                         (cuando.isoformat(), texto, chat_id)).lastrowid


def avisos_pendientes(chat_id: int | None = None) -> list[dict]:
    filtro, args = _de_chat(chat_id)
    with _conn() as c:
        return [dict(r) for r in c.execute(
            f"SELECT * FROM avisos WHERE enviado = 0{filtro} ORDER BY cuando", args).fetchall()]


def avisos_vencidos(ahora: datetime) -> list[dict]:
    return [a for a in avisos_pendientes() if datetime.fromisoformat(a["cuando"]) <= ahora]


def marcar_aviso_enviado(aviso_id: int):
    with _conn() as c:
        c.execute("UPDATE avisos SET enviado = 1 WHERE id = ?", (aviso_id,))


def borrar_aviso(aviso_id: int):
    with _conn() as c:
        c.execute("DELETE FROM avisos WHERE id = ?", (aviso_id,))


def crear(datos: dict, transcripcion: str = "", chat_id: int | None = None) -> int:
    with _conn() as c:
        cur = c.execute(
            f"INSERT INTO citas ({', '.join(CAMPOS)}, transcripcion, creado, chat_id) "
            f"VALUES ({', '.join('?' * len(CAMPOS))}, ?, ?, ?)",
            [datos.get(k, "") for k in CAMPOS] + [transcripcion, datetime.now(TZ).isoformat(), chat_id],
        )
        return cur.lastrowid


def actualizar(cita_id: int, datos: dict):
    anterior = obtener(cita_id)
    cambia_horario = anterior and (anterior["fecha"] != datos.get("fecha") or anterior["hora"] != datos.get("hora"))
    with _conn() as c:
        sets = ", ".join(f"{k} = ?" for k in CAMPOS)
        extra = ", aviso_1 = 0, aviso_2 = 0" if cambia_horario else ""
        c.execute(f"UPDATE citas SET {sets}{extra} WHERE id = ?", [datos.get(k, "") for k in CAMPOS] + [cita_id])


def obtener(cita_id: int, chat_id: int | None = None):
    """Con chat_id, solo la devuelve si es de ese chat (un chat no ve ni toca la agenda de otro)."""
    filtro, args = _de_chat(chat_id)
    with _conn() as c:
        r = c.execute(f"SELECT * FROM citas WHERE id = ?{filtro}", [cita_id] + args).fetchone()
        return dict(r) if r else None


def borrar(cita_id: int):
    with _conn() as c:
        c.execute("DELETE FROM citas WHERE id = ?", (cita_id,))


def marcar_hecho(cita_id: int, hecho: bool = True):
    with _conn() as c:
        c.execute("UPDATE citas SET estado = ? WHERE id = ?", ("hecho" if hecho else "pendiente", cita_id))


def marcar_aviso(cita_id: int, cual: int):
    with _conn() as c:
        if cual == 2:  # el de 2 horas también cubre el de 1 día
            c.execute("UPDATE citas SET aviso_1 = 1, aviso_2 = 1 WHERE id = ?", (cita_id,))
        else:
            c.execute("UPDATE citas SET aviso_1 = 1 WHERE id = ?", (cita_id,))


def proximas(desde_fecha: str, incluir_hechas: bool = False, chat_id: int | None = None):
    filtro, args = _de_chat(chat_id)
    q = "SELECT * FROM citas WHERE fecha >= ?" + filtro
    if not incluir_hechas:
        q += " AND estado = 'pendiente'"
    q += " ORDER BY fecha, hora"
    with _conn() as c:
        return [dict(r) for r in c.execute(q, [desde_fecha] + args).fetchall()]


def pendientes_de_aviso():
    with _conn() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT * FROM citas WHERE estado = 'pendiente' AND aviso_2 = 0 AND fecha != ''"
            ).fetchall()
        ]
