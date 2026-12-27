import csv
import math
import queue
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
import serial
from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QStyle, QVBoxLayout, QWidget,
)
from scipy.signal import butter, sosfilt, sosfilt_zi

from lector import BAUDIO, FS, muestras, simulador
from procesamiento import (
    CALIDAD_MINIMA, calidad_senal, frecuencia_cardiaca, indice_perfusion, morfologia, referencias_pulso, spo2, suavizar,
)
from protocolo import FASES

VENTANA = 10 * FS
TENDENCIA = 60
DEDO_MINIMO = 50000
ESTABILIZACION = 2 * FS
SIN_DATOS = 2
ESPERA_RECONEXION = 5
ESCALA_MINIMA = 100
SEGMENTOS_PI = 10
PI_POR_SEGMENTO = 0.5
SEGMENTOS_BAJOS = 2
SEGMENTO_APAGADO = "#dcdfe4"
MARGEN_ESCALA = 1.5
HISTERESIS_ESCALA = 0.7
LIMITES_FC = (50, 120)
SPO2_MINIMA = 90
RANGOS_NORMALES = {"PI": (0.7, 3.0), "FC": (60, 100)}
EDAD_CENTRAL = {"Menos de 20": 19, **{f"{d}-{d + 9}": d + 4.5 for d in range(20, 80, 10)}}
DESVIACION_AGI = 0.41
DESFASE_SEXO = {"Mujer": 0.095, "Hombre": -0.095}


def rango_agi(grupo, sexo=None):
    centro = 0.023 * EDAD_CENTRAL[grupo] - 1.515 + DESFASE_SEXO.get(sexo, 0)
    return centro - DESVIACION_AGI, centro + DESVIACION_AGI
SOS = np.vstack([butter(1, 0.5, btype="high", fs=FS, output="sos"), butter(2, 8, fs=FS, output="sos")])

AZUL, ROJO, VERDE = "#f74040", "#e5534b", "#1e9e3c"
ZONA = (210, 153, 34, 45)
APAGADO = "#e3c4c6"
COLORES_ZONA = ("#d29922", VERDE, "#4aa3ff")
ANTES, DESPUES = 25, 75
COLORES_ONDA = ("#4aa3ff", "#e5534b", "#d29922", "#c678dd", VERDE)


def ayuda(titulo, *secciones, ancho=560):
    cuerpo = "".join(f"<p style='margin: 6px 0 0 0;'><b>{nombre}:</b> {texto}</p>" for nombre, texto in secciones)
    return f"<table width='{ancho}'><tr><td><big><b>{titulo}</b></big>{cuerpo}</td></tr></table>"


