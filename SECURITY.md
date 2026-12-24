# Seguridad

## Avisar de un problema

No abras un issue público. Usa **Security, Report a vulnerability** en este repositorio. No envíes nunca claves, etiquetas ni datos de clientes reales.

## Qué protege la app

- **Tus claves.** Se guardan en `~/.order-to-label/.env`, nunca en esta carpeta. La página puede saber que hay un secreto guardado, pero no leerlo. La herramienta de Shopify guarda su propia sesión.
- **Tu dinero.** Se guarda una ficha antes de preguntar a Correos, así que una respuesta perdida nunca crea un segundo envío por su cuenta.
- **Tus clientes.** Las fichas no guardan nombres ni direcciones. Las etiquetas sí, y se borran 30 días después de terminar el pedido, la próxima vez que abres la app.
- **La página local.** Solo escucha en `127.0.0.1`. Cada petición que lee pedidos o cambia algo necesita el host correcto, el origen correcto y una clave que es nueva cada vez. La página no carga nada de internet.
- **Las descargas.** Node.js se compara con su SHA-256 publicado. La herramienta de Shopify tiene una versión fija y viene de npm.

## Qué no puede proteger

- Un programa que se ejecuta con tu usuario puede leer tus archivos, también estos.
- En Linux, otro usuario del mismo ordenador podría ver la clave de la página mientras se abre el navegador.
- Si cierras la app y dejas abierta su pestaña, otro usuario del mismo ordenador podría arrancar un programa en el mismo puerto y recibir lo que escribas ahí. Cierra también la pestaña. La app de Mac tiene su propia ventana y no tiene este problema.
- El historial del navegador y la terminal guardan la dirección de la página. Su clave deja de servir al cerrar la app.
