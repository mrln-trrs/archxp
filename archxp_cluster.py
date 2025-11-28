# -*- coding: utf-8 -*-
"""
MÓDULO DE AGRUPAMIENTO (CLUSTERING) - ARCHXP.AI
-----------------------------------------------
Responsabilidad: Analizar un conjunto de documentos pendientes y agruparlos
por similitud de contenido antes de la categorización final. Esto asegura
que documentos similares reciban la misma categoría y título.
"""

import json
import logging
from collections import defaultdict
from archxp_logic import FolderLogic

logger = logging.getLogger('archxp')

class DocumentClusterer:
    def __init__(self, db_manager, similarity_threshold=0.75):
        self.db = db_manager
        self.logic = FolderLogic(self.db)
        self.threshold = similarity_threshold

    def _calculate_jaccard(self, set1, set2):
        """Calcula la similitud de Jaccard entre dos MinHash."""
        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        return intersection / union if union > 0 else 0

    def generate_clustered_suggestions(self, pending_docs):
        """
        Proceso principal de clustering y generación de sugerencias consistentes.
        pending_docs: Lista de diccionarios de la DB (id, file_name, smart_metadata, minhash_signature).
        """
        if not pending_docs:
            return {}

        # Convertir sqlite3.Row a dicts para poder modificarlos.
        # Los objetos Row son inmutables y causan un TypeError si se intentan modificar.
        docs_list = [dict(doc) for doc in pending_docs]

        logger.info(f"Iniciando análisis global de {len(docs_list)} documentos para clustering.")
        
        # Convertir MinHash de JSON string a sets para comparación
        for doc in docs_list:
            try:
                doc['minhash_set'] = set(json.loads(doc['minhash_signature']))
            except (json.JSONDecodeError, TypeError):
                doc['minhash_set'] = set()

        # Lista para documentos que no forman clústeres (singletons)
        singletons = []
        # Set para llevar la cuenta de los IDs ya procesados en clústeres
        clustered_doc_ids = set()

        clusters = []
        processed_ids = set()

        # Algoritmo de clustering simple (agrupamiento secuencial)
        for i, doc1 in enumerate(docs_list):
            if doc1['id'] in processed_ids:
                continue
            
            current_cluster = [doc1]
            processed_ids.add(doc1['id'])

            for j in range(i + 1, len(docs_list)):
                doc2 = docs_list[j]
                if doc2['id'] in processed_ids:
                    continue
                
                similarity = self._calculate_jaccard(doc1['minhash_set'], doc2['minhash_set'])
                if similarity >= self.threshold:
                    current_cluster.append(doc2)
                    processed_ids.add(doc2['id'])
            
            if len(current_cluster) > 1:
                clusters.append(current_cluster)
                for doc in current_cluster:
                    clustered_doc_ids.add(doc['id'])

        # Identificar los singletons (documentos que no entraron en ningún clúster)
        all_doc_ids = {doc['id'] for doc in docs_list}
        singleton_ids = all_doc_ids - clustered_doc_ids
        singletons = [doc for doc in docs_list if doc['id'] in singleton_ids]

        # Generar sugerencias basadas en el prototipo de cada clúster
        final_suggestions = {}
        logger.info(f"Se encontraron {len(clusters)} clústeres y {len(singletons)} documentos únicos.")

        for cluster in clusters:
            # El primer documento del clúster actúa como "prototipo" o maestro.
            # Su sugerencia se aplicará a todos los miembros del clúster.
            prototype = cluster[0] 
            prototype_suggestion = self.logic.suggest_organization(prototype['file_name'], prototype['smart_metadata'])
            for doc in cluster:
                final_suggestions[doc['id']] = prototype_suggestion
        
        # Generar sugerencias para los documentos únicos
        for doc in singletons:
            final_suggestions[doc['id']] = self.logic.suggest_organization(doc['file_name'], doc['smart_metadata'])

        return final_suggestions