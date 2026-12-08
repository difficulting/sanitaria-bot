import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datetime import date
from app.fechas import resolver_fecha as F, resolver_hora as H

hoy = date(2026, 12, 4)  # viernes
casos_fecha = {
    "sábado de la semana que viene": "2026-12-12",
    "el sábado": "2026-12-05",
    "este sábado": "2026-12-05",
    "el martes de la semana que viene": "2026-12-08",
    "el martes que viene": "2026-12-08",
    "el próximo viernes": "2026-12-11",
    "el viernes": "2026-12-11",
    "este viernes": "2026-12-04",
    "el lunes de la otra semana": "2026-12-07",
    "mañana": "2026-12-05",
    "mañana a la mañana": "2026-12-05",
    "pasado mañana": "2026-12-06",
    "hoy": "2026-12-04",
    "el 15": "2026-12-15",
    "el día 2": "2027-01-02",
    "el martes 15": "2026-12-15",
    "15 de diciembre": "2026-12-15",
    "el quince de enero": "2027-01-15",
    "20/12": "2026-12-20",
    "3/1/2027": "2027-01-03",
    "dentro de tres días": "2026-12-07",
    "el miércoles": "2026-12-09",
    "el domingo de la semana que viene": "2026-12-13",
    "la semana que viene": None,
    "": None,
}
casos_hora = {
    "a las 10": "10:00", "a las tres de la tarde": "15:00", "a las 3": "15:00", "a las 9": "09:00",
    "10 y media": "10:30", "a las once y cuarto": "11:15", "a las 4 menos cuarto": "15:45",
    "15:30": "15:30", "10.30": "10:30", "mediodía": "12:00", "a la una": "13:00",
    "a las 8 de la noche": "20:00", "9 de la mañana": "09:00", "a las 10 hs": "10:00", "": None,
}
mal = 0
for k, v in casos_fecha.items():
    r = F(k, hoy); r = r.isoformat() if r else None
    if r != v: mal += 1; print("FECHA", repr(k), "->", r, "esperado", v)
for k, v in casos_hora.items():
    r = H(k)
    if r != v: mal += 1; print("HORA", repr(k), "->", r, "esperado", v)
# texto completo (modo estricto): no confunde calle o teléfono con la hora
assert H("Chaná 1186 teléfono 099123456", estricto=True) is None
assert H("presupuesto en Chaná 1186 a las 10 de la mañana", estricto=True) == "10:00"
assert F("presupuesto en Chaná 1186 apartamento 3, el martes de la semana que viene", hoy) == date(2026, 12, 8)
print("errores:", mal)
