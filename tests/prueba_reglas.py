import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import reglas as R
casos = [
  ("El martes de la semana que viene a las 10 presupuesto de baño y cocina para Juan Pérez en Chaná 1186 apartamento 3, teléfono 099 123 456",
   dict(nombre="Juan Pérez", telefono="099123456", direccion="Chaná 1186 apartamento 3", tipo="presupuesto", descripcion="baño y cocina")),
  ("mañana a las 3 cambiar el calefón, cliente María Rodríguez, 18 de Julio 2050, cobrar 4500, cel 091555222",
   dict(nombre="María Rodríguez", telefono="091555222", tipo="trabajo", precio="4500", descripcion="cambiar el calefón")),
  ("presupuesto en Avenida Italia 2345 esquina Comercio el jueves, se llama Pedro, 2400 1234",
   dict(nombre="Pedro", telefono="24001234", direccion="Avenida Italia 2345 esquina Comercio", tipo="presupuesto")),
  ("destapar cañería para Ana en Rivera 1500, sale $ 3000",
   dict(nombre="Ana", direccion="Rivera 1500", precio="$ 3000", tipo="trabajo", descripcion="destapar cañería")),
]
mal = 0
for texto, esperado in casos:
    r = R.extraer(texto)
    for k, v in esperado.items():
        if r[k] != v: mal += 1; print(f"{k}: {r[k]!r} esperado {v!r}  <- {texto[:50]}")
for campo, texto, esp in [("nombre","se llama pedro gómez","Pedro Gómez"),("nombre","Juan","Juan"),
                          ("direccion","la dirección es Chaná 1186 apto 3","Chaná 1186 apto 3"),
                          ("direccion","en Rivera 1500.","Rivera 1500"),("descripcion","cambiar el termo","cambiar el termo")]:
    r = R.respuesta_directa(campo, texto)
    if r != esp: mal += 1; print("directa", campo, repr(r), "esperado", repr(esp))
print("errores:", mal)
