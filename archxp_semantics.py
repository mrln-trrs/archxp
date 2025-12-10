# -*- coding: utf-8 -*-
"""
MÓDULO DE ANÁLISIS SEMÁNTICO - ARCHXP.AI
----------------------------------------
Este módulo es el núcleo de NLP del sistema. Utiliza SpaCy para realizar
un análisis lingüístico profundo de los documentos. Reemplaza a los
motores de análisis más simples basados en NLTK.

Responsabilidades:
- Extracción de Entidades Nombradas (NER).
- Extracción de conceptos clave (sintagmas nominales).
- Análisis de dependencias para encontrar la acción principal.
- (Opcional) Validación de conceptos con WordNet.
"""

import spacy
import os
import logging
from collections import defaultdict
from archxp_types import UniversalDocument

# --- Configuración de NLTK (Opcional) ---
# WordNet se usa para validar la "tangibilidad" de un concepto.
try:
    from nltk.corpus import wordnet
    NLTK_AVAILABLE = True
    # Descarga necesaria la primera vez:
    # import nltk
    # nltk.download('wordnet')
    # nltk.download('omw-1.4') # Open Multilingual Wordnet
except ImportError:
    NLTK_AVAILABLE = False

logger = logging.getLogger('archxp.semantics')

class SemanticEngine:
    """
    Orquesta el pipeline de NLP usando SpaCy para enriquecer un UniversalDocument.
    """
    _nlp = None
    _physical_entity_synset = None
    _action_synset = None

    def __init__(self):
        """
        Carga el modelo de SpaCy y prepara los synsets de WordNet si están disponibles.
        """
        if SemanticEngine._nlp is None:
            try:
                # Intenta cargar desde ruta relativa si empaquetas la app
                local_spacy_path = os.path.join(os.getcwd(), 'assets', 'models', 'es_core_news_md')

                if os.path.exists(local_spacy_path):
                    logger.info("Cargando SpaCy local...")
                    SemanticEngine._nlp = spacy.load(local_spacy_path)
                else:
                    logger.info("Cargando SpaCy de sistema/cache...")
                    SemanticEngine._nlp = spacy.load('es_core_news_md')
            except OSError:
                logger.critical("El modelo 'es_core_news_md' de SpaCy no está instalado.")
                raise ImportError("Por favor, instala el modelo ejecutando: python -m spacy download es_core_news_md")

        if NLTK_AVAILABLE and SemanticEngine._physical_entity_synset is None:
            logger.info("NLTK detectado. Preparando synsets de WordNet para validación de conceptos.")
            SemanticEngine._physical_entity_synset = wordnet.synset('physical_entity.n.01')
            SemanticEngine._action_synset = wordnet.synset('action.n.01')

    def _is_valid_concept(self, concept_text: str) -> bool:
        """
        Valida si un concepto es 'tangible' (una entidad física o una acción)
        usando WordNet. Si NLTK no está disponible, todos los conceptos son válidos.
        """
        if not NLTK_AVAILABLE or self._physical_entity_synset is None:
            return True

        # Busca los synsets del concepto en español
        synsets = wordnet.synsets(concept_text, lang='spa')
        if not synsets:
            return False # Si no está en WordNet, probablemente no es un concepto común.

        for syn in synsets:
            # Comprueba si es un subtipo de 'entidad física' o 'acción'
            if self._physical_entity_synset in syn.lowest_common_hypernyms(self._physical_entity_synset):
                return True
            if self._action_synset in syn.lowest_common_hypernyms(self._action_synset):
                return True
        
        logger.debug(f"Concepto '{concept_text}' descartado por ser demasiado abstracto.")
        return False

    def _find_main_action(self, text: str) -> list[str]:
        """
        Usa el parsing de dependencias para encontrar el sujeto y verbo principal
        de las primeras oraciones, devolviendo pares 'sujeto-verbo'.
        """
        if not text:
            return []
        
        actions = []
        # Analiza solo una porción del texto para eficiencia
        doc = self._nlp(text[:1000])
        
        for sent in doc.sents:
            root = sent.root
            if root.pos_ == 'VERB':
                subjects = [tok for tok in root.children if tok.dep_ == 'nsubj']
                if subjects:
                    # Lematiza para obtener la forma base (ej. 'presentaron' -> 'presentar')
                    action_phrase = f"{subjects[0].lemma_}-{root.lemma_}"
                    actions.append(action_phrase)
        return actions

    def process(self, doc: UniversalDocument) -> UniversalDocument:
        """
        Ejecuta el pipeline de NLP completo sobre el UniversalDocument.

        Args:
            doc: El objeto UniversalDocument con datos de texto.

        Returns:
            El mismo objeto UniversalDocument, enriquecido con datos semánticos.
        """
        logger.info(f"Iniciando análisis semántico para: {doc.file_path}")
        
        # 1. Procesar el texto completo con SpaCy
        spacy_doc = self._nlp(doc.raw_text)

        # 2. Extracción de Entidades (NER)
        entities = defaultdict(set)
        for ent in spacy_doc.ents:
            if ent.label_ in ['PER', 'ORG', 'LOC']:
                entities[ent.label_].add(ent.text.strip())
        # Convertir los sets a listas ordenadas
        doc.detected_entities = {label: sorted(list(texts)) for label, texts in entities.items()}
        logger.debug(f"Entidades detectadas: {doc.detected_entities}")

        # 3. Extracción de Conceptos (Sintagmas Nominales y Sustantivos)
        concepts = set()
        # Priorizar sintagmas nominales (ej. "informe de resultados")
        for chunk in spacy_doc.noun_chunks:
            # Limpiar y validar el concepto
            clean_chunk = chunk.text.lower().strip()
            if len(clean_chunk) > 3 and self._is_valid_concept(chunk.root.lemma_):
                concepts.add(clean_chunk)

        # 4. Análisis de Dependencia para encontrar la acción principal
        # Usar el encabezado si existe, si no, el inicio del cuerpo.
        text_for_action = doc.visual_header if doc.visual_header.strip() else doc.visual_body
        main_actions = self._find_main_action(text_for_action)
        for action in main_actions:
            concepts.add(action) # Añadir como concepto de alta prioridad
        logger.debug(f"Acciones principales detectadas: {main_actions}")

        # Asignar la lista final de conceptos, ordenada para consistencia
        doc.detected_concepts = sorted(list(concepts))
        logger.info(f"Análisis semántico completado. {len(doc.detected_concepts)} conceptos y {len(doc.detected_entities)} tipos de entidades encontrados.")

        return doc