CAMBIOS = (
    (
        "b/a",
        ayuda(
            "b/a · profundidad de la onda b",
            ("Qué es", "Cociente entre la profundidad de la onda b y la altura de la onda a en la segunda derivada del pulso (APG). Es un indicador de morfología de la onda de pulso asociado al envejecimiento vascular; no mide la edad ni la rigidez arterial de una persona."),
            ("Cómo se calcula", "Los latidos de los últimos 10 s se alinean en la onda a y se promedian. En ese latido promedio, b/a = altura de b ÷ altura de a. Como b queda por debajo de cero, el resultado es negativo."),
            ("Para qué sirve", "Para ver cómo cambia la forma de tu onda frente a tu propia línea base, por ejemplo con respiración lenta, estrés o frío."),
            ("Rangos", "En la base PPG-BP (219 sujetos, nuestro análisis): promedio −0.94 en menores de 40 años y −0.76 en mayores de 40. Con la edad se vuelve menos negativo."),
            ("A qué se asocia", "Menos negativo: onda b menos profunda, como en personas de más edad o con presión arterial más alta. Más negativo: onda b más profunda, como en personas jóvenes. También depende de la frecuencia cardiaca, la presión del dedo y la temperatura de la mano."),
            ("Referencias", "Takazawa et al., Hypertension 1998 (doi:10.1161/01.hyp.32.2.365); Hashimoto et al., Am J Hypertens 2005 (doi:10.1016/j.amjhyper.2004.11.009)."),
        ),
        "{:.2f}",
        False,
    ),
    (
        "AGI",
        ayuda(
            "AGI · índice de envejecimiento de la segunda derivada",
            ("Qué es", "Combina las cinco ondas de la segunda derivada del pulso en un solo número. Es un indicador de morfología de la onda de pulso asociado al envejecimiento vascular; no mide la edad ni la rigidez arterial de una persona."),
            ("Cómo se calcula", "En el latido promedio de los últimos 10 s: AGI = (b − c − d − e) ÷ a."),
            ("Para qué sirve", "Para resumir la forma de la onda y seguir su cambio frente a tu línea base."),
            ("Rangos", "Takazawa 1998 (600 sujetos): AGI = 0.023 × edad − 1.515, es decir, cerca de −0.8 a los 30 años y de −0.1 a los 60. En PPG-BP (nuestro análisis): −1.12 en menores de 40 años y −0.63 en mayores de 40. Los valores dependen del equipo y del muestreo, así que no son comparables entre dispositivos."),
            ("A qué se asocia", "Sube con la edad y la presión arterial, y es mayor en personas con antecedentes de hipertensión, diabetes, colesterol alto o cardiopatía isquémica. Baja si la frecuencia cardiaca es alta. Es una tendencia de grupo, no un diagnóstico."),
            ("Referencias", "Takazawa et al., Hypertension 1998 (doi:10.1161/01.hyp.32.2.365); Hashimoto et al., Am J Hypertens 2005 (doi:10.1016/j.amjhyper.2004.11.009)."),
        ),
        "{:.2f}",
        False,
    ),
    (
        "PI",
        ayuda(
            "PI · índice de perfusión (%)",
            ("Qué es", "Qué tan fuerte es la parte pulsátil de la señal infrarroja frente a la parte continua, en el dedo."),
            ("Cómo se calcula", "Pico a pico de la señal infrarroja filtrada ÷ media de la señal sin filtrar × 100, sobre los últimos 10 s sin el primer ni el último segundo."),
            ("Para qué sirve", "Indica la perfusión del sitio de medición. Con PI bajo, la medida de SpO₂ y de FC es menos fiable."),
            ("Rangos", "En 108 adultos sanos (otro monitor): de 0.3 a 10, mediana 1.4 y la mitad central entre 0.7 y 3.0. En pacientes críticos, un PI menor de 1.4 se asoció a mala perfusión periférica. Cada fabricante calcula el PI a su manera, así que compáralo con cautela."),
            ("A qué se asocia", "Baja con frío, vasoconstricción, estrés, presión excesiva del dedo y poca perfusión. Sube con calor y vasodilatación. Un PI bajo aumenta el error de los pulsioxímetros."),
            ("Referencias", "Lima et al., Crit Care Med 2002 (doi:10.1097/00003246-200206000-00006); Louie et al., Anesthesiology 2018 (doi:10.1097/ALN.0000000000002002)."),
        ),
        "{:.2f}",
        True,
    ),
    (
        "FC",
        ayuda(
            "FC · frecuencia cardiaca (lpm)",
            ("Qué es", "Latidos del corazón por minuto, medidos a partir del pulso en el dedo."),
            ("Cómo se calcula", "FC = 60 × 100 ÷ L, donde L es el retardo, en muestras, del primer pico de la autocorrelación de la señal infrarroja filtrada."),
            ("Para qué sirve", "Para ver el ritmo del pulso y cómo reacciona a la respiración, al estrés o al esfuerzo."),
            ("Rangos", "En reposo, en adultos: 60 a 100 lpm es lo habitual. Menos de 60 es bradicardia y más de 100 es taquicardia. En personas muy entrenadas puede bajar a unos 40 lpm sin ser un problema."),
            ("A qué se asocia", "Sube con ejercicio, estrés, fiebre, cafeína o deshidratación. Baja con el descanso, la respiración lenta y el entrenamiento aeróbico."),
            ("Referencias", "Mayo Clinic y American Heart Association (rango de reposo en adultos)."),
        ),
        "{:.0f}",
        True,
    ),
)
AYUDA_APG = (
    ayuda("Onda a", ("Qué es", "Pico positivo al comienzo de la sístole: es donde la subida del pulso acelera más."), ("Qué mide", "Es la referencia de las demás ondas: en esta escala vale 1."), ancho=380),
    ayuda("Onda b", ("Qué es", "Valle negativo al comienzo de la sístole: la subida del pulso empieza a frenarse, justo antes del pico sistólico."), ("Qué mide", "b/a mide su profundidad. Con la edad y la presión arterial se vuelve menos profunda (Takazawa 1998)."), ancho=380),
    ayuda("Onda c", ("Qué es", "Repunte de la sístole tardía: tras el pico del pulso hay un pequeño hombro donde vuelve a acelerar. Puede faltar o quedar por debajo de cero."), ("Qué mide", "c/a. Entra en el AGI."), ancho=380),
    ayuda("Onda d", ("Qué es", "Valle de la sístole tardía: el hombro termina y el pulso vuelve a frenarse."), ("Qué mide", "d/a se hace más negativa con vasoconstricción (angiotensina) y menos con vasodilatación (nitroglicerina) (Takazawa 1998). Entra en el AGI."), ancho=380),
    ayuda("Onda e", ("Qué es", "Pico positivo de la diástole precoz. Coincide con la muesca dicrota, el cierre de la válvula aórtica (Elgendi 2012)."), ("Qué mide", "e/a. Entra en el AGI."), ancho=380),
)
AYUDA_PULSO = (
    ayuda("Onda a · inicio de la subida", ("En el pulso", "Punto de la subida donde la aceleración es máxima: el pulso empieza a subir rápido. Es el origen del eje de tiempo."), ancho=380),
    ayuda("Onda b · final de la subida", ("En el pulso", "La subida se frena: ya está cerca del pico sistólico."), ancho=380),
    ayuda("Onda c · hombro sistólico", ("En el pulso", "Después del pico, la curva se aplana o repunta un poco: es el hombro de la sístole tardía."), ancho=380),
    ayuda("Onda d · final del hombro", ("En el pulso", "El hombro termina y la curva empieza a bajar hacia la muesca."), ancho=380),
    ayuda("Onda e · muesca dicrota", ("En el pulso", "Zona donde la curva se dobla hacia la muesca dicrota: cierre de la válvula aórtica."), ancho=380),
)
AYUDA_REFERENCIAS = (
    ayuda("Pico sistólico · punto más alto", ("En el pulso", "Máximo volumen de sangre en el dedo en cada latido, producido por la eyección del corazón."), ancho=380),
    ayuda("Muesca dicrota · pequeño valle", ("En el pulso", "Valle entre el pico sistólico y la onda dicrota. Marca el cierre de la válvula aórtica y el final de la sístole."), ancho=380),
    ayuda("Onda dicrota · repunte", ("En el pulso", "Repunte tras la muesca, ligado al cierre de la válvula y a ondas reflejadas. No siempre se ve: depende de la edad, del tono de los vasos y de la frecuencia cardiaca."), ancho=380),
)
TENDENCIAS = (("PI", VERDE), ("FC", AZUL), ("b/a", "#4aa3ff"))
HISTORIA = 300
SEGUNDOS_BASE = 30
ESTILO = """
QWidget { background: #f5f6f8; color: #24272b; font-size: 14px; }
QFrame#tarjeta { background: #ffffff; border: 1px solid #dcdfe4; border-radius: 6px; }
QFrame#tarjeta QLabel { background: transparent; border: none; }
QPushButton { background: #ffffff; border: 1px solid #c4c8ce; border-radius: 4px; padding: 6px 14px; }
QPushButton:hover { background: #e9ebee; }
QCheckBox:disabled { color: #a0a4aa; }
"""

pg.setConfigOptions(background="#f5f6f8", foreground="#24272b", antialias=True)


def grafica(titulo, unidad, color, ancho):
    g = pg.PlotWidget(title=titulo)
    g.setXRange(0, ancho, padding=0)
    g.setLabel("bottom", "tiempo", "s")
    g.getAxis("bottom").enableAutoSIPrefix(False)
    g.setLabel("left", unidad)
    g.showGrid(x=True, y=True, alpha=0.2)
    return g, g.plot(pen=pg.mkPen(color, width=2))


def avanzar(grafica, inicio, ultimo, ancho):
    fin = max(ultimo, inicio + ancho)
    grafica.setXRange(fin - ancho, fin, padding=0)


def zona(grafica, limites):
    region = pg.LinearRegionItem(limites, orientation="horizontal", brush=ZONA, pen=(0, 0, 0, 0), movable=False)
    region.setZValue(-10)
    grafica.addItem(region)
    return region


def segmentos_pi(pi):
    return min(SEGMENTOS_PI, math.ceil(pi / PI_POR_SEGMENTO))


def estilo_segmento(color):
    return f"background: {color}; border: none; border-radius: 2px;"


def estilo_numero(color):
    return f"font-size: 96px; font-weight: bold; color: {color};"


