# Pulxo-UES

Prototipo de pulsioxímetro con el sensor óptico MAX30102 y un Arduino Nano. El Arduino lee la luz roja e infrarroja que vuelve del dedo y la envía por USB a una aplicación en Python. La aplicación calcula la frecuencia cardiaca (FC), la saturación de oxígeno (SpO2) y el índice de perfusión (PI), y los muestra en vivo.

> **Aviso:** Pulxo-UES es un prototipo académico. Sus valores de SpO2 no están calibrados contra gasometría arterial y no deben usarse para decisiones médicas.

## Resultados

### Panel en vivo

![Panel en vivo con el pletismograma, la FC, la SpO2, el índice de perfusión y sus tendencias](docs/panel.png)

Sesión con el sensor MAX30102 en una persona.

### Morfología de la onda de pulso

![Ventana Onda de pulso: latido promedio, segunda derivada con las ondas a-e y cambio respecto a la línea base](docs/onda_pulso.png)

Una prueba completa (reposo, aritmética mental y recuperación) en una persona. En gris, la línea base tomada durante el reposo; en color, un momento posterior de la prueba. Es un solo registro: muestra lo que mide la aplicación, no permite sacar conclusiones sobre el efecto de cada fase.

### Validación contra ECG (BIDMC, 53 registros)

![Gráficos Bland-Altman de FC, RMSSD y SDNN calculados con PPG contra ECG](validacion/bidmc_bland_altman.png)

| Medida | Ventanas | Sesgo | ±1.96·DE | MAE | RMSE | r |
|---|---|---|---|---|---|---|
| FC (lpm) | 2544 | −2.52 | 18.15 | 2.91 | 9.59 | 0.80 |
| FC con calidad ≥ 0.5 (lpm) | 2173 | −0.99 | 9.99 | 1.34 | 5.19 | 0.93 |
| RMSSD (ms) | 417 | 1.51 | 39.71 | 11.97 | 20.29 | 0.87 |
| SDNN (ms) | 417 | 0.88 | 21.61 | 6.17 | 11.05 | 0.93 |

Los registros de BIDMC son de pacientes en cuidados intensivos y no se tomaron con este sensor: validan el algoritmo, no el hardware.

### Índices de la segunda derivada contra la edad (PPG-BP, 219 sujetos)

![b/a y AGI contra la edad a 1000 Hz y a 100 Hz con pasa-bajos de 8 y 12 Hz](validacion/apg_ppgbp.png)

| Configuración | r de b/a con la edad | r de AGI con la edad | Registros con las ondas a–e completas |
|---|---|---|---|
| 1000 Hz, pasa-bajos 15 Hz | 0.37 | 0.42 | 100 % |
| 100 Hz, pasa-bajos 8 Hz | 0.56 | 0.53 | 75 % |
| 100 Hz, pasa-bajos 12 Hz (la de la aplicación) | 0.52 | 0.43 | 96 % |

## Cómo funciona

```
MAX30102 ──I²C──▶ Arduino Nano ──USB (115200 baudios, 100 muestras/s)──▶ lector ─▶ procesamiento ─▶ interfaz
```

1. El MAX30102 enciende por turnos un LED rojo (660 nm) y uno infrarrojo (880 nm) y mide con su fotodiodo cuánta luz regresa.
2. El Arduino envía cada muestra como una línea `n,rojo,ir`.
3. La aplicación filtra las señales, calcula FC, SpO2 y PI, y los muestra en un panel en vivo que también puede grabar la sesión.

## Hardware

- Sensor MAX30102
- Arduino Nano
- Protoboard, cables y cable USB

| MAX30102 | Arduino Nano |
|---|---|
| VIN | 5V (comprueba qué tensión admite tu módulo) |
| GND | GND |
| SDA | A4 |
| SCL | A5 |

## Firmware

1. En el Arduino IDE, instala desde el Gestor de bibliotecas la **SparkFun MAX3010x Pulse and Proximity Sensor Library**.
2. Abre `firmware/firmware.ino`, elige la placa **Arduino Nano** y cárgalo.

Configuración del sensor:
- **LED:** unos 12 mA.
- **Muestreo:** 400 muestras/s promediadas de 4 en 4, lo que da 100 muestras/s.
- **ADC:** pulso de 411 µs (18 bits) y rango de 4096 nA.

Al arrancar, el firmware envía dos líneas de cabecera que empiezan por `#` y después una línea `n,rojo,ir` por muestra. Si no encuentra el sensor, envía `# ERROR: MAX30102 no encontrado` y se detiene.

## Aplicación en Python

Requiere Python 3.12. Instalación:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Uso

Antes de empezar, cierra el Monitor Serie del Arduino IDE, porque el puerto solo lo puede usar un programa a la vez. El nombre del puerto (`COM5` en los ejemplos) aparece en el Arduino IDE, en **Herramientas → Puerto**.

