# -*- coding: utf-8 -*-
"""
MÓDULO ORQUESTADOR DEL PIPELINE - ARCHXP.AI
-------------------------------------------
Este es el controlador central que une los nuevos módulos de procesamiento
en un único pipeline cohesivo. Reemplaza la lógica de ingesta monolítica
por un flujo de trabajo modular y semántico.

Flujo de Procesamiento por Archivo:
1. Lectura Visual (VisionaryReader) -> Extrae texto y topología.
2. Análisis Semántico (SemanticEngine) -> Extrae entidades y conceptos.
3. Vectorización (VectorMemory) -> Crea un embedding semántico.
4. Construcción de Título (TitleConstructor) -> Genera un título inteligente.
5. Persistencia (DatabaseManager) -> Guarda el documento enriquecido.
"""

import os
import json
import hashlib
import logging

from archxp_types import UniversalDocument
from archxp_vision import VisionaryReader, VisionaryReadError
from archxp_semantics import SemanticEngine
from archxp_vectors import VectorMemory
from archxp_constructor import TitleConstructor
from archxp_schema import DatabaseManager

logger = logging.getLogger('archxp.orchestrator')


class PipelineOrchestrator:
    """
    Orquesta la ejecución del pipeline de procesamiento de documentos,
    integrando todos los componentes de análisis y persistencia.
    """

    def __init__(self, db_path: str):
        """
        Inicializa todos los componentes necesarios para el pipeline.

        Args:
            db_path: Ruta a la base de datos de Archxp.
        """
        logger.info("Inicializando el PipelineOrchestrator...")
        self.db_manager = DatabaseManager(db_path)
        self.vision_reader = VisionaryReader()
        self.semantic_engine = SemanticEngine()
        self.vector_memory = VectorMemory()
        self.title_constructor = TitleConstructor()
        logger.info("Todos los componentes del pipeline han sido inicializados.")

    def _calculate_file_hash(self, filepath: str) -> str:
        """Calcula el hash SHA-256 de un archivo."""
        sha256 = hashlib.sha256()
        try:
            with open(filepath, 'rb') as f:
                while chunk := f.read(8192):
                    sha256.update(chunk)
            return sha256.hexdigest()
        except IOError as e:
            logger.error(f"No se pudo leer el archivo para calcular el hash: {filepath}. Error: {e}")
            return ""

    def _save_document(self, doc: UniversalDocument):
        """Guarda el UniversalDocument enriquecido en la base de datos."""
        conn = self.db_manager.get_connection()
        try:
            with conn:
                # 1. Insertar en library_files
                cursor = conn.execute(
                    "INSERT INTO library_files (file_hash, file_path, file_name, size_bytes, status) VALUES (?, ?, ?, ?, ?)",
                    (doc.file_hash, doc.file_path, os.path.basename(doc.file_path), os.path.getsize(doc.file_path), 'INDEXED')
                )
                file_id = cursor.lastrowid

                # 2. Preparar datos para knowledge_index
                smart_meta = {
                    'detected_concepts': doc.detected_concepts,
                    'detected_entities': doc.detected_entities
                }
                embedding_blob = json.dumps(doc.embedding_vector).encode('utf-8') if doc.embedding_vector else None
                topology_data = {
                    'visual_header': doc.visual_header,
                    'visual_body_preview': doc.visual_body[:500]
                }

                # 3. Insertar en knowledge_index
                conn.execute("""
                    INSERT INTO knowledge_index 
                    (file_id, smart_metadata, raw_text_fragment, inferred_title, embedding_blob, topology_data) 
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    file_id,
                    json.dumps(smart_meta),
                    doc.raw_text[:2000],
                    doc.inferred_title,
                    embedding_blob,
                    json.dumps(topology_data)
                ))
            logger.info(f"Documento '{doc.file_path}' guardado en la base de datos con ID: {file_id}")
        except Exception as e:
            logger.critical(f"Fallo crítico al guardar el documento '{doc.file_path}' en la DB: {e}", exc_info=True)
            raise

    def _calculate_confidence(self, doc: UniversalDocument) -> float:
        """
        Calcula un score de 0.0 a 1.0 basado en la riqueza de los metadatos extraídos.
        """
        score = 0.0

        # 1. Validación de Estructura Visual (20%)
        # Si hay un header visual limpio, sube la confianza.
        if doc.visual_header and len(doc.visual_header) > 10:
            score += 0.20

        # 2. Validación de Entidades (NER) (30%)
        # Si detectamos ORG o PER, es muy probable que sea un documento real.
        if doc.detected_entities.get('ORG') or doc.detected_entities.get('PER'):
            score += 0.30

        # 3. Validación de Conceptos Clave (30%)
        # Si hay más de 3 conceptos semánticos validados.
        if len(doc.detected_concepts) >= 3:
            score += 0.30
        elif len(doc.detected_concepts) > 0:
            score += 0.10

        # 4. Longitud del Título Inferido (20%)
        # Un título muy corto suele ser un error de extracción.
        if len(doc.inferred_title) > 5 and doc.inferred_title != "Documento Desconocido":
            score += 0.20

        return round(min(score, 1.0), 2)

    def process_file(self, filepath: str) -> bool:
        """
        Ejecuta el pipeline completo para un único archivo.

        Args:
            filepath: La ruta al archivo a procesar.

        Returns:
            True si el procesamiento fue exitoso, False en caso de error.
        """
        logger.info(f"--- Iniciando pipeline para: {filepath} ---")
        doc: UniversalDocument

        try:
            # Paso 0: Identificación y pre-validación
            file_hash = self._calculate_file_hash(filepath)
            if not file_hash: return False

            # Paso 1: Lectura Visual y Topológica
            doc = self.vision_reader.read_document(filepath)
            doc.file_hash = file_hash

            # Paso 2: Análisis Semántico (NER, Conceptos, Acción)
            doc = self.semantic_engine.process(doc)

            # Paso 3: Vectorización Semántica
            # Creamos un texto representativo para el embedding
            text_to_embed = f"{doc.visual_header}\n\n" + " ".join(doc.detected_concepts)
            doc.embedding_vector = self.vector_memory.vectorize(text_to_embed)

            # Paso 4: Construcción de Título
            doc.inferred_title = self.title_constructor.construct_title(doc)
            doc.confidence_score = self._calculate_confidence(doc)

            # Paso 5: Persistencia en la Base de Datos
            self._save_document(doc)

            logger.info(f"--- Pipeline completado exitosamente para: {filepath} ---")
            return True

        except VisionaryReadError as e:
            logger.error(f"Fallo en la etapa de LECTURA para '{filepath}': {e}")
        except ImportError as e: # Captura errores de modelos no instalados
            logger.critical(f"Fallo por dependencia faltante: {e}")
        except Exception as e:
            logger.error(f"Error inesperado durante el pipeline para '{filepath}': {e}", exc_info=True)
        
        return False