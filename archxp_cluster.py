# -*- coding: utf-8 -*-
"""
MÓDULO DE AGRUPAMIENTO (CLUSTERING) - ARCHXP.AI (v2.0 - Vectorial)
------------------------------------------------------------------
Responsabilidad: Analizar un conjunto de documentos pendientes y agruparlos
por similitud semántica usando sus embeddings vectoriales. Esto asegura
que documentos similares reciban la misma sugerencia de organización.

Reemplaza la lógica de MinHash/Jaccard.
"""

import json
import logging
from collections import defaultdict

import numpy as np
try:
    from sklearn.cluster import DBSCAN
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False

logger = logging.getLogger('archxp.cluster')

class DocumentClusterer:
    """
    Agrupa documentos utilizando sus embeddings y el algoritmo DBSCAN.
    """
    def __init__(self, db_manager, eps=0.3, min_samples=2):
        """
        Inicializa el clusterer.

        Args:
            db_manager: El gestor de la base de datos (actualmente no usado, pero mantenido por compatibilidad).
            eps (float): La distancia máxima entre dos muestras para que una se considere
                         en el vecindario de la otra. Parámetro clave de DBSCAN.
            min_samples (int): El número de muestras en un vecindario para que un punto
                               sea considerado como un punto central.
        """
        if not SKLEARN_AVAILABLE:
            raise ImportError("La librería 'scikit-learn' no está instalada. Por favor, instálala con: pip install scikit-learn")
        
        self.db = db_manager
        self.dbscan = DBSCAN(eps=eps, min_samples=min_samples, metric='cosine', algorithm='brute')
        logger.info(f"DocumentClusterer inicializado con DBSCAN (eps={eps}, min_samples={min_samples}, metric=cosine).")

    def generate_clustered_suggestions(self, pending_docs):
        """
        Proceso principal de clustering vectorial y generación de sugerencias consistentes.

        Args:
            pending_docs: Lista de diccionarios de la DB con al menos
                          {'id', 'inferred_title', 'embedding_blob'}.

        Returns:
            Un diccionario {doc_id: suggestion_dict} con sugerencias de organización.
        """
        if not pending_docs:
            return {}

        logger.info(f"Iniciando clustering vectorial para {len(pending_docs)} documentos.")

        docs_with_embeddings = []
        docs_without_embeddings = [] # Fallback para documentos sin vector

        for doc_row in pending_docs:
            doc = dict(doc_row) # Convertir sqlite3.Row a dict mutable
            try:
                # Deserializar el vector desde el blob
                if doc.get('embedding_blob'):
                    vector = np.array(json.loads(doc['embedding_blob']))
                    if vector.ndim == 1 and vector.size > 0:
                        docs_with_embeddings.append({'doc': doc, 'vector': vector})
                        continue
            except (json.JSONDecodeError, TypeError, ValueError) as e:
                logger.warning(f"No se pudo decodificar el embedding para doc ID {doc['id']}. Tratado como singleton. Error: {e}")
            
            # Si no hay embedding o falla la decodificación, va a la lista de fallback
            docs_without_embeddings.append(doc)

        if not docs_with_embeddings:
            logger.warning("No se encontraron documentos con embeddings válidos para clusterizar.")
            # Procesar solo los documentos sin embeddings como singletons
            final_suggestions = {}
            for doc in docs_without_embeddings:
                suggestion = {'title': doc.get('inferred_title', 'Sin Título'), 'category': 'Individual'}
                final_suggestions[doc['id']] = suggestion
            return final_suggestions

        # Preparar datos para DBSCAN
        embedding_matrix = np.array([item['vector'] for item in docs_with_embeddings])
        
        # Ejecutar clustering
        logger.debug(f"Ejecutando DBSCAN sobre una matriz de {embedding_matrix.shape}")
        cluster_labels = self.dbscan.fit_predict(embedding_matrix)

        # Agrupar documentos por clúster
        clusters = defaultdict(list)
        for i, label in enumerate(cluster_labels):
            clusters[label].append(docs_with_embeddings[i]['doc'])

        final_suggestions = {}
        logger.info(f"DBSCAN encontró {len(clusters) - (1 if -1 in clusters else 0)} clústeres y {len(clusters.get(-1, []))} outliers.")

        # Generar sugerencias para cada clúster
        for label, docs_in_cluster in clusters.items():
            if label == -1:
                # Estos son outliers (ruido) según DBSCAN, se tratan como singletons
                docs_without_embeddings.extend(docs_in_cluster)
                continue

            # Para un clúster válido, usar el primer documento como prototipo
            prototype = docs_in_cluster[0]
            # La sugerencia se basa en el título ya inferido del prototipo
            prototype_suggestion = {
                'title': prototype.get('inferred_title', f'Clúster de Documentos {label}'),
                'category': 'Agrupado Semánticamente' # Categoría genérica para clústeres
            }
            
            logger.debug(f"Clúster {label} ({len(docs_in_cluster)} docs) usará la sugerencia del prototipo ID {prototype['id']}: '{prototype_suggestion['title']}'")

            for doc in docs_in_cluster:
                final_suggestions[doc['id']] = prototype_suggestion

        # Generar sugerencias para todos los singletons (outliers + sin embedding)
        for doc in docs_without_embeddings:
            suggestion = {
                'title': doc.get('inferred_title', 'Documento Individual'),
                'category': 'Individual'
            }
            final_suggestions[doc['id']] = suggestion
            
        logger.info(f"Generadas {len(final_suggestions)} sugerencias en total.")
        return final_suggestions