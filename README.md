# Archxp

Aplicación de escritorio para Windows que analiza documentos y propone cómo renombrarlos y organizarlos en carpetas
según su contenido.

![Estado](https://img.shields.io/badge/estado-experimental-orange)
![Licencia](https://img.shields.io/badge/licencia-MIT-blue)
![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)
![Plataforma](https://img.shields.io/badge/plataforma-Windows-0078D6)

## Estado del proyecto

**Experimental.** Prototipo funcional sin pruebas automatizadas. La rama por defecto `Archxp-SpaCy` contiene la
versión actual (spaCy + embeddings); la rama `Archxp-NLTK` conserva la versión anterior basada solo en NLTK.

## Características

- Interfaz gráfica en PySide6 con tema claro u oscuro según la configuración de Windows.
- Análisis de una carpeta (opcionalmente recursivo) con filtros por extensión, tamaño y fecha de modificación.
- Lectura de PDF con PyMuPDF que separa encabezado, cuerpo y pie de página según la posición del texto.
- Extracción de entidades y conceptos con spaCy (`es_core_news_md`), validados con WordNet (NLTK) si está disponible.
- Embeddings con sentence-transformers (`all-MiniLM-L6-v2`) y agrupamiento de documentos similares con DBSCAN.
- Generación de títulos legibles y propuesta de carpeta destino; reglas de categorización y stopwords editables.
- «Memoria» de conceptos y correcciones del usuario en una base SQLite local (`archxp_core.db`).
- Modo simulación antes de mover archivos, gestión de colisiones de nombres, historial y deshacer.

## Stack

| Componente | Versión |
|---|---|
| Python | 3.12 o superior |
| PySide6 | 6.12.0 |
| PyMuPDF | 2.2 |
| spaCy / `es_core_news_md` | 3.8.18 / 3.8.0 |
| NLTK | 3.10.4 |
| sentence-transformers / transformers / torch | 6.3.0 / 5.24.1 / 2.15.0 |
| scikit-learn / numpy | 1.9.1 / 2.5.5 |
| SQLite | incluido en Python |

## Requisitos

- **Windows 10 u 11.** La interfaz importa `winreg` para leer el tema del sistema, por lo que no arranca en
  macOS ni en Linux.
- Python 3.12 o superior.
- Conexión a internet en la primera ejecución si los modelos no están en local.

## Instalación

```powershell
git clone https://github.com/mrln-trrs/archxp.git
cd archxp
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` instala también el modelo de spaCy `es_core_news_md` 3.8.0 desde su rueda oficial.

### Modelos (no se versionan)

Los modelos no están en el repositorio. Hay dos formas de obtenerlos:

1. **Descarga automática (por defecto).** Si no hay copia local, sentence-transformers descarga
   `all-MiniLM-L6-v2` desde Hugging Face la primera vez y lo guarda en su caché; spaCy usa el modelo instalado
   con `requirements.txt`.
2. **Copia local (sin conexión).** La aplicación busca primero en `assets/models/`, relativo al directorio desde el
   que se ejecuta:

   ```text
   assets/models/es_core_news_md/     modelo de spaCy
   assets/models/all-MiniLM-L6-v2/    modelo de sentence-transformers
   ```

   Para generarlos con el entorno ya instalado:

   ```powershell
   python -c "import spacy; spacy.load('es_core_news_md').to_disk('assets/models/es_core_news_md')"
   python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2').save('assets/models/all-MiniLM-L6-v2')"
   ```

WordNet es opcional. Sin él, todos los conceptos se aceptan como válidos. Para activarlo:

```powershell
python -c "import nltk; nltk.download('wordnet'); nltk.download('omw-1.4')"
```

## Uso

Desde la raíz del repositorio (las rutas de modelos y de la base de datos se resuelven desde el directorio actual):

```powershell
python archxp_gui.py
```

1. **Carpeta**: elegir la carpeta a organizar.
2. **Analizar**: configurar las opciones de análisis y procesar los documentos.
3. Revisar y corregir las propuestas de título y carpeta.
4. **Simular** para ver el resultado sin mover nada y luego **Ejecutar**.
5. El historial permite deshacer operaciones.

## Estructura del proyecto

```text
archxp_gui.py           Interfaz gráfica y punto de entrada
archxp_orchestrator.py  Pipeline por archivo: lectura → NLP → embeddings → título → persistencia
archxp_vision.py        Lectura de PDF por zonas (PyMuPDF)
archxp_semantics.py     Entidades y conceptos (spaCy + WordNet)
archxp_vectors.py       Embeddings y similitud (sentence-transformers)
archxp_cluster.py       Agrupamiento de documentos (DBSCAN)
archxp_constructor.py   Construcción de títulos
archxp_brain.py         Memoria de conceptos y aprendizaje por corrección
archxp_logic.py         Reglas de carpetas
archxp_fileops.py       Movimientos seguros, colisiones, historial y deshacer
archxp_schema.py        Esquema SQLite y configuración
archxp_types.py         Tipos de datos (UniversalDocument)
archxp_logger.py        Registro y consola de diagnóstico
```

## Limitaciones conocidas

- Solo Windows (`winreg` sin protección en `archxp_gui.py`).
- Las rutas de `assets/models/` y `archxp_core.db` dependen del directorio de trabajo (`os.getcwd()`), no de la
  ubicación del código.
- La lectura está pensada para PDF; otros formatos dependen de lo que PyMuPDF pueda abrir.
- torch desde PyPI en Linux instala la variante con CUDA; en ese caso conviene la rueda solo-CPU
  (ver comentario en `requirements.txt`).
- Las versiones de `requirements.txt` se resolvieron y verificaron sin torch y sin abrir la interfaz (Python 3.12 en Linux); el conjunto completo
  con torch no se ha probado en Windows.
- `archxp_vision.py` usa `import fitz`, que en PyMuPDF 2.2 sigue funcionando pero avisa de que está obsoleto;
  el reemplazo es `import pymupdf`.
- Sin pruebas automatizadas.

## Autor

Marlon Torres Espinoza ([@mrln-trrs](https://github.com/mrln-trrs)).

## Licencia

[MIT](LICENSE).
