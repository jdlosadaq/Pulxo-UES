import csv
import os
import tempfile
import threading
import time
from pathlib import Path

import serial
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from interfaz import ARITMETICA, OPERACIONES, Panel, VentanaPrueba
from lector import FS

os.environ["QT_QPA_PLATFORM"] = "offscreen"
app = QApplication([])
carpeta = Path(tempfile.mkdtemp())

ventana = VentanaPrueba()
ventana.carpeta = carpeta
ventana.fases = (("Reposo A", 1, "b"), ("Reposo B", 1, "c"), (ARITMETICA, 1, None), ("Recuperación", 1, "d"))
ventana.mostrar_inicio()
contador = [0]


def alimentar(segundos, ir=60000):
    ventana.recibir([(contador[0] + k, 1000, ir) for k in range(int(segundos * FS))])
    contador[0] += int(segundos * FS)


alimentar(1, ir=100)
ventana.accion.click()
assert ventana.fase is None and "dedo" in ventana.aviso.text()
alimentar(1)
ventana.accion.click()
assert ventana.fase == 0 and ventana.accion.isHidden() and ventana.reloj.numero == "1"

alimentar(1)
assert ventana.fase is None and ventana.siguiente_fase == 1 and ventana.accion.text() == "Continuar"
assert not ventana.accion.isHidden() and ventana.reloj.etiqueta == "pausa"
alimentar(3)
ventana.accion.click()
assert ventana.fase == 1 and ventana.reloj.etiqueta == "Reposo B"

alimentar(1)
assert ventana.fase == 2 and not ventana.caja_operacion.isHidden() and ventana.texto.isHidden()
a, b = OPERACIONES[0]
assert ventana.operacion.text() == f"{a} − {b}" and str(a - b) not in ventana.operacion.text()
alimentar(0.5)
assert ventana.operacion.text() == f"{a} − {b}" and ventana.correctas == 0
ventana.siguiente.click()
a, b = OPERACIONES[1]
assert ventana.operacion.text() == f"{a} − {b}" and ventana.correctas == 1

alimentar(0.5)
assert ventana.fase == 3 and ventana.caja_operacion.isHidden()
alimentar(1, ir=100)
assert ventana.terminado and ventana.accion.text() == "Nueva prueba" and "Recuperación: 1 s sin dedo" in ventana.texto.text()
assert "Operaciones correctas: 1" in ventana.texto.text()

with open(ventana.ruta, newline="") as archivo:
    filas = list(csv.reader(archivo))
assert filas[0] == ["fase", "n", "rojo", "ir"]
assert [f[0] for f in filas[1:]][::FS] == ["Reposo A", "Reposo B", ARITMETICA, "Recuperación"]
assert len(filas) == 1 + 4 * FS and all(int(f[3]) >= 100 for f in filas[1:])

ventana.accion.click()
assert not ventana.terminado and ventana.accion.text() == "Iniciar"

ventana.estado_sensor(False, False)
assert "DESCONECTADO" in ventana.aviso.text() and not ventana.conectado
ventana.accion.click()
assert ventana.fase is None and "DESCONECTADO" in ventana.aviso.text()
ventana.estado_sensor(True, False)
assert ventana.aviso.text() == ""

alimentar(1)
ventana.accion.click()
assert ventana.fase == 0
alimentar(0.5)
ventana.estado_sensor(False, False)
assert ventana.fase == 0 and ventana.archivo is not None
ventana.estado_sensor(False, True)
assert ventana.terminado and ventana.fase is None and ventana.archivo is None
assert ventana.titulo.text() == "Prueba interrumpida" and str(ventana.ruta) in ventana.texto.text()
assert "DESCONECTADO" in ventana.aviso.text() and ventana.accion.text() == "Nueva prueba"
with open(ventana.ruta, newline="") as archivo:
    assert len(list(csv.reader(archivo))) == 1 + FS // 2

panel = Panel(iter(threading.Event().wait, None), "Prueba")
panel.ultima_muestra = time.monotonic() - 5
panel.calcular()
assert "Desconectado" in panel.estado.text() and not panel.conectado and not panel.ventana_prueba.conectado
panel.cola.put((0, 1000, 60000))
panel.refrescar()
panel.calcular()
assert "Desconectado" not in panel.estado.text() and panel.conectado and panel.ventana_prueba.conectado

muerto = Panel(iter(()), "Prueba")
muerto.hilo.join()
muerto.calcular()
assert "Desconectado" in muerto.estado.text() and not muerto.ventana_prueba.conectado

def lineas():
    yield b"0,1000,60000\r\n"
    yield b"1,1000,60000\r\n"
    threading.Event().wait()


intentos = []


def abrir():
    intentos.append(1)
    if len(intentos) == 1:
        raise serial.SerialException("sin puerto")
    return lineas()


recuperable = Panel(iter(()), "Prueba", abrir)
recuperable.hilo.join()
recuperable.calcular()
assert not recuperable.boton_reconectar.isHidden() and "Desconectado" in recuperable.estado.text()

recuperable.boton_reconectar.click()
recuperable.calcular()
assert recuperable.fallo and "no se pudo abrir" in recuperable.estado.text() and not recuperable.boton_reconectar.isHidden()

recuperable.ventana_prueba.ultimo_ir = 60000
recuperable.ventana_prueba.avanzar()
recuperable.boton_reconectar.click()
recuperable.calcular()
assert not recuperable.fallo and recuperable.estado.text().endswith("Reconectando…") and recuperable.boton_reconectar.isHidden()

QTest.qWait(300)
recuperable.refrescar()
recuperable.calcular()
assert recuperable.conectado and recuperable.ventana_prueba.conectado and len(recuperable.ir) == 2
assert "Desconectado" not in recuperable.estado.text() and recuperable.boton_reconectar.isHidden()

recuperable.ventana_prueba.avanzar()
assert recuperable.ventana_prueba.fase == 0
recuperable.boton_reconectar.setVisible(False)
recuperable.reconectar()
assert recuperable.ventana_prueba.terminado and "Reconectar" in recuperable.ventana_prueba.texto.text()

print("OK")
