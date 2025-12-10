# -*- coding: utf-8 -*-
"""
MÓDULO DE MEMORIA VECTORIAL - ARCHXP.AI
---------------------------------------
Este módulo se encarga de la vectorización de texto y la búsqueda de similitud.
Utiliza modelos de Transformers para generar embeddings de alta calidad,
reemplazando métodos de hashing como MinHash.

Responsabilidades:
- Convertir fragmentos de texto en vectores numéricos (embeddings).
- Encontrar los documentos más similares a un vector dado, consultando
  un índice y calculando la similitud coseno.
"""

import logging
import os
from typing import List, Dict, Any

import numpy as np

# --- Configuración de Librerías de Vectores ---
try:
    from sentence_transformers import SentenceTransformer
    from sklearn.metrics.pairwise import cosine_similarity
    LIBRARIES_AVAILABLE = True
except ImportError:
    LIBRARIES_AVAILABLE = False

logger = logging.getLogger('archxp.vectors')

# --- Constantes de Configuración ---
MODEL_NAME = 'all-MiniLM-L6-v2'
SIMILARITY_THRESHOLD = 0.65
TOP_K_RESULTS = 3


class VectorMemory:
    """
    Gestiona la creación de embeddings y la búsqueda de similitud vectorial.
    """
    _model = None

    def __init__(self):
        """
        Carga el modelo de SentenceTransformer. Lanza un error si las
        librerías necesarias no están instaladas.
        """
        if not LIBRARIES_AVAILABLE:
            raise ImportError(
                "Las librerías 'sentence-transformers' o 'scikit-learn' no están instaladas. "
                "Por favor, instálalas con: pip install sentence-transformers scikit-learn"
            )

        if VectorMemory._model is None:
            # 1. Definir ruta local
            local_model_path = os.path.join(os.getcwd(), 'assets', 'models', MODEL_NAME)

            try:
                if os.path.exists(local_model_path):
                    logger.info(f"Cargando modelo offline desde: {local_model_path}")
                    VectorMemory._model = SentenceTransformer(local_model_path)
                else:
                    logger.warning(f"Modelo local no encontrado en {local_model_path}. Intentando descargar...")
                    VectorMemory._model = SentenceTransformer(MODEL_NAME)

                    # Opcional: Guardar para la próxima
                    # VectorMemory._model.save(local_model_path)

                logger.info("Modelo de embeddings cargado exitosamente.")
            except Exception as e:
                logger.critical(f"Error fatal cargando modelo: {e}")
                raise

    def vectorize(self, text: str) -> List[float]:
        """
        Genera un vector de embedding para un texto dado.

        Args:
            text: El texto a vectorizar.

        Returns:
            Una lista de floats que representa el embedding del texto.
        """
        if not text:
            return []
        
        embedding = self._model.encode(text, convert_to_tensor=False)
        return embedding.tolist()

    def find_similar(self, vector: List[float], db_manager: Any) -> List[Dict]:
        """
        Encuentra documentos similares a un vector dado en la base de datos.

        Realiza una búsqueda por similitud coseno en memoria contra todos los
        vectores almacenados en la tabla 'knowledge_index'.

        Args:
            vector: El vector de embedding del documento de consulta.
            db_manager: El gestor de la base de datos. Se espera que tenga un
                        método `get_all_document_vectors()` que retorne una lista
                        de diccionarios con {'id', 'file_path', 'vector'}.

        Returns:
            Una lista de hasta 3 diccionarios, cada uno representando un documento
            similar con su ID, ruta y puntuación de similitud.
        """
        if not vector:
            logger.warning("Se intentó buscar similitud con un vector vacío.")
            return []

        all_docs = db_manager.get_all_document_vectors()
        if not all_docs:
            logger.info("No hay vectores en la base de datos para comparar.")
            return []

        db_vectors = np.array([doc['vector'] for doc in all_docs])
        query_vector = np.array(vector).reshape(1, -1)

        cosine_scores = cosine_similarity(query_vector, db_vectors)[0]

        similar_docs = []
        for i, score in enumerate(cosine_scores):
            if score > SIMILARITY_THRESHOLD:
                similar_docs.append({'id': all_docs[i]['id'], 'file_path': all_docs[i]['file_path'], 'similarity': float(score)})

        similar_docs.sort(key=lambda x: x['similarity'], reverse=True)

        return similar_docs[:TOP_K_RESULTS]