def tarjeta(titulo, color, sufijo="", lateral=None):
    caja = QFrame(objectName="tarjeta")
    valor = QLabel("--", styleSheet=estilo_numero(color))
    unidad = QLabel(sufijo, styleSheet=estilo_numero(color))
    unidad.setVisible(bool(sufijo))
    fila = QHBoxLayout()
    fila.addStretch()
    fila.addWidget(valor)
    fila.addWidget(unidad)
    fila.addStretch()
    columna = QVBoxLayout()
    columna.addWidget(QLabel(titulo, alignment=Qt.AlignmentFlag.AlignCenter))
    columna.addLayout(fila)
    externo = QHBoxLayout(caja)
    externo.addLayout(columna, 1)
    if lateral:
        externo.addLayout(lateral)
    return caja, valor, unidad


def tarjeta_cambio(nombre, explicacion):
    caja = QFrame(objectName="tarjeta", toolTip=explicacion)
    ahora = QLabel("--", styleSheet="font-size: 36px; font-weight: bold;")
    base = QLabel("Base: --", styleSheet="color: #6b7078;")
    cambio = QLabel("Cambio: --", styleSheet="font-size: 18px; font-weight: bold;")
    cabecera, pie = QHBoxLayout(), QHBoxLayout()
    indicador = QLabel(styleSheet="font-size: 20px; font-weight: bold;")
    cabecera.addWidget(QLabel(nombre, styleSheet="font-size: 20px; font-weight: bold;"))
    cabecera.addWidget(indicador)
    cabecera.addStretch()
    cabecera.addWidget(ahora)
    pie.addWidget(base)
    pie.addStretch()
    pie.addWidget(cambio)
    columna = QVBoxLayout(caja)
    columna.addLayout(cabecera)
    columna.addLayout(pie)
    return caja, ahora, base, cambio, indicador


def estado_rango(valor, rango):
    if valor is None or rango is None:
        return "", ""
    if valor < rango[0]:
        return "▼", "#e5534b"
    if valor > rango[1]:
        return "▲", "#e5534b"
    return "●", VERDE


def cambio_relativo(valor, base):
    return 100 * (valor - base) / abs(base)


def texto_cambio(valor, base, relativo):
    if valor is None or base is None:
        return "Cambio: --"
    if relativo:
        return f"Cambio: {round(cambio_relativo(valor, base)):+d} %"
    return f"Cambio: {round(valor - base, 2) + 0:+.2f}"


