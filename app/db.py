import os
import sqlite3
from datetime import datetime

from .config import DB_PATH, TZ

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
                creado TEXT
            )"""
        )
        # avisos rápidos: "avisame en 10 minutos que llame a Juan"
        c.execute(
            """CREATE TABLE IF NOT EXISTS avisos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cuando TEXT NOT NULL,      -- ISO con zona horaria
                texto TEXT,
                enviado INTEGER NOT NULL DEFAULT 0
            )"""
        )


def crear_aviso(cuando: datetime, texto: str) -> int:
    with _conn() as c:
        return c.execute("INSERT INTO avisos (cuando, texto) VALUES (?, ?)", (cuando.isoformat(), texto)).lastrowid


def avisos_pendientes() -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM avisos WHERE enviado = 0 ORDER BY cuando").fetchall()]


def avisos_vencidos(ahora: datetime) -> list[dict]:
    return [a for a in avisos_pendientes() if datetime.fromisoformat(a["cuando"]) <= ahora]


def marcar_aviso_enviado(aviso_id: int):
    with _conn() as c:
        c.execute("UPDATE avisos SET enviado = 1 WHERE id = ?", (aviso_id,))


def borrar_aviso(aviso_id: int):
    with _conn() as c:
        c.execute("DELETE FROM avisos WHERE id = ?", (aviso_id,))


def crear(datos: dict, transcripcion: str = "") -> int:
    with _conn() as c:
        cur = c.execute(
            f"INSERT INTO citas ({', '.join(CAMPOS)}, transcripcion, creado) "
            f"VALUES ({', '.join('?' * len(CAMPOS))}, ?, ?)",
            [datos.get(k, "") for k in CAMPOS] + [transcripcion, datetime.now(TZ).isoformat()],
        )
        return cur.lastrowid


def actualizar(cita_id: int, datos: dict):
    anterior = obtener(cita_id)
    cambia_horario = anterior and (anterior["fecha"] != datos.get("fecha") or anterior["hora"] != datos.get("hora"))
    with _conn() as c:
        sets = ", ".join(f"{k} = ?" for k in CAMPOS)
        extra = ", aviso_1 = 0, aviso_2 = 0" if cambia_horario else ""
        c.execute(f"UPDATE citas SET {sets}{extra} WHERE id = ?", [datos.get(k, "") for k in CAMPOS] + [cita_id])


def obtener(cita_id: int):
    with _conn() as c:
        r = c.execute("SELECT * FROM citas WHERE id = ?", (cita_id,)).fetchone()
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


def proximas(desde_fecha: str, incluir_hechas: bool = False):
    q = "SELECT * FROM citas WHERE fecha >= ?"
    if not incluir_hechas:
        q += " AND estado = 'pendiente'"
    q += " ORDER BY fecha, hora"
    with _conn() as c:
        return [dict(r) for r in c.execute(q, (desde_fecha,)).fetchall()]


def pendientes_de_aviso():
    with _conn() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT * FROM citas WHERE estado = 'pendiente' AND aviso_2 = 0 AND fecha != ''"
            ).fetchall()
        ]