| Comando | Qué hace |
|---|---|
| `python app/interfaz.py COM5` | Abre el panel en vivo (sin indicar puerto usa `COM11`): pletismograma (curva de pulso), FC, SpO2 y PI, con la tendencia del último minuto de FC y SpO2 junto a su tarjeta. La tarjeta de PI lleva una barra de fuerza del pulso. El botón **Onda de pulso** abre una segunda ventana que compara la forma de tu onda con tu propia línea base; al pasar el ratón sobre sus medidas y ondas se explica cada una. El botón **Prueba** guía el protocolo de reposo, aritmética mental y recuperación. **Grabar** guarda la sesión en `sesiones/`. |
| `python app/protocolo.py COM5` | El mismo protocolo de la ventana **Prueba**, desde la consola: reposo A (3 min), reposo B (2 min, con el sensor recolocado), aritmética (2 min) y recuperación (2 min). |
| `python app/lector.py COM5` | Graba la sesión en un CSV de `sesiones/` sin interfaz. Se termina con Ctrl+C. |
| `python app/procesamiento.py sesiones/<archivo>.csv` | Calcula la FC y la SpO2 de una grabación. |
| `python app/validacion_bidmc.py datos/bidmc` | Compara la FC, el RMSSD y el SDNN calculados con el PPG contra los del ECG, con los registros de la base pública BIDMC (PhysioNet). Imprime sesgo, MAE, RMSE y r, y guarda los gráficos Bland-Altman en `validacion/`. |
| `python app/apg_ppgbp.py "datos/ppgbp/Data File"` | Calcula la segunda derivada del pulso (APG) con los registros de la base pública PPG-BP, extrae los índices b/a y AGI del latido promedio de cada registro y los correlaciona con la edad. Guarda los gráficos en `validacion/`. |

La barra superior del panel indica el estado:
- **Llenando ventana:** los primeros 10 s.
- **Sin dedo:** la señal infrarroja está por debajo del umbral de detección.
- **Midiendo:** hay dedo. El panel muestra valores si la calidad de la señal es al menos 0.5; con menos, las tarjetas muestran `--` aunque el estado siga en **Midiendo**.
- **Desconectado:** no llegan datos desde hace 2 s o se perdió el puerto, por ejemplo porque se desenchufó el cable USB. El botón **Reconectar** vuelve a abrirlo.

Con **Llenando ventana**, **Sin dedo** o **Desconectado**, las tarjetas muestran `--`.

### Formato de las grabaciones

Las grabaciones son archivos CSV con las columnas `n,rojo,ir`:
- `n` es el contador de muestras del Arduino. Un salto en `n` indica muestras perdidas.
- `rojo` e `ir` están en cuentas del ADC.

Los archivos del protocolo (`protocolo_*.csv`) tienen además una primera columna `fase`.

La carpeta `sesiones/` no se sube al repositorio, porque contiene datos de salud.

## Procesamiento

