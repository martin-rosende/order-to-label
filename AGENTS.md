# Cómo trabajamos

Un issue, una rama, un pull request.

1. **Issue.** Martín pone el objetivo y los límites: qué puede cambiar y qué decide él. Se escribe como issue.
2. **Enseñar el problema.** Para un fallo, primero una prueba que falle. Para algo nuevo, la prueba que dice que funciona.
3. **Construir.** El cambio más pequeño que pase. Los arreglos que no tienen que ver van en su propio issue.
4. **Revisar.** Otra sesión, que no escribió el código, revisa el cambio. Si toca etiquetas, pagos, direcciones o claves, también lo revisa Codex.
5. **Fusionar.** Solo con las pruebas en verde en el último commit y la revisión hecha sobre él. Un commit nuevo necesita las dos cosas otra vez. Decide Martín.

## Reglas

- Los textos para personas, en español: README, seguridad, issues, pull requests y commits. El código y sus comentarios, en inglés.
- Pruebas con `python3 -m unittest`. No usan internet.
- Solo la biblioteca estándar de Python, 3.9 o posterior.
- No crear nunca una etiqueta real de Correos ni cambiar un pedido real de Shopify sin permiso de Martín para ese pedido. Usar `--demo` o los servicios falsos de `app/demo.py`.
- Los datos de prueba son inventados. Nada de datos de clientes, claves ni archivos `.env` en git.
- No partir un cambio ni añadir commits vacíos para subir el número de contribuciones.