class VentanaOnda(QWidget):
    def __init__(self):
        super().__init__(windowTitle="Pulxo-UES · Onda de pulso", styleSheet=ESTILO)
        self.tiempo = (np.arange(ANTES + DESPUES) - ANTES) * 1000 / FS
        self.historia = deque(maxlen=HISTORIA)
        self.base = self.ultimo = self.valores = None
        self.rangos = dict(RANGOS_NORMALES)
        self.estado = QLabel("Esperando señal", styleSheet="color: #9a6700;")
        self.boton_base = QPushButton("Fijar línea base", enabled=False, clicked=self.fijar_base)
        self.graf_pulso = pg.PlotWidget(title="Pulso promedio (normalizado)")
        self.graf_apg = pg.PlotWidget(title="Segunda derivada del pulso (APG), escalada a la onda a")
        for g in (self.graf_pulso, self.graf_apg):
            g.setLabel("bottom", "tiempo desde la onda a (ms)")
            g.getAxis("left").setStyle(showValues=False)
            g.getAxis("left").setTicks([[], []])
            g.showGrid(x=True, y=False, alpha=0.2)
            g.getViewBox().setDefaultPadding(0.15)
        self.graf_apg.setXLink(self.graf_pulso)
        self.graf_apg.addLine(y=0, pen=pg.mkPen("#555555"))
        punteado = pg.mkPen("#8a8a8a", width=2, style=Qt.PenStyle.DashLine)
        self.curva_pulso_base = self.graf_pulso.plot(pen=punteado)
        self.curva_apg_base = self.graf_apg.plot(pen=punteado)
        self.curva_pulso = self.graf_pulso.plot(pen=pg.mkPen(AZUL, width=3))
        self.curva_apg = self.graf_apg.plot(pen=pg.mkPen("#24272b", width=3))
        self.puntos = pg.ScatterPlotItem(size=16, pen=pg.mkPen("#f5f6f8", width=2), hoverable=True, tip=lambda x, y, data: data)
        self.graf_apg.addItem(self.puntos)
        self.puntos_pulso = pg.ScatterPlotItem(size=12, pen=pg.mkPen("#ffffff", width=2), hoverable=True, tip=lambda x, y, data: data)
        self.graf_pulso.addItem(self.puntos_pulso)
        self.letras, self.guias = [], []
        for k, (letra, color) in enumerate(zip("abcde", COLORES_ONDA)):
            texto = pg.TextItem(html=f"<b style='font-size: 18px; color: {color};'>{letra}</b>", anchor=(0.5, 1.2 if letra in "ace" else -0.2))
            texto.setToolTip(AYUDA_APG[k])
            guia = pg.InfiniteLine(angle=90, pen=pg.mkPen(color, width=2, style=Qt.PenStyle.DashLine))
            self.graf_apg.addItem(texto)
            self.graf_pulso.addItem(guia)
            self.letras.append(texto)
            self.guias.append(guia)
        self.graf_tendencia = pg.PlotWidget(title="Cambio respecto a tu línea base (%)")
        self.graf_tendencia.setLabel("bottom", "tiempo", "s")
        self.graf_tendencia.getAxis("bottom").enableAutoSIPrefix(False)
        self.graf_tendencia.setLabel("left", "%")
        self.graf_tendencia.showGrid(x=True, y=True, alpha=0.2)
        self.graf_tendencia.addLine(y=0, pen=pg.mkPen("#8a8a8a", style=Qt.PenStyle.DashLine))
        self.graf_tendencia.addLegend(offset=(10, 10))
        self.curvas_tendencia = {nombre: self.graf_tendencia.plot(pen=pg.mkPen(color, width=2), name=nombre) for nombre, color in TENDENCIAS}
        self.tarjetas, self.indicadores, tarjetas = {}, {}, QGridLayout()
        for k, (nombre, texto_ayuda, _, _) in enumerate(CAMBIOS):
            caja, ahora, base, cambio, self.indicadores[nombre] = tarjeta_cambio(nombre, texto_ayuda)
            self.tarjetas[nombre] = ahora, base, cambio
            tarjetas.addWidget(caja, k // 2, k % 2)
        pasos = QLabel(
            "1. Quédate quieto 30 s.  2. Pulsa «Fijar línea base».  3. Haz el estímulo: respirar lento o restar de 7 en 7.  "
            "4. Mira cómo cambia tu onda.",
            wordWrap=True,
        )
        control = QHBoxLayout()
        control.addWidget(self.boton_base)
        control.addWidget(pasos, 1)
        self.edad = QComboBox()
        self.edad.addItems(["Selecciona"] + [f"{g} años" for g in EDAD_CENTRAL])
        self.edad.currentIndexChanged.connect(self.cambiar_perfil)
        self.sexo = QComboBox()
        self.sexo.addItems(["Selecciona", *DESFASE_SEXO])
        self.sexo.currentIndexChanged.connect(self.cambiar_perfil)
        fila_edad = QHBoxLayout()
        fila_edad.addStretch()
        fila_edad.addWidget(QLabel("Edad:"))
        fila_edad.addWidget(self.edad)
        fila_edad.addWidget(QLabel("Sexo:"))
        fila_edad.addWidget(self.sexo)
        derecha = QVBoxLayout()
        derecha.addLayout(fila_edad)
        derecha.addLayout(tarjetas)
        derecha.addLayout(control)
        derecha.addWidget(self.graf_tendencia, 1)
        graficas = QVBoxLayout()
        graficas.addWidget(self.graf_pulso)
        graficas.addWidget(self.graf_apg)
        cuerpo = QHBoxLayout()
        cuerpo.addLayout(graficas, 1)
        cuerpo.addLayout(derecha, 1)
        principal = QVBoxLayout(self)
        titulo = QHBoxLayout()
        titulo.addWidget(QLabel("MORFOLOGÍA DE LA ONDA DE PULSO", styleSheet="font-size: 18px; font-weight: bold;"))
        titulo.addStretch()
        titulo.addWidget(self.estado)
        principal.addLayout(titulo)
        principal.addLayout(cuerpo, 1)
        self.resize(1400, 860)
        self.actualizar(None)

    def encajar(self, disponible):
        marco = self.frameGeometry().size() - self.geometry().size()
        self.resize(min(self.width(), disponible.width() - marco.width()), min(self.height(), disponible.height() - marco.height()))
        self.move(disponible.topLeft())

    def actualizar(self, ir, instante=0):
        if ir is None:
            self.mostrar(None, None)
            return
        resultado = morfologia(suavizar(-ir))
        if resultado is None:
            self.mostrar(None, None)
            return
        valores = {"b/a": resultado[3][0], "AGI": resultado[3][4], "PI": indice_perfusion(ir), "FC": frecuencia_cardiaca(ir)}
        self.historia.append((instante, valores))
        self.ultimo = resultado
        self.boton_base.setEnabled(True)
        self.mostrar(resultado, valores)

    def fijar_base(self):
        final = self.historia[-1][0]
        recientes = [valores for instante, valores in self.historia if instante >= final - SEGUNDOS_BASE]
        self.base = {nombre: float(np.nanmedian([v[nombre] for v in recientes])) for nombre, *_ in CAMBIOS}
        pulso, apg_medio, marcas, _, _ = self.ultimo
        self.curva_pulso_base.setData(self.tiempo, (pulso - pulso.min()) / np.ptp(pulso))
        self.curva_apg_base.setData(self.tiempo, apg_medio / apg_medio[int(marcas[0])])
        self.mostrar(self.ultimo, self.historia[-1][1])

    def cambiar_perfil(self):
        self.rangos.pop("AGI", None)
        if self.edad.currentIndex():
            sexo = self.sexo.currentText() if self.sexo.currentIndex() else None
            self.rangos["AGI"] = rango_agi(list(EDAD_CENTRAL)[self.edad.currentIndex() - 1], sexo)
        self.mostrar(self.ultimo, self.valores)

    def mostrar(self, resultado, valores):
        self.valores = valores
        self.estado.setVisible(resultado is None)
        pulso, apg_medio, marcas, _, _ = resultado or (None, None, np.full(5, np.nan), None, 0)
        if pulso is None:
            self.curva_pulso.setData([], [])
            self.curva_apg.setData([], [])
        else:
            apg_medio = apg_medio / apg_medio[int(marcas[0])]
            self.curva_pulso.setData(self.tiempo, (pulso - pulso.min()) / np.ptp(pulso))
            self.curva_apg.setData(self.tiempo, apg_medio)
        visibles = [k for k in range(5) if not np.isnan(marcas[k])]
        self.puntos.setData(
            x=[self.tiempo[int(marcas[k])] for k in visibles],
            y=[apg_medio[int(marcas[k])] for k in visibles],
            brush=[COLORES_ONDA[k] for k in visibles],
            data=[AYUDA_APG[k] for k in visibles],
        )
        referencias = [] if pulso is None else [(k, i) for k, i in enumerate(referencias_pulso(pulso, marcas)) if not np.isnan(i)]
        normalizado = None if pulso is None else (pulso - pulso.min()) / np.ptp(pulso)
        self.puntos_pulso.setData(
            x=[self.tiempo[int(marcas[k])] for k in visibles] + [self.tiempo[int(i)] for _, i in referencias],
            y=[normalizado[int(marcas[k])] for k in visibles] + [normalizado[int(i)] for _, i in referencias],
            brush=[COLORES_ONDA[k] for k in visibles] + ["#24272b"] * len(referencias),
            symbol=["o"] * len(visibles) + ["d"] * len(referencias),
            data=[AYUDA_PULSO[k] for k in visibles] + [AYUDA_REFERENCIAS[k] for k, _ in referencias],
        )
        for k, (letra, guia) in enumerate(zip(self.letras, self.guias)):
            letra.setVisible(k in visibles)
            guia.setVisible(k in visibles)
            if k in visibles:
                letra.setPos(self.tiempo[int(marcas[k])], apg_medio[int(marcas[k])])
                guia.setValue(self.tiempo[int(marcas[k])])
        for nombre, _, formato, relativo in CAMBIOS:
            ahora, base, cambio = self.tarjetas[nombre]
            valor = None if valores is None or np.isnan(valores[nombre]) else valores[nombre]
            referencia = None if self.base is None or np.isnan(self.base[nombre]) else self.base[nombre]
            ahora.setText("--" if valor is None else formato.format(valor))
            base.setText("Base: --" if referencia is None else f"Base: {formato.format(referencia)}")
            cambio.setText(texto_cambio(valor, referencia, relativo))
            simbolo, color = estado_rango(valor, self.rangos.get(nombre))
            self.indicadores[nombre].setText(simbolo)
            self.indicadores[nombre].setStyleSheet(f"font-size: 20px; font-weight: bold; color: {color};")
        for nombre, curva in self.curvas_tendencia.items():
            if self.base is None:
                curva.setData([], [])
                continue
            puntos = [(instante, cambio_relativo(v[nombre], self.base[nombre])) for instante, v in self.historia if not np.isnan(v[nombre])]
            curva.setData([p[0] for p in puntos], [p[1] for p in puntos])


COLORES_FASE = {"Reposo A": "#3b9cff", "Reposo B": "#3b9cff", "Aritmética": "#e5484d", "Recuperación": "#2ca24a"}
ARITMETICA, RECOLOCAR = "Aritmética", "Reposo B"
OPERACIONES = (
    (83, 47), (91, 28), (74, 39), (65, 18), (102, 57), (96, 38), (87, 59), (113, 64), (72, 45), (94, 67),
    (108, 49), (81, 36), (99, 53), (76, 29), (121, 74), (88, 43), (105, 68), (93, 26), (77, 48), (116, 59),
    (84, 37), (92, 55), (111, 62), (79, 34), (98, 41), (86, 58), (103, 46), (71, 24), (118, 69), (95, 52),
)


class Reloj(QWidget):
    def __init__(self):
        super().__init__(minimumSize=QSize(280, 280))
        self.numero, self.fraccion, self.color, self.etiqueta = "--", 1.0, "#dcdfe4", ""

    def fijar(self, numero, fraccion, color, etiqueta):
        self.numero, self.fraccion, self.color, self.etiqueta = numero, fraccion, color, etiqueta
        self.update()

    def paintEvent(self, evento):
        lado = min(self.width(), self.height()) - 30
        marco = QRectF((self.width() - lado) / 2, (self.height() - lado) / 2, lado, lado)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        grosor = lado / 14
        pintor.setPen(QPen(QColor("#dcdfe4"), grosor))
        pintor.drawEllipse(marco)
        arco = QPen(QColor(self.color), grosor)
        arco.setCapStyle(Qt.PenCapStyle.RoundCap)
        pintor.setPen(arco)
        pintor.drawArc(marco, 90 * 16, -int(360 * 16 * self.fraccion))
        fuente = pintor.font()
        fuente.setPixelSize(int(lado * 0.38))
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(QColor("#24272b"))
        pintor.drawText(marco, Qt.AlignmentFlag.AlignCenter, self.numero)
        fuente.setPixelSize(int(lado * 0.09))
        fuente.setBold(False)
        pintor.setFont(fuente)
        pintor.drawText(marco.translated(0, lado * 0.27), Qt.AlignmentFlag.AlignCenter, self.etiqueta)
        pintor.end()


class VentanaPrueba(QWidget):
    def __init__(self):
        super().__init__(windowTitle="Pulxo-UES · Prueba", styleSheet=ESTILO)
        self.fases, self.carpeta = FASES, Path("sesiones")
        self.fase = self.archivo = self.escritor = self.ruta = None
        self.siguiente_fase = self.cuenta = self.suma_ir = self.ultimo_ir = self.correctas = self.indice_operacion = 0
        self.terminado, self.sin_dedo, self.conectado = False, {}, True
        self.reloj = Reloj()
        self.titulo = QLabel(styleSheet="font-size: 20px; font-weight: bold;")
        self.texto = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignTop, styleSheet="font-size: 20px;")
        self.aviso = QLabel(styleSheet="font-size: 18px; font-weight: bold; color: #9a6700;")
        self.accion = QPushButton(clicked=self.avanzar, styleSheet="font-size: 18px; padding: 10px 24px;")
        self.operacion = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, styleSheet="font-size: 110px; font-weight: bold;")
        self.contador = QLabel(alignment=Qt.AlignmentFlag.AlignCenter, styleSheet="font-size: 18px; color: #6b7078;")
        self.siguiente = QPushButton("Siguiente (Espacio)", clicked=self.pasar, styleSheet="font-size: 18px; padding: 10px 24px;")
        self.siguiente.setShortcut(QKeySequence(Qt.Key.Key_Space))
        self.caja_operacion = QWidget()
        columna = QVBoxLayout(self.caja_operacion)
        columna.addWidget(self.operacion)
        columna.addWidget(self.contador)
        columna.addWidget(self.siguiente, alignment=Qt.AlignmentFlag.AlignCenter)
        izquierda = QVBoxLayout()
        izquierda.addWidget(self.titulo)
        izquierda.addWidget(self.texto)
        izquierda.addWidget(self.caja_operacion)
        izquierda.addWidget(self.aviso)
        izquierda.addWidget(self.accion, alignment=Qt.AlignmentFlag.AlignLeft)
        izquierda.addStretch()
        cuerpo = QHBoxLayout(self)
        cuerpo.addLayout(izquierda, 3)
        cuerpo.addWidget(self.reloj, 2)
        self.resize(1100, 600)
        self.mostrar_inicio()

    def mostrar_inicio(self):
        self.fase, self.siguiente_fase, self.terminado = None, 0, False
        minutos = sum(segundos for _, segundos, _ in self.fases) // 60
        pasos = "<br>".join(
            f"{k + 1}. <b>{nombre}</b> ({segundos // 60} min): "
            f"{consigna or 'resta en voz alta lo que aparece en pantalla; el evaluador pulsa Siguiente si es correcto.'}"
            for k, (nombre, segundos, consigna) in enumerate(self.fases)
        )
        self.titulo.setText(f"PRUEBA · {minutos} min")
        self.texto.setText(f"Coloca el dedo índice en el sensor, sin apretar, y no lo muevas.<br><br>{pasos}<br><br>Pulsa Iniciar con el dedo colocado.")
        self.mostrar_texto("Iniciar")
        self.pintar()

    def mostrar_texto(self, boton):
        self.aviso.setText("")
        self.caja_operacion.setVisible(False)
        self.texto.setVisible(True)
        self.accion.setText(boton)
        self.accion.setVisible(True)

    def abrir_archivo(self):
        self.carpeta.mkdir(exist_ok=True)
        self.ruta = self.carpeta / f"protocolo_{datetime.now():%Y%m%d_%H%M%S}.csv"
        self.archivo = open(self.ruta, "w", newline="")
        self.escritor = csv.writer(self.archivo)
        self.escritor.writerow(["fase", "n", "rojo", "ir"])
        self.sin_dedo = {}
        self.correctas = 0

    def avanzar(self):
        if self.terminado:
            self.mostrar_inicio()
            return
        if not self.conectado:
            self.aviso.setText("¡SENSOR DESCONECTADO! Revisa el cable y el puerto.")
            return
        if self.ultimo_ir < DEDO_MINIMO:
            self.aviso.setText("Coloca el dedo en el sensor para continuar.")
            return
        if self.siguiente_fase == 0:
            self.abrir_archivo()
        self.comenzar(self.siguiente_fase)

    def comenzar(self, i):
        self.fase, self.cuenta, self.suma_ir = i, 0, 0
        nombre, _, consigna = self.fases[i]
        self.aviso.setText("")
        self.accion.setVisible(False)
        self.titulo.setText(f"Fase {i + 1} de {len(self.fases)} · {nombre}")
        self.caja_operacion.setVisible(nombre == ARITMETICA)
        self.texto.setVisible(nombre != ARITMETICA)
        if nombre == ARITMETICA:
            self.mostrar_operacion()
        else:
            self.texto.setText(consigna)
        self.pintar()

    def mostrar_operacion(self):
        a, b = OPERACIONES[self.indice_operacion % len(OPERACIONES)]
        self.operacion.setText(f"{a} − {b}")
        self.contador.setText(f"Correctas: {self.correctas}")

    def pasar(self):
        self.correctas += 1
        self.indice_operacion += 1
        self.mostrar_operacion()

    def terminar_fase(self):
        i, self.fase = self.fase, None
        if i + 1 < len(self.fases) and self.fases[i + 1][0] != RECOLOCAR:
            self.comenzar(i + 1)
            return
        if i + 1 < len(self.fases):
            self.siguiente_fase = i + 1
            self.texto.setText("Quita el dedo, vuelve a colocar el sensor y pulsa Continuar.")
            self.mostrar_texto("Continuar")
            return
        self.archivo.close()
        self.archivo = self.escritor = None
        self.terminado = True
        lineas = "<br>".join(f"{nombre}: {self.sin_dedo.get(nombre, 0)} s sin dedo" for nombre, _, _ in self.fases)
        self.titulo.setText("Prueba terminada")
        self.texto.setText(f"Guardada en {self.ruta}<br><br>{lineas}<br><br>Operaciones correctas: {self.correctas}")
        self.mostrar_texto("Nueva prueba")

    def recibir(self, muestras):
        for n, rojo, ir in muestras:
            self.ultimo_ir = ir
            if self.fase is None:
                continue
            nombre, segundos, _ = self.fases[self.fase]
            self.escritor.writerow([nombre, n, rojo, ir])
            self.cuenta += 1
            self.suma_ir += ir
            if self.cuenta % FS == 0:
                sin = self.suma_ir / FS < DEDO_MINIMO
                self.suma_ir = 0
                self.sin_dedo[nombre] = self.sin_dedo.get(nombre, 0) + sin
                self.aviso.setText("¡SIN DEDO! Vuelve a colocarlo." if sin else "")
            if self.cuenta == segundos * FS:
                self.terminar_fase()
        self.pintar()

    def estado_sensor(self, conectado, permanente):
        antes, self.conectado = self.conectado, conectado
        if conectado:
            if not antes:
                self.aviso.setText("")
            return
        self.ultimo_ir = 0
        if permanente and self.archivo:
            self.interrumpir()
        self.aviso.setText("¡SENSOR DESCONECTADO! Revisa el cable y el puerto.")

    def interrumpir(self):
        self.archivo.close()
        self.archivo = self.escritor = None
        self.fase, self.terminado = None, True
        self.titulo.setText("Prueba interrumpida")
        self.texto.setText(f"El sensor se desconectó. Lo grabado hasta ahora quedó en {self.ruta}.<br><br>Pulsa Reconectar en la ventana principal y repite la prueba.")
        self.mostrar_texto("Nueva prueba")
        self.pintar()

    def pintar(self):
        if self.fase is None:
            etiqueta = "pausa" if self.siguiente_fase and not self.terminado else ""
            self.reloj.fijar("--", 1.0, "#dcdfe4", etiqueta)
            return
        nombre, segundos, _ = self.fases[self.fase]
        self.reloj.fijar(str(segundos - self.cuenta // FS), 1 - self.cuenta / (segundos * FS), COLORES_FASE[nombre], nombre)

    def closeEvent(self, evento):
        if self.archivo:
            self.archivo.close()
            self.archivo = self.escritor = None
        self.mostrar_inicio()
        super().closeEvent(evento)


class Ajustes(QDialog):
    def __init__(self, padre, limites_fc, spo2_minima):
        super().__init__(padre, windowTitle="Ajustes")
        self.fc_min = QSpinBox(minimum=30, maximum=239)
        self.fc_max = QSpinBox(minimum=31, maximum=240)
        self.spo2_min = QSpinBox(minimum=70, maximum=99, value=int(spo2_minima))
        self.fc_min.valueChanged.connect(lambda v: self.fc_max.setMinimum(v + 1))
        self.fc_max.valueChanged.connect(lambda v: self.fc_min.setMaximum(v - 1))
        self.fc_max.setValue(int(limites_fc[1]))
        self.fc_min.setValue(int(limites_fc[0]))
        self.alarma = QCheckBox("Alarma al salir de los límites (en construcción)", enabled=False)
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            accepted=self.accept,
            rejected=self.reject,
        )
        botones.button(QDialogButtonBox.StandardButton.Ok).setText("Aceptar")
        botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        formulario = QFormLayout(self)
        formulario.addRow("FC mínima (lpm)", self.fc_min)
        formulario.addRow("FC máxima (lpm)", self.fc_max)
        formulario.addRow("SpO₂ mínima (%)", self.spo2_min)
        formulario.addRow(self.alarma)
        formulario.addRow(QLabel("Los límites son una referencia visual. La SpO₂ no está calibrada."))
        formulario.addRow(botones)


class Panel(QWidget):
    def __init__(self, fuente, origen, abrir=None):
        super().__init__(windowTitle="Pulxo-UES", styleSheet=ESTILO)
        self.origen, self.abrir, self.fallo, self.intento = origen, abrir, False, -np.inf
        self.cola = queue.Queue()
        self.rojo, self.ir, self.vista = deque(maxlen=VENTANA), deque(maxlen=VENTANA), deque(maxlen=VENTANA)
        self.fc, self.sat = deque(maxlen=TENDENCIA), deque(maxlen=TENDENCIA)
        self.tiempo, self.tiempo_tendencia = deque(maxlen=VENTANA), deque(maxlen=TENDENCIA)
        self.archivo = self.escritor = self.filtro = self.inicio = None
        self.con_dedo = 0
        self.midiendo, self.ultimo_latido = False, -np.inf
        self.ultima_muestra, self.conectado = time.monotonic(), True

        self.hora, self.estado = QLabel(), QLabel()
        icono = self.style().standardIcon
        self.boton = QPushButton(icono(QStyle.StandardPixmap.SP_DialogSaveButton), "Grabar", clicked=self.grabar)
        ajustes = QPushButton("Ajustes", clicked=self.configurar)
        self.boton_onda = QPushButton("Onda de pulso ↗", clicked=self.abrir_onda)
        self.ventana_onda = VentanaOnda()
        self.boton_prueba = QPushButton("Prueba ↗", clicked=self.abrir_prueba)
        self.ventana_prueba = VentanaPrueba()
        self.boton_reconectar = QPushButton("Reconectar", clicked=self.reconectar, visible=False, styleSheet=f"background: {ROJO}; color: #ffffff; font-weight: bold;")
        salir = QPushButton("Salir", clicked=self.close)
        barra = QHBoxLayout()
        barra.addWidget(self.hora)
        barra.addWidget(self.estado)
        barra.addStretch()
        barra.addWidget(QLabel("PULXO-UES · PULSIOXÍMETRO MAX30102", styleSheet="font-size: 16px; font-weight: bold;"))
        barra.addStretch()
        barra.addWidget(self.boton_reconectar)
        barra.addWidget(self.boton_prueba)
        barra.addWidget(self.boton_onda)
        barra.addWidget(ajustes)
        barra.addWidget(self.boton)
        barra.addWidget(salir)

        self.graf_pleth, self.curva = grafica("Pletismograma (infrarrojo)", "volumen sanguíneo (u.a.)", AZUL, VENTANA / FS)
        self.graf_pleth.getAxis("left").setStyle(showValues=False)
        self.graf_pleth.getAxis("left").setTicks([[], []])
        self.graf_pleth.showGrid(x=False, y=False)
        self.graf_pleth.setBackground("#ffffff")
        self.escala = ESCALA_MINIMA
        self.graf_pleth.setYRange(-ESCALA_MINIMA, ESCALA_MINIMA, padding=0)
        caja_fc, self.valor_fc, self.corazon = tarjeta("Frecuencia cardiaca (lpm)", AZUL, "♥")
        self.corazon.setStyleSheet(estilo_numero(APAGADO))
        caja_sat, self.valor_sat, _ = tarjeta("SpO₂", VERDE, "%")
        self.barra_pi, lateral = [QFrame(fixedSize=QSize(30, 14)) for _ in range(SEGMENTOS_PI)], QVBoxLayout()
        lateral.setSpacing(3)
        lateral.addStretch()
        for segmento in reversed(self.barra_pi):
            lateral.addWidget(segmento)
        lateral.addStretch()
        caja_pi, self.valor_pi, _ = tarjeta("Índice de perfusión (%)", "#24272b", lateral=lateral)
        caja_pi.setToolTip(
            f"Fuerza del pulso: cada segmento equivale a {PI_POR_SEGMENTO} % de PI. "
            f"Con {SEGMENTOS_BAJOS} segmentos o menos se pone ámbar: el sitio de medición es débil."
        )
        self.mostrar_barra_pi(None)
        self.graf_fc, self.curva_fc = grafica("Frecuencia cardiaca", "lpm", AZUL, TENDENCIA)
        self.graf_sat, self.curva_sat = grafica("SpO₂", "%", VERDE, TENDENCIA)
        self.graf_fc.setYRange(40, 160)
        self.graf_sat.setYRange(80, 100)
        self.zona_fc = zona(self.graf_fc, LIMITES_FC)
        self.zona_sat = zona(self.graf_sat, (SPO2_MINIMA, 100))

        izquierda, derecha = QVBoxLayout(), QGridLayout()
        izquierda.addWidget(self.graf_pleth)
        for fila, (tendencia, caja) in enumerate(((self.graf_fc, caja_fc), (self.graf_sat, caja_sat), (None, caja_pi))):
            derecha.addWidget(caja, fila, 0)
            if tendencia:
                derecha.addWidget(tendencia, fila, 1)
            derecha.setRowStretch(fila, 1)
        derecha.setColumnStretch(0, 1)
        derecha.setColumnStretch(1, 1)
        cuerpo = QHBoxLayout()
        cuerpo.addLayout(izquierda, 5)
        cuerpo.addLayout(derecha, 4)
        principal = QVBoxLayout(self)
        principal.addLayout(barra)
        principal.addLayout(cuerpo)

        self.iniciar_lectura(fuente)
        for intervalo, funcion in ((50, self.refrescar), (1000, self.calcular)):
            reloj = QTimer(self)
            reloj.timeout.connect(funcion)
            reloj.start(intervalo)

    def iniciar_lectura(self, fuente):
        self.hilo = threading.Thread(target=self.leer, args=(fuente,), daemon=True)
        self.hilo.start()

    def reconectar(self):
        self.ventana_prueba.estado_sensor(False, True)
        try:
            fuente = self.abrir()
        except serial.SerialException:
            self.fallo = True
            return
        self.fallo = False
        for datos in (self.rojo, self.ir, self.vista, self.tiempo, self.fc, self.sat, self.tiempo_tendencia):
            datos.clear()
        self.cola = queue.Queue()
        self.inicio = self.filtro = None
        self.con_dedo = 0
        self.ultima_muestra, self.intento = -np.inf, time.monotonic()
        self.iniciar_lectura(fuente)

    def leer(self, fuente):
        for m in muestras(fuente):
            self.cola.put(m)

    def refrescar(self):
        nuevas = []
        while not self.cola.empty():
            nuevas.append(self.cola.get())
        if not nuevas:
            return
        self.ultima_muestra = time.monotonic()
        if self.escritor:
            self.escritor.writerows(nuevas)
        self.ventana_prueba.recibir(nuevas)
        datos = np.array(nuevas, dtype=float)
        if self.inicio is None:
            self.inicio = datos[0, 0]
        self.rojo.extend(datos[:, 1])
        self.ir.extend(datos[:, 2])
        self.vista.extend(self.filtrar(datos[:, 2]))
        self.ajustar_escala()
        self.tiempo.extend((datos[:, 0] - self.inicio) / FS)
        self.curva.setData(np.array(self.tiempo), np.array(self.vista))
        avanzar(self.graf_pleth, 0, self.tiempo[-1], VENTANA / FS)
        if self.midiendo:
            self.detectar_latidos(len(nuevas))

    def filtrar(self, ir):
        salida = np.zeros(len(ir))
        for k, valor in enumerate(ir):
            if valor < DEDO_MINIMO:
                self.filtro, self.con_dedo = None, 0
                continue
            if self.filtro is None:
                self.filtro = sosfilt_zi(SOS) * valor
            filtrado, self.filtro = sosfilt(SOS, [valor], zi=self.filtro)
            self.con_dedo += 1
            if self.con_dedo > ESTABILIZACION:
                salida[k] = -filtrado[0]
        return salida

    def ajustar_escala(self):
        objetivo = max(ESCALA_MINIMA, MARGEN_ESCALA * np.percentile(np.abs(self.vista), 98))
        if objetivo > self.escala or objetivo < HISTERESIS_ESCALA * self.escala:
            self.escala = objetivo
            self.graf_pleth.setYRange(-objetivo, objetivo, padding=0)

    def detectar_latidos(self, nuevas):
        vista, tiempo = np.array(self.vista), np.array(self.tiempo)
        reciente = vista[-3 * FS:]
        umbral = (reciente.max() + reciente.min()) / 2
        cruces = np.flatnonzero((vista[:-1] < umbral) & (vista[1:] >= umbral)) + 1
        for k in cruces[cruces >= len(vista) - nuevas]:
            if tiempo[k] - self.ultimo_latido >= 0.6 * 60 / self.fc[-1]:
                self.ultimo_latido = tiempo[k]
                self.latir()

    def latir(self):
        self.corazon.setStyleSheet(estilo_numero(ROJO))
        QTimer.singleShot(150, self.corazon, lambda: self.corazon.setStyleSheet(estilo_numero(APAGADO)))

    def calcular(self):
        self.hora.setText(f"{datetime.now():%H:%M:%S}")
        rojo, ir = np.array(self.rojo), np.array(self.ir)
        fiable = False
        permanente = not self.hilo.is_alive()
        conectado = not permanente and time.monotonic() - self.ultima_muestra < SIN_DATOS
        if self.conectado and not conectado:
            QApplication.beep()
        self.conectado = conectado
        self.ventana_prueba.estado_sensor(conectado, permanente)
        reconectando = not conectado and not permanente and time.monotonic() - self.intento < ESPERA_RECONEXION
        self.boton_reconectar.setVisible(self.abrir is not None and not conectado and not reconectando)
        if reconectando:
            estado = "Reconectando…"
        elif not conectado:
            estado = "Desconectado · no se pudo abrir el puerto" if self.fallo else "Desconectado"
        elif len(ir) < VENTANA:
            estado = "Llenando ventana"
        elif ir.min() < DEDO_MINIMO:
            estado = "Sin dedo"
        else:
            estado = "Midiendo"
            fiable = calidad_senal(ir) >= CALIDAD_MINIMA
        self.midiendo = fiable
        if self.ventana_onda.isVisible():
            self.ventana_onda.actualizar(ir if self.midiendo else None, self.tiempo[-1] if self.tiempo else 0)
        grabando = f" · <span style='color: {ROJO};'>● GRABANDO</span>" if self.archivo else ""
        self.estado.setText(f"{self.origen} · {estado}{grabando}")
        self.estado.setStyleSheet("" if conectado else f"color: {'#9a6700' if reconectando else ROJO}; font-weight: bold;")

        if not self.midiendo:
            for valor in (self.valor_fc, self.valor_sat, self.valor_pi):
                valor.setText("--")
            self.mostrar_barra_pi(None)
            return
        self.fc.append(frecuencia_cardiaca(ir))
        self.sat.append(spo2(rojo, ir))
        self.valor_fc.setText(f"{self.fc[-1]:.0f}")
        self.valor_sat.setText(f"{self.sat[-1]:.0f}")
        pi = indice_perfusion(ir)
        self.valor_pi.setText(f"{pi:.1f}")
        self.mostrar_barra_pi(pi)
        self.tiempo_tendencia.append(self.tiempo[-1])
        self.curva_fc.setData(list(self.tiempo_tendencia), list(self.fc))
        self.curva_sat.setData(list(self.tiempo_tendencia), list(self.sat))
        for grafica_tendencia in (self.graf_fc, self.graf_sat):
            avanzar(grafica_tendencia, 0, self.tiempo_tendencia[-1], TENDENCIA)

    def mostrar_barra_pi(self, pi):
        encendidos = 0 if pi is None else segmentos_pi(pi)
        color = COLORES_ZONA[0] if encendidos <= SEGMENTOS_BAJOS else VERDE
        for k, segmento in enumerate(self.barra_pi):
            segmento.setStyleSheet(estilo_segmento(color if k < encendidos else SEGMENTO_APAGADO))

    def abrir_onda(self):
        if not self.ventana_onda.isVisible():
            self.ventana_onda.show()
            self.ventana_onda.encajar(self.screen().availableGeometry())
        self.ventana_onda.raise_()
        self.ventana_onda.activateWindow()
        self.ventana_onda.actualizar(np.array(self.ir) if self.midiendo else None, self.tiempo[-1] if self.tiempo else 0)

    def abrir_prueba(self):
        self.ventana_prueba.show()
        self.ventana_prueba.raise_()
        self.ventana_prueba.activateWindow()

    def configurar(self):
        ajustes = Ajustes(self, self.zona_fc.getRegion(), self.zona_sat.getRegion()[0])
        if ajustes.exec():
            self.fijar_limites((ajustes.fc_min.value(), ajustes.fc_max.value()), ajustes.spo2_min.value())

    def fijar_limites(self, limites_fc, spo2_minima):
        self.zona_fc.setRegion(limites_fc)
        self.zona_sat.setRegion((spo2_minima, 100))

    def grabar(self):
        if self.archivo:
            self.archivo.close()
            self.archivo = self.escritor = None
            self.boton.setText("Grabar")
            return
        Path("sesiones").mkdir(exist_ok=True)
        ruta = Path("sesiones") / f"sesion_{datetime.now():%Y%m%d_%H%M%S}.csv"
        self.archivo = open(ruta, "w", newline="")
        self.escritor = csv.writer(self.archivo)
        self.escritor.writerow(["n", "rojo", "ir"])
        self.boton.setText("Detener")

    def closeEvent(self, evento):
        self.ventana_onda.close()
        self.ventana_prueba.close()
        if self.archivo:
            self.archivo.close()
        super().closeEvent(evento)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit("Usar app/interfaz.py con el COM 3 o con el simulador")
    if len(sys.argv) == 1:
        sys.argv.append("COM11")

    puertos = []

    def abrir():
        while puertos:
            puertos.pop().close()
        if sys.argv[1] == "simulador":
            return simulador()
        puertos.append(serial.Serial(sys.argv[1], BAUDIO, timeout=1))
        return iter(puertos[0].readline, None)

    origen = "Simulador" if sys.argv[1] == "simulador" else f"Arduino ({sys.argv[1]})"
    app = QApplication(sys.argv)
    panel = Panel(abrir(), origen, abrir)
    panel.resize(1280, 720)
    panel.show()
    sys.exit(app.exec())
