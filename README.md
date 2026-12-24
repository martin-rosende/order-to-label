<div align="center">

<img src="app/pages/icon.png" width="96" alt="">

# order-to-label

**Deja de copiar direcciones de Shopify a Correos.**<br>
Gratis, para tiendas pequeñas de España. Dos clics y tienes la etiqueta, con tu propio contrato de Correos y el seguimiento ya puesto en Shopify.

[![Pruebas](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml/badge.svg)](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml)
![Python 3.9 o posterior](https://img.shields.io/badge/Python-3.9%2B-2563EB)
![Sin paquetes de Python](https://img.shields.io/badge/paquetes_de_Python-ninguno-15803D)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-334155)](LICENSE)

![La introducción, y después cómo se corrige una dirección y se crea una etiqueta en la demo](docs/demo.gif)

[English](README.en.md)

</div>

## Por qué lo he hecho

Hola, soy Martín, estudio empresa y datos en Madrid. También llevo la tienda online de una marca pequeña de ropa.

Con cada pedido hacía lo mismo: copiar la dirección de Shopify, pegarla en Correos casilla por casilla, crear la etiqueta, copiar el código de seguimiento y volver a pegarlo en Shopify. Es un rollo, y una cifra mal en el código postal puede mandar el paquete a otra ciudad.

Así que aprendí cómo funcionan Shopify y Correos por dentro y monté esto. A mí me ha sido súper útil, y lo comparto gratis porque seguro que no soy el único con este problema.

Sigo aprendiendo. **Si algo falla, no se entiende o echas algo en falta, [dímelo](https://github.com/martin-rosende/order-to-label/issues).** No hace falta saber programar: entra en GitHub, que es gratis, y cuéntame qué hiciste y qué viste. No pongas nunca claves ni datos de clientes. Y si te sirve, también me encantará saberlo.

## ¿Y la app oficial de Correos?

Existe, es gratis y también usa tu contrato: [Correos Ecommerce](https://apps.shopify.com/correos-ecommerce?locale=es). Si no tienes contrato, mira Shopify Shipping, Sendcloud o Packlink. **Si alguna te funciona bien, quédate con ella.**

Esta es para quien quiere algo pequeño que hace una sola cosa, enseña cada dirección antes de pagar y no manda los datos de sus clientes a nadie más que a Shopify y Correos.

## Pruébalo en un minuto

**En un Mac con chip de Apple** (M1 o posterior, macOS 13 o posterior), [descarga la app](https://github.com/martin-rosende/order-to-label/releases/latest/download/order-to-label-mac.zip) y descomprímela. No necesitas nada más. La primera vez el Mac te avisará, porque la app no está firmada con una cuenta de Apple: cierra el aviso, ve a Ajustes del Sistema, Privacidad y seguridad, y pulsa **Abrir igualmente**. La introducción te lleva a la demo.

**En Windows, Linux u otro Mac,** solo necesitas [Python](https://www.python.org/downloads/) 3.9 o posterior. Pulsa el botón verde **Code**, luego **Download ZIP**, y descomprímelo. Abre Terminal en esa carpeta (o Símbolo del sistema en Windows) y escribe:

```
python3 order_to_label.py --demo
```

En Windows, escribe `py` en vez de `python3`.

En la demo nada es real y no pide cuenta ni claves, así que toca todo lo que quieras. Tiene siete pedidos inventados con problemas de verdad: una provincia que no cuadra con el código postal, una calle sin número, una aduana y un envío al que Correos nunca responde.

## Qué hace por ti

| | |
|---|---|
| **Se acabó copiar** | Tus pedidos pagados ya están ahí, con el nombre, la dirección y el peso puestos. |
| **Ve el error antes de pagar** | Las dos primeras cifras del código postal son la provincia. Si no cuadran con el pedido, te avisa. Si la ciudad coincide con el código, la provincia se arregla con un clic. |
| **Una etiqueta o todas** | Ves qué se va a enviar y eliges cuáles. Todas se abren en un solo archivo, listo para imprimir. |
| **Te deja cambiar de idea** | Anula una etiqueta con un botón. Correos anula el envío, Shopify quita el código y el pedido vuelve a la lista. |
| **Te ayuda a preparar el paquete** | Muestra los artículos, la nota del pedido y el envío que eligió el cliente. |
| **Avisa al cliente** | El código de seguimiento va a Shopify, y Shopify puede mandar el email. |

Busca pedidos nuevos solo. Si corriges un peso, lo recuerda para el próximo pedido con el mismo producto y cantidad. Está en español y en inglés, y tiene modo oscuro.

> **Estado: nuevo, pero de verdad.** El 24 de diciembre de 2026 creó sus primeras etiquetas reales de Correos, con pedidos de prueba. La etiqueta, el seguimiento en Shopify y el email funcionaron, y después se anularon los envíos. Todavía es joven, así que revisa tus primeras etiquetas.

## Nunca paga dos veces por su cuenta

Esta es la parte difícil. Si Correos recibe la petición y la respuesta se pierde, ¿has pagado o no? Cada pedido tiene una pequeña ficha en el disco. Se guarda antes de preguntar a Correos y solo avanza.

```mermaid
stateDiagram-v2
    state "enviando" as sending
    state "creado" as created
    state "etiquetado" as labelled
    state "hecho" as done
    [*] --> sending: se guarda la ficha y se pregunta a Correos
    sending --> created: Correos da un código
    created --> labelled: se guarda el PDF
    labelled --> done: Shopify tiene el código
    sending --> [*]: Correos rechaza los datos, o lo has buscado y no está
```

- Si la respuesta se pierde, el pedido queda **bloqueado** hasta que mires en tu cuenta de Correos.
- Si el programa se cierra a medias, sigue desde el último paso y nunca repite el pago.
- Si el pedido o la dirección cambian en Shopify, se para o te avisa.
- Una pestaña vieja no puede volver a enviar un pedido.
- Anular funciona igual: si Correos no responde, la etiqueta queda bloqueada hasta que termines.

Para comprobarlo, [una simulación](tests/simulate.py) usa la app al azar mientras se pierden respuestas, el programa se cierra, el disco se llena y el usuario hace doble clic. En 160.000 acciones, ningún pedido tuvo dos envíos pagados y no se perdió ningún código. Una versión más corta se ejecuta con cada cambio.

## Tus claves y los datos de tus clientes

- **No hay ningún servidor en medio ni nadie que te rastree.** La app habla con Shopify, con Correos y, la primera vez, con nodejs.org y npm para descargar la herramienta oficial de Shopify.
- **Tus claves se quedan en tu ordenador**, en `~/.order-to-label/.env`, fuera de esta carpeta. En Mac y Linux solo las puede leer tu usuario.
- **Otras webs no pueden usarla.** Solo responde en tu ordenador, y la página tiene una clave nueva cada vez.
- **Pide dos permisos:** leer pedidos y añadirles envíos. No puede cambiar productos, precios ni clientes.
- **Las etiquetas viejas se borran** al abrir la app, 30 días después de terminar el pedido.

Más detalles en [SECURITY.md](SECURITY.md).

## Úsala con tu tienda

Necesitas una tienda Shopify, con cualquier plan, y un contrato de Correos con acceso a su API. Si no sabes si lo tienes, pregunta a Correos.

1. **Ábrela.** Abre la app de Mac o, si has descargado el código, haz doble clic en `Abrir order-to-label.command` en Mac o en `Abrir order-to-label.bat` en Windows. En Linux, escribe `python3 order_to_label.py`.
2. **Conecta tu tienda.** Escribe tu web y aprueba el acceso en Shopify. No tienes que crear ninguna app de Shopify.
3. **Pega tus claves de Correos** y los números de tu contrato. Revisa el remitente, porque sale en las etiquetas.

Solo se hace una vez. Después, tus pedidos pagados están ahí cada vez que la abres.

## Límites

- Península y Baleares. Los pedidos a Canarias, Ceuta, Melilla y otros países se bloquean.
- Un paquete por pedido, hasta 30 kg, y hasta 50 etiquetas en un archivo.
- Úsala en un solo ordenador. Dos ordenadores no comparten sus fichas.
- No comprueba que la calle exista ni que la ciudad sea la del código postal.
- **Windows es una beta.** Las pruebas se ejecutan allí con cada cambio, pero nadie ha usado aún la app a mano. Si la pruebas, cuéntame qué tal.
- Puedes anular una etiqueta desde la app durante 30 días, y solo si Correos no tiene aún el paquete. Si la acabas de crear, puede que tengas que esperar unos minutos.

## El código

Solo la biblioteca estándar de Python, HTML y JavaScript sin nada más, y una pequeña ventana en Swift para Mac. Para conectar una tienda real, la configuración descarga la herramienta oficial de Shopify. Los nombres y comentarios del código están en inglés.

| | |
|---|---|
| `order_to_label.py` | Arranca el programa |
| `app/shipping.py` | Envía o anula un pedido, paso a paso, sin pagar nunca dos veces |
| `app/address.py` | Separa y revisa direcciones |
| `app/shopify.py`, `app/correos.py` | Hablan con cada servicio |
| `app/server.py`, `app/net.py` | El servidor local y las llamadas seguras a otros servidores |
| `app/desk.py`, `app/setup.py`, `app/demo.py` | La pantalla principal, la configuración y los pedidos inventados |
| `app/pages/` | Las pantallas |
| `mac/` | La app de Mac |
| `tests/` | `python3 -m unittest`, sin usar internet, y la simulación |

<details>
<summary><b>Crear la app de Mac</b></summary>

Con [uv](https://docs.astral.sh/uv) y las herramientas de Apple (`xcode-select --install`), ejecuta `./mac/build.sh`. Crea `dist/order-to-label.app` y un zip para el mismo tipo de Mac en el que lo haces, con macOS 13 o posterior. No necesita Python para funcionar.

La app no está firmada con una cuenta de Apple. En otro Mac tendrás que permitirla una vez en Ajustes del Sistema, Privacidad y seguridad. Al abrir una etiqueta, la app hace una copia para Vista Previa y la borra cuando cierras la app.

</details>

---

Hecho por [Martín Rosende](https://github.com/martin-rosende), con ayuda de IA: Claude escribió la mayor parte del código, y Codex y Gemini lo revisaron. No tiene relación con Correos ni con Shopify. Licencia MIT. La fuente Archivo tiene [su propia licencia](app/pages/archivo-LICENSE.txt).
