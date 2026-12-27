import csv
import random
import sys
from datetime import datetime
from pathlib import Path

import serial

from lector import BAUDIO, FS, parsear, simulador

DEDO_MINIMO = 50000
VACIAS_MAXIMAS = 5
FASES = (
    ("Reposo A", 180, "Respira normal, sin hablar ni moverte. El primer minuto sirve para que el sistema y tu mano se estabilicen."),
    ("Reposo B", 120, "Igual que el reposo A, con el sensor recolocado."),
    ("Aritmética", 120, None),
    ("Recuperación", 120, "Deja de contar. Respira normal, sin hablar ni moverte."),
)


def abrir(destino):
    if destino == "simulador":
        return simulador(), None
    puerto = serial.Serial(destino, BAUDIO, timeout=1)
    return iter(puerto.readline, None), puerto


def reiniciar(destino, puerto):
    if puerto is None:
        return simulador()
    puerto.reset_input_buffer()
    return iter(puerto.readline, None)


def leer(lineas):
    vacias = 0
    try:
        for linea in lineas:
            if not linea:
                vacias += 1
                if vacias >= VACIAS_MAXIMAS:
                    sys.exit("\nSin datos del sensor. Revisa el cable y el puerto.")
                continue
            vacias = 0
            m = parsear(linea)
            if m is not None:
                yield m
    except serial.SerialException:
        sys.exit("\nSensor desconectado. Lo grabado hasta ahora quedó guardado.")


def esperar_dedo(datos):
    ventana = []
    for _, _, ir in datos:
        ventana.append(ir)
        if len(ventana) == FS:
            if sum(ventana) / FS >= DEDO_MINIMO:
                print()
                return
            ventana.clear()
            print("\rSin dedo en el sensor. Colócalo para empezar.", end="", flush=True)


def correr_fase(datos, nombre, segundos, escritor):
    ir_segundo = []
    sin_dedo = 0
    for i, (n, rojo, ir) in enumerate(datos, 1):
        escritor.writerow([nombre, n, rojo, ir])
        ir_segundo.append(ir)
        if i % FS == 0:
            media = sum(ir_segundo) / FS
            ir_segundo.clear()
            alerta = media < DEDO_MINIMO
            sin_dedo += alerta
            aviso = "  ¡SIN DEDO!" if alerta else "            "
            print(f"\r{nombre}: faltan {segundos - i // FS:3d} s   IR {media:7.0f}{aviso}", end="", flush=True)
        if i == segundos * FS:
            break
    print()
    return sin_dedo


def registrar(destino, fases, ruta):
    lineas, puerto = abrir(destino)
    datos = leer(lineas)
    print(f"Protocolo de {sum(s for _, s, _ in fases) / 60:.0f} min. Coloca el dedo índice en el sensor.")
    esperar_dedo(datos)
    resumen = []
    with open(ruta, "w", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(["fase", "n", "rojo", "ir"])
        try:
            for nombre, segundos, consigna in fases:
                if nombre == "Reposo B":
                    input("\nQuita el dedo, vuelve a colocar el sensor y pulsa Enter: ")
                    datos = leer(reiniciar(destino, puerto))
                    esperar_dedo(datos)
                print(f"\a\n== {nombre} ({segundos} s) ==")
                print(consigna or f"Resta de 7 en 7 desde {random.randint(900, 999)}, mentalmente y sin parar.")
                resumen.append((nombre, segundos, correr_fase(datos, nombre, segundos, escritor)))
        except KeyboardInterrupt:
            print("\nInterrumpido: se guarda lo grabado hasta ahora.")
    return resumen


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usar app/protocolo.py con el COM 3 o con el simulador")

    Path("sesiones").mkdir(exist_ok=True)
    ruta = Path("sesiones") / f"protocolo_{datetime.now():%Y%m%d_%H%M%S}.csv"
    resumen = registrar(sys.argv[1], FASES, ruta)
    print(f"\nGuardado en {ruta}")
    for nombre, segundos, sin_dedo in resumen:
        print(f"  {nombre}: {segundos} s, {sin_dedo} s sin dedo")
