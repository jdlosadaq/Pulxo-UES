import builtins
import csv
import tempfile
from pathlib import Path

import protocolo
from lector import FS

fases = (("Reposo A", 1, "b"), ("Reposo B", 1, "c"), ("Aritmética", 1, None), ("Recuperación", 1, "d"))
builtins.input = lambda mensaje="": ""

with tempfile.TemporaryDirectory() as carpeta:
    ruta = Path(carpeta) / "p.csv"
    resumen = protocolo.registrar("simulador", fases, ruta)
    with open(ruta, newline="") as archivo:
        filas = list(csv.reader(archivo))

assert filas[0] == ["fase", "n", "rojo", "ir"]
nombres = [f[0] for f in fases]
for nombre in nombres:
    assert sum(1 for f in filas[1:] if f[0] == nombre) == FS, nombre
assert [f[0] for f in filas[1:]][::FS] == nombres
assert [r[2] for r in resumen] == [0] * len(fases), resumen
