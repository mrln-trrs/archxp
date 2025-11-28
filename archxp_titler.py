# -*- coding: utf-8 -*-
"""
MÓDULO DE TITULACIÓN (TITLER) - ARCHXP.AI (v1.0)
------------------------------------------------
Responsabilidad: Generar un nombre de archivo legible humano a partir
de datos abstractos (N-gramas).
Modos:
1. Heurístico (Estadístico): Reconstrucción por frecuencia y posición.
2. Neural (Generativo): Uso de modelo T5 cuantizado (Requiere onnxruntime).
"""

import re
import os

# Intento de cargar motor neuronal (Opcional)
try:
    from tokenizers import Tokenizer
    import onnxruntime as ort
    import numpy as np
    NEURAL_AVAILABLE = True
except ImportError:
    NEURAL_AVAILABLE = False

class TitleGenerator:
    def __init__(self, ai_mode='heuristic'):
        self.mode = ai_mode
        self.model_path = "models/flan-t5-small-quantized.onnx"
        self.tokenizer_path = "models/tokenizer.json"
        
        # Cache de sesión para el modelo ONNX
        self._ort_session = None
        self._tokenizer = None

    def _load_neural_resources(self):
        """Carga perezosa (Lazy Loading) del modelo solo si es necesario."""
        if not NEURAL_AVAILABLE: return False
        if not os.path.exists(self.model_path): return False # Modelo físico no existe
        
        if self._ort_session is None:
            try:
                self._tokenizer = Tokenizer.from_file(self.tokenizer_path)
                self._ort_session = ort.InferenceSession(self.model_path)
                print("[Titler] Motor Neuronal T5 cargado en CPU.")
            except Exception as e:
                print(f"[Titler] Fallo carga neuronal: {e}. Volviendo a Heurística.")
                return False
        return True

    def _heuristic_title(self, ngrams, structural_candidates):
        """
        Algoritmo Estadístico Mejorado (v2.0)
        Intenta reconstruir una frase coherente uniendo n-gramas.
        """
        # 1. Prioridad: Candidatos Estructurales (Visualmente destacados en el doc)
        for cand in structural_candidates:
            clean = re.sub(r'[^\w\s]', '', cand).strip()
            # Filtro: Longitud decente, no es solo números
            if 10 < len(clean) < 60 and not clean.replace(' ','').isdigit():
                return clean.title()

        # 2. Fallback: Construcción desde N-gramas (Semántica)
        if not ngrams: return "Documento_Procesado"

        # Buscar el N-grama "semilla" (el más largo y descriptivo)
        seed = ngrams[0] # Asumimos que vienen ordenados por importancia del Engine
        
        # Limpieza cosmética
        title = seed.title()
        
        # Reglas de legibilidad
        # Si termina en preposición, cortarla (ej: "Informe De Gestion De" -> "Informe De Gestion")
        title = re.sub(r'\s(De|La|El|En|Y|O)$', '', title)
        
        return title

    def _neural_title(self, ngrams):
        """
        Generación Generativa (Input: Keywords -> Output: Título).
        (Placeholder funcional para implementación futura de ONNX)
        """
        # Prompt simulado para el modelo
        input_text = "summarize: " + ", ".join(ngrams[:10])
        
        # AQUÍ IRÍA LA INFERENCIA ONNX REAL
        # Por ahora, retornamos None para que el sistema use fallback
        # hasta que el usuario descargue los modelos .onnx
        return None 

    def generate_title(self, ngrams, structural_candidates=[]):
        """Punto de entrada principal."""
        
        title = None
        
        # Intento Neuronal
        if self.mode == 'neural' and NEURAL_AVAILABLE:
            if self._load_neural_resources():
                title = self._neural_title(ngrams)

        # Fallback Heurístico (Si neural falla o está apagado)
        if not title:
            title = self._heuristic_title(ngrams, structural_candidates)
            
        # Sanitización final (Safety First)
        title = re.sub(r'[\\/*?:"<>|]', "", title).strip()
        title = " ".join(title.split()) # Quitar dobles espacios
        
        return title[:100] # Limite duro de longitud