# -*- coding: utf-8 -*-
"""
MÓDULO DE DEFINICIONES DE TIPOS - ARCHXP.AI
-------------------------------------------
Este archivo centraliza las estructuras de datos (DTOs - Data Transfer Objects)
utilizadas en todo el sistema. El objetivo es tener un contrato de datos claro
y tipado entre los diferentes componentes, como el Ingestor, el Motor y el Cerebro.

Usar `dataclasses` asegura que estas estructuras sean ligeras y se centren
exclusivamente en contener datos, sin lógica de negocio.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional

@dataclass
class UniversalDocument:
    """
    Representa el estado completo de un documento después de ser procesado por
    los módulos de ingesta y análisis. Sirve como el principal DTO que fluye
    a través del pipeline de Archxp.
    """
    # --- Identificadores y Metadatos de Origen ---
    file_path: str
    """Ruta absoluta al archivo original en el sistema de archivos."""

    file_hash: str
    """Hash SHA-256 del contenido del archivo para una identificación única e inmutable."""

    processing_cycle: int
    """Contador que indica cuántas veces ha sido procesado este documento. Útil para estrategias de re-análisis."""

    # --- Contenido Extraído y Estructurado ---
    visual_header: str
    """Texto extraído de la región del encabezado visual del documento, si se detecta."""

    visual_body: str
    """Texto extraído del cuerpo principal del documento, excluyendo encabezados y pies de página."""

    raw_text: str
    """Contenido de texto completo y sin procesar extraído del archivo."""

    # --- Análisis Semántico y de Entidades ---
    detected_concepts: List[str] = field(default_factory=list)
    """Lista de N-gramas o conceptos clave validados semánticamente que representan el tema del documento."""

    detected_entities: Dict[str, List[str]] = field(default_factory=dict)
    """Diccionario de entidades nombradas (NER) detectadas.
    Ejemplo: {'ORG': ['Microsoft', 'OpenAI'], 'PER': ['Satya Nadella']}
    """

    # --- Representación para Búsqueda Avanzada ---
    embedding_vector: Optional[List[float]] = None
    """Vector de embedding numérico que representa el significado semántico del documento.
    Utilizado para búsqueda por similitud. Es opcional para no sobrecargar el sistema si no se usa.
    """

    # --- Salida del Proceso Cognitivo ---
    inferred_title: str
    """El título final sugerido por el sistema después de aplicar heurísticas y/o modelos de IA."""

    confidence_score: float
    """Puntuación de confianza (0.0 a 1.0) sobre la calidad y certeza del título inferido."""