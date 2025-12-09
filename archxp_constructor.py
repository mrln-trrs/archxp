# -*- coding: utf-8 -*-
"""
MÓDULO CONSTRUCTOR DE TÍTULOS - ARCHXP.AI
-----------------------------------------
Este módulo implementa una estrategia de generación de títulos basada en
gramáticas generativas (Slot Filling), utilizando los datos semánticos
pre-procesados de un UniversalDocument.

Reemplaza las heurísticas basadas en regex por un enfoque más estructurado.
"""

import re
import os
import logging
from typing import List, Optional, Set
from archxp_types import UniversalDocument

logger = logging.getLogger('archxp.constructor')

class TitleConstructor:
    """
    Genera títulos descriptivos y estructurados llenando plantillas gramaticales
    con los conceptos y entidades extraídos del documento.
    """

    # Palabras clave para identificar 'Acciones' y 'Tipos de Documento'
    ACTION_WORDS: Set[str] = {
        'auditoría', 'análisis', 'implementación', 'evaluación', 'estrategia',
        'diseño', 'optimización', 'automatización', 'transformación', 'desarrollo',
        'integración', 'validación', 'revisión', 'propuesta', 'migración', 'informe'
    }

    DOC_TYPE_WORDS: Set[str] = {
        'manual', 'guía', 'informe', 'reporte', 'presentación', 'factura',
        'contrato', 'acuerdo', 'minuta', 'acta', 'propuesta', 'especificación',
        'tutorial', 'resumen', 'plan'
    }

    # Caracteres prohibidos en nombres de archivo de Windows
    FORBIDDEN_CHARS_REGEX = r'[<>:"/\\|?*]'

    def _find_first_match(self, concepts: List[str], keywords: Set[str]) -> Optional[str]:
        """Encuentra la primera coincidencia de una lista de conceptos en un set de palabras clave."""
        for concept in concepts:
            # Comprobar si alguna palabra del concepto está en las keywords
            for word in concept.lower().split():
                if word in keywords:
                    return concept
        return None

    def _try_strategy_A(self, doc: UniversalDocument) -> Optional[str]:
        """
        Estrategia A: {Acción} de {Concepto} para {Entidad}
        Ej: "Auditoría de Sistemas para Microsoft"
        """
        entities = doc.detected_entities.get('ORG', [])
        if not entities:
            return None

        concepts = doc.detected_concepts.copy()
        if len(concepts) < 2:
            return None

        # 1. Encontrar una Acción
        action = self._find_first_match(concepts, self.ACTION_WORDS)
        if not action:
            return None

        # 2. Encontrar un Concepto (que no sea la acción)
        # Damos prioridad a conceptos más largos y que no sean la acción misma.
        concepts.remove(action)
        concepts.sort(key=len, reverse=True)
        main_concept = next((c for c in concepts if c.lower() not in self.ACTION_WORDS), None)
        if not main_concept:
            return None

        # 3. Tomar la Entidad más relevante (la primera)
        main_entity = entities[0]

        logger.debug(f"Estrategia A aplicada: Acción='{action}', Concepto='{main_concept}', Entidad='{main_entity}'")
        return f"{action.title()} de {main_concept.title()} para {main_entity.title()}"

    def _try_strategy_B(self, doc: UniversalDocument) -> Optional[str]:
        """
        Estrategia B: {TipoDoc} - {Concepto}
        Ej: "Manual - Python Avanzado"
        """
        concepts = doc.detected_concepts.copy()
        if not concepts:
            return None

        # 1. Encontrar un Tipo de Documento
        doc_type = self._find_first_match(concepts, self.DOC_TYPE_WORDS)
        if not doc_type:
            return None

        # 2. Encontrar el Concepto principal (que no sea el tipo de doc)
        concepts.remove(doc_type)
        concepts.sort(key=len, reverse=True)
        main_concept = next((c for c in concepts if c.lower() not in self.DOC_TYPE_WORDS), None)
        if not main_concept:
            return None

        logger.debug(f"Estrategia B aplicada: TipoDoc='{doc_type}', Concepto='{main_concept}'")
        return f"{doc_type.title()} - {main_concept.title()}"

    def _try_strategy_C(self, doc: UniversalDocument) -> Optional[str]:
        """
        Estrategia C: {VisualHeader} (si es corto y limpio)
        """
        header = doc.visual_header.strip()
        # Un buen header-título es corto, no es una oración completa y tiene contenido.
        if 5 < len(header) < 100 and not header.endswith('.'):
            logger.debug(f"Estrategia C aplicada: Usando VisualHeader='{header}'")
            return header
        return None

    def _fallback_strategy(self, doc: UniversalDocument) -> str:
        """
        Estrategia de último recurso si ninguna otra funciona.
        Usa el concepto más relevante o el nombre del archivo.
        """
        if doc.detected_concepts:
            # Usar el concepto más largo como el más descriptivo
            best_concept = max(doc.detected_concepts, key=len)
            logger.debug(f"Estrategia Fallback aplicada: Usando el mejor concepto='{best_concept}'")
            return f"Documento sobre {best_concept.title()}"
        
        # Si no hay conceptos, usar el nombre del archivo sin extensión
        filename = os.path.basename(doc.file_path)
        title = os.path.splitext(filename)[0]
        logger.debug(f"Estrategia Fallback aplicada: Usando nombre de archivo='{title}'")
        return title

    def _finalize_title(self, title: str) -> str:
        """Limpia y formatea el título final."""
        final_title = title.title()
        final_title = re.sub(self.FORBIDDEN_CHARS_REGEX, '', final_title)
        final_title = re.sub(r'\s+', ' ', final_title).strip()
        return final_title

    def construct_title(self, doc: UniversalDocument) -> str:
        """Orquesta la generación del título probando varias estrategias en orden de prioridad."""
        logger.info(f"Iniciando construcción de título para: {doc.file_path}")

        for strategy in [self._try_strategy_A, self._try_strategy_B, self._try_strategy_C]:
            title = strategy(doc)
            if title:
                return self._finalize_title(title)

        # Estrategia de Fallback
        title = self._fallback_strategy(doc)
        return self._finalize_title(title)