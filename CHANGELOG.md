# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y el proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## [0.1.0] - 2026-11-26

Primera versión etiquetada (código del 10-dic-2025, rama `Archxp-SpaCy`).

### Añadido
- Interfaz PySide6 para analizar, renombrar y organizar documentos con simulación, historial y deshacer.
- Pipeline semántico: lectura de PDF (PyMuPDF), spaCy, WordNet opcional, embeddings con sentence-transformers,
  agrupamiento DBSCAN y memoria en SQLite.
- `requirements.txt` con versiones fijadas, `.gitignore`, README, LICENSE (MIT) y este CHANGELOG.