- **Filtro de cálculo:** pasa-banda Butterworth de orden 4, con −6 dB en 0.5 y 4 Hz (30 y 240 lpm), aplicado en ambos sentidos (fase cero). Separa el pulso del nivel continuo, de la respiración y del ruido rápido.
- **Pletismograma:** curva del canal infrarrojo, invertida para que la sístole quede hacia arriba y filtrada en tiempo real con un pasa-altos de primer orden en 0.5 Hz y un pasa-bajos Butterworth de orden 2 en 8 Hz, con un retraso de unas decenas de milisegundos. La banda más ancha que la de cálculo conserva la forma de la onda, incluida la muesca dícrota. La escala vertical se adapta despacio a la amplitud de la señal y no se muestra: es 1.5 veces el percentil 98 del valor absoluto de la ventana de 10 s, con un mínimo de 100 cuentas, y solo cambia si crece o si baja de 0.7 veces la actual, para que no se mueva con cada latido. La amplitud cuantitativa es el índice de perfusión. Sin dedo y durante los 2 s siguientes a colocarlo, la curva queda plana, porque el filtro se reinicia al detectar el dedo y así su transitorio no se dibuja. El eje de tiempo empieza en 0 al abrir la aplicación, no en el contador del Arduino.
- **Frecuencia cardiaca:** FC = 60 · 100 / L, donde L es el retardo, en muestras, del primer pico de la autocorrelación de la señal infrarroja filtrada cuya altura es al menos la mitad del máximo, buscado entre 30 y 240 lpm. Tomar el primer pico, y no el máximo, evita que se elija el retardo de 2 o 3 latidos cuando la amplitud del pulso varía, por ejemplo con la respiración. A diferencia del conteo de picos, no se confunde con la muesca dícrota, que da dos picos por latido. Como L es un número entero de muestras, el error de redondeo es como máximo ±FC²/12 000 lpm: ±0.3 lpm a 60 lpm y ±1.9 lpm a 150 lpm.
- **SpO2:** R = (AC/DC rojo) / (AC/DC infrarrojo), donde AC es la desviación típica de la señal filtrada y DC la media de la señal sin filtrar. SpO2 = 110 − 25·R es la recta del diseño de referencia TIDA-00301 de Texas Instruments, basada en las curvas de calibración de Nellcor OxiMax (2003). No está calibrada para este sensor, y el resultado se limita a 100 %.
- **Morfología de la onda de pulso (ventana Onda de pulso):** indicador de morfología de la onda de pulso asociado al envejecimiento vascular. La señal infrarroja se invierte, se le quita la tendencia y pasa por un pasa-bajos Butterworth de orden 3 en 12 Hz. Cada latido se ubica por el máximo de su primera derivada (la subida del pulso), y la onda a es el máximo de la segunda derivada (APG) en los 0.12 s anteriores. Los latidos de los últimos 10 s se alinean en la onda a y se promedian; sobre el latido promedio se buscan las ondas b, c, d y e y se calculan b/a y AGI = (b − c − d − e)/a. **Fijar línea base** guarda la mediana de b/a, AGI, PI y FC de los últimos 30 s y el latido promedio de ese momento. Desde entonces, la ventana dibuja el latido de la línea base en gris debajo del actual, muestra el cambio de cada medida (absoluto para b/a y AGI, en % para PI y FC) y una gráfica de su evolución. La línea base compara a cada persona consigo misma. Las tarjetas marcan además si PI y FC están dentro de un rango habitual de adultos y, si se elige la edad (y opcionalmente el sexo), si AGI está en el rango esperado según Takazawa et al. (1998); es una referencia de grupo, no un diagnóstico. Como validación del algoritmo, en la base pública PPG-BP (219 sujetos, analizados a 100 Hz con este mismo método) b/a se correlaciona con la edad con r = 0.52 (IC 95 % 0.41–0.61) y AGI con r = 0.43, pero predecir la edad con ellos casi no mejora a decir la media (error de 11.3 frente a 12.3 años): es una tendencia de grupo, no una medida de la edad ni de la rigidez arterial de una persona.
- **Calidad de señal:** autocorrelación de la señal infrarroja filtrada en el período del pulso, dividida entre su valor en retardo cero. Vale cerca de 1 con un pulso regular y cerca de 0 con ruido o señal plana. Por debajo de `CALIDAD_MINIMA` (0.5) el panel no muestra FC, SpO2 ni índice de perfusión. La calidad no se muestra en pantalla: solo decide si se muestran los valores. La variabilidad no depende de este umbral: un ritmo irregular también baja la calidad, y con él se perdería la variabilidad alta real.
- **Índice de perfusión:** pico a pico de la señal infrarroja filtrada, sin el primer ni el último segundo de la ventana, dividido entre la media de la señal sin filtrar y multiplicado por 100. La barra de la tarjeta enciende un segmento por cada 0.5 % de PI, hasta 10, y pasa a ámbar con 2 segmentos o menos; son cortes del prototipo, no un estándar. Las barras de los pulsioxímetros comerciales miden la amplitud del pulso, no su regularidad, que es lo que mide la calidad de señal.
- **Variabilidad del pulso (RMSSD y SDNN):** se detectan los picos del pulso en la señal infrarroja filtrada, con interpolación parabólica para pasar de los 10 ms de la muestra a una fracción de ella. Se descartan los intervalos que se alejan más de 30 % de la mediana. RMSSD es la raíz cuadrática media de las diferencias entre intervalos sucesivos; SDNN es la desviación típica de los intervalos. Se calcula sobre ventanas de 60 s. Es variabilidad del pulso (PPG), no HRV de ECG. Solo se usa en la validación con BIDMC; la aplicación no la muestra.
- **En vivo:** cada segundo se calcula sobre los últimos 10 s, así que los valores mostrados son el promedio de esos 10 s.

## Pruebas

```
python app/test_lector.py
python app/test_procesamiento.py
python app/test_interfaz.py
python app/test_prueba.py
python app/test_protocolo.py
python app/test_validacion_bidmc.py
python app/test_apg_ppgbp.py
```

Cada prueba termina sin errores si todo está bien.

## Estructura

```
firmware/firmware.ino   adquisición en el Arduino
app/lector.py           lectura del puerto serie y grabación en CSV
app/procesamiento.py    filtrado, FC, SpO2 e índice de perfusión
app/interfaz.py         panel en vivo
app/protocolo.py        protocolo de reposo, aritmética y recuperación
app/validacion_bidmc.py comparación contra la base pública BIDMC
app/apg_ppgbp.py        segunda derivada del pulso (b/a, AGI) contra la edad, con PPG-BP
app/test_*.py           pruebas automáticas
datos/                  bases públicas descargadas (no se suben al repositorio)
validacion/             gráficos de la validación
docs/                   imágenes
sesiones/               grabaciones (no se suben al repositorio)
```

## Estado

- ✅ Adquisición, procesamiento e interfaz implementados, con pruebas automáticas.
- ✅ Prueba con el sensor real en una persona.
- ⏳ Repetir la prueba en más personas.
- ⏳ Ajuste del umbral de detección de dedo (`DEDO_MINIMO` en `app/interfaz.py`).
- ⏳ Calibración de la SpO2 contra un oxímetro comercial.
