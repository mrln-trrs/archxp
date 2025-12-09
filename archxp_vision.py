# -*- coding: utf-8 -*-
"""
MÓDULO DE VISIÓN Y LECTURA TOPOLÓGICA - ARCHXP.AI
-------------------------------------------------
Este módulo reemplaza a los lectores de texto plano. Su objetivo es "ver"
el documento, extrayendo texto y clasificándolo según su posición visual
en la página (encabezado, cuerpo, pie de página).

Utiliza PyMuPDF (fitz) por su alto rendimiento y capacidad para extraer
bloques de texto con sus coordenadas.
"""

import fitz  # PyMuPDF
import logging
from archxp_types import UniversalDocument

logger = logging.getLogger('archxp.vision')

class VisionaryReadError(Exception):
    """Excepción personalizada para errores durante la lectura visual del documento."""
    pass

class VisionaryReader:
    """
    Analiza un documento (actualmente PDF) y extrae su contenido de forma
    estructurada basándose en la topología visual de la página.
    """

    def read_document(self, filepath: str) -> UniversalDocument:
        """
        Lee un archivo PDF, clasifica su texto en encabezado y cuerpo, y
        devuelve un objeto UniversalDocument parcialmente poblado.

        Args:
            filepath: La ruta al archivo a procesar.

        Returns:
            Una instancia de UniversalDocument con los campos de texto llenos.

        Raises:
            VisionaryReadError: Si el archivo está encriptado, corrupto o no se puede leer.
        """
        logger.debug(f"Iniciando lectura topológica de: {filepath}")
        doc = None
        try:
            doc = fitz.open(filepath)
            if doc.is_encrypted:
                raise VisionaryReadError(f"El archivo '{filepath}' está encriptado y no se puede procesar.")

            header_texts = []
            body_texts = []
            # Los pies de página se extraen pero no se usan en el DTO actual.
            # Podrían ser útiles en el futuro para eliminar numeración de páginas.
            footer_texts = []

            for page_num, page in enumerate(doc):
                page_height = page.rect.height
                header_limit = page_height * 0.15  # 15% superior de la página
                footer_start = page_height * 0.85  # 15% inferior de la página

                # Extraer bloques de texto con sus coordenadas (x0, y0, x1, y1)
                blocks = page.get_text("blocks")
                for block in blocks:
                    _x0, y0, _x1, y1, text, _block_no, _block_type = block
                    clean_text = text.strip() + "\n"

                    if y0 < header_limit:
                        header_texts.append(clean_text)
                    elif y1 > footer_start:
                        footer_texts.append(clean_text)
                    else:
                        body_texts.append(clean_text)

            # El texto crudo completo se obtiene de forma más fiable con get_text()
            full_raw_text = doc.get_text()

            # Se crea el DTO. El resto de campos serán poblados por el IngestionManager.
            # Se usan valores "vacíos" para los campos obligatorios que aún no se conocen.
            return UniversalDocument(
                file_path=filepath,
                file_hash="",  # Será calculado por el Ingestor
                processing_cycle=1,
                visual_header="".join(header_texts),
                visual_body="".join(body_texts),
                raw_text=full_raw_text,
                inferred_title="", # Será generado por el Titler
                confidence_score=0.0 # Será generado por el Titler
            )

        except Exception as e:
            logger.error(f"Fallo en la lectura visual de '{filepath}': {e}")
            raise VisionaryReadError(f"No se pudo procesar el archivo: {e}")
        finally:
            if doc:
                doc.close()