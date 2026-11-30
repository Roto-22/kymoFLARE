# Publicar manualmente en GitHub — versión `v0.1-beta`

## 1. Verificación de autoría y privacidad (obligatoria)

Confirmar que `Roberto Muñoz` en `LICENSE`, `CITATION.cff` y `pyproject.toml` es la firma con la que deseas publicar. Revisar el directorio con `git status` antes del primer commit; no añadir videos originales, carpetas de campaña, datos de personas ni material confidencial.

## 2. Crear repositorio vacío

En GitHub crear un repositorio **Public** llamado `kymoFLARE`. Elegir "no agregar README / license / .gitignore" porque este ZIP ya los contiene.

## 3. Subir desde Ubuntu (recomendado)

Descomprimir el archivo recibido. **GitHub no convierte automáticamente un ZIP subido como archivo del repositorio en el código fuente navegable.** Por ello debes subir el contenido extraído:

```bash
cd /ruta/a/kymoFLARE-v0.1-beta
git init
git branch -M main
git add .
git status   # comprobar que no contiene datos de experimentos
git commit -m "Public beta v0.1-beta"
git remote add origin https://github.com/TU_USUARIO/kymoFLARE.git
git push -u origin main
git tag -a v0.1-beta -m "First public beta"
git push origin v0.1-beta
```

GitHub CLI (opcional) o la interfaz web pueden crear el repositorio; esta guía no usa integraciones de ChatGPT.

## 4. Publicar Release

En GitHub, abrir **Releases → Draft a new release**, elegir el tag `v0.1-beta`, asignar el título `kymoFLARE v0.1-beta — First Public Beta` y, si te interesa, adjuntar este ZIP como archivo descargable. El código fuente del repositorio y el ZIP de descarga son dos presentaciones distintas.

## 5. Texto sugerido para la Release

> First public beta of kymoFLARE, an Ubuntu desktop tool for RGB/HSV flame-front segmentation, temporal tracking, kymograms, and scientific video-campaign management. Uses externally linked video sources verified by SHA-256. Includes a synthetic demo, clean installer, automated tests, and MIT licensing. Optical tracks require user validation and are not direct chemical regression measurements.

## 6. Licencia y cita

MIT requires redistributions to retain the copyright and license notice. `CITATION.cff` adds a citation proposal for academic users but **does not make citation an additional contractual MIT requirement**. Consider a future DOI after the first validated release.
