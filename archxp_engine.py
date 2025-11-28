# -*- coding: utf-8 -*-
"""
MÓDULO DE MOTOR DE ANÁLISIS - ARCHXP.AI (v1.7 - DIVERSITY ENGINE)
-----------------------------------------------------------------
Mejoras Críticas:
- Algoritmo de "Diversidad de N-gramas": Elimina frases superpuestas.
- Escaneo disperso: Busca representantes de todo el documento, no solo del inicio.
- Eliminación de redundancia para mejorar la calidad del Inspector.
"""

import hashlib
import re
import json
from collections import Counter

class AdaptiveEngine:
    def __init__(self, custom_stopwords_list=None):
        self.num_hashes = 100 
        self.max_hash = (1 << 32) - 1
        self.rx_date = re.compile(r'(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})|(\b(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)[a-z]*\s+\d{1,2})', re.IGNORECASE)
        self.rx_email = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
        
        # Stopwords dinámicas
        self.stopwords = set(w.strip().lower() for w in (custom_stopwords_list or []))

    def _clean_text(self, text):
        if not text: return ""
        # Eliminar puntuación estricta pero dejar espacios
        text = re.sub(r'[^\w\s]', ' ', text)
        return ' '.join(text.lower().split())

    def _is_valid_ngram(self, words_tuple):
        """Filtro de calidad gramatical básica."""
        if not words_tuple: return False
        # No empezar ni terminar con stopword
        if words_tuple[0] in self.stopwords or words_tuple[-1] in self.stopwords:
            return False
        # No contener números aislados
        if any(w.isdigit() for w in words_tuple): return False
        # Al menos una palabra larga (>3 letras)
        if all(len(w) < 4 for w in words_tuple): return False
        return True

    def _extract_diverse_ngrams(self, words, n_sizes=[3,4,5], top_n=50):
        """
        Algoritmo de Selección Diversa.
        Evita que 'diseño de sistema' y 'de sistema software' aparezcan juntos.
        Ahora con tamaños de N-grama y cantidad de resultados configurables.
        """
        candidates = []
        
        # 1. Generación Masiva (configurable, ej: [5] o [3])
        for n in n_sizes:
            if len(words) < n: continue
            for i in range(len(words) - n + 1):
                ngram = tuple(words[i:i+n])
                if self._is_valid_ngram(ngram):
                    candidates.append(ngram)
        
        # 2. Conteo de Frecuencia
        counts = Counter(candidates)
        
        # 3. Ranking Inicial
        # Ordenamos por: Frecuencia (desc) y Longitud (desc) -> Preferimos frases largas y comunes
        ranked = sorted(counts.items(), key=lambda x: (x[1], len(x[0])), reverse=True)
        
        # 4. Filtrado por Superposición (Diversity Filter)
        final_selection = []
        selected_sets = [] # Guardamos sets de palabras para comparar
        
        for ngram_tuple, freq in ranked:
            if len(final_selection) >= top_n: break
            
            current_set = set(ngram_tuple)
            is_redundant = False
            
            # Comprobar contra los ya seleccionados
            for existing_set in selected_sets:
                # Coeficiente de Jaccard (Intersección sobre Unión)
                intersection = len(current_set.intersection(existing_set))
                union = len(current_set.union(existing_set))
                overlap = intersection / union if union > 0 else 0
                
                # Si comparten más del 30% de palabras, es redundante
                if overlap > 0.3:
                    is_redundant = True
                    break
            
            if not is_redundant:
                final_selection.append(" ".join(ngram_tuple))
                selected_sets.append(current_set)
                
        return final_selection

    def _compute_minhash(self, text_list):
        signature = []
        hashes = []
        for t in text_list:
            hashes.append(int(hashlib.md5(t.encode('utf-8')).hexdigest(), 16) % self.max_hash)
        
        sorted_hashes = sorted(hashes)
        signature = sorted_hashes[:self.num_hashes]
        while len(signature) < self.num_hashes: signature.append(self.max_hash)
        return signature

    def _extract_structural_candidates(self, raw_text):
        """
        Extrae posibles títulos del contenido del documento.
        Heurística: las primeras líneas no vacías y cortas son buenos candidatos.
        """
        candidates = []
        lines = [line.strip() for line in raw_text.split('\n') if line.strip()]
        for line in lines[:5]: # Analizar las primeras 5 líneas no vacías
            if 5 < len(line) < 100: # Longitud razonable para un título
                candidates.append(line)
        return candidates

    def extract_rich_metadata(self, raw_text):
        # Escaneo limitado para metadatos puntuales (Header/Footer)
        sample = raw_text[:5000] + "\n" + raw_text[-2000:]
        meta = {
            "dates": list(set([x[0] for x in self.rx_date.findall(sample) if x[0]])),
            "emails": list(set(self.rx_email.findall(sample))),
            "years": list(set(re.findall(r'\b(20[0-2][0-9])\b', sample)))
        }
        return meta

    def analyze_document(self, raw_text, filename=""):
        clean = self._clean_text(raw_text)
        words = clean.split()
        
        # Estrategia de granularidad
        # REGLA: Documentos cortos (<200 palabras) usan trigramas, el resto pentagramas como base.
        if len(words) < 200:
            k = 3
            n_sizes = [3]
            top_n_count = 50 # Rango 25-50, tomamos el máximo
            profile = "SNIPPET"
        else:
            k = 5
            n_sizes = [5, 4, 3] # Prioridad a pentagramas, pero permite más cortos si son diversos
            top_n_count = 150 # Rango 50-150, tomamos el máximo para más riqueza
            profile = "DOCUMENT"
        
        # 1. Extracción Diversa (El cambio clave)
        top_ngrams = self._extract_diverse_ngrams(words, n_sizes=n_sizes, top_n=top_n_count)
        
        # 2. MinHash basado en los n-gramas de alta calidad
        signature = self._compute_minhash(top_ngrams)
        
        # 3. Datos Ricos
        rich = self.extract_rich_metadata(raw_text)
        
        # 4. Candidatos Estructurales para Título (NUEVO)
        structural_cands = self._extract_structural_candidates(raw_text)

        # 4. Header Visual
        lines = [l.strip() for l in raw_text.split('\n') if len(l.strip()) > 5]
        header = "\n".join(lines[:8])
        
        # 5. Confianza
        conf = 20 # Base
        if len(top_ngrams) > 10: conf += 40
        if rich['years'] or rich['emails']: conf += 20
        if len(header) > 50: conf += 20
        conf = min(100, conf)

        smart_meta = {
            "identity": { 
                "processing_profile": profile, 
                "word_count": len(words), 
                "confidence_score": conf, 
                "language": "es" 
            },
            "fingerprint": { 
                "shingle_size": k, 
                "shingle_samples": top_ngrams[:15] # Muestra para el humano
            },
            "context_learning": { 
                "header_extract": header, 
                "rich_data": rich, 
                "top_50_ngrams": top_ngrams, # Lista completa para lógica
                "structural_candidates": structural_cands # NUEVO: Para el Titler
            }
        }
        
        return { 
            "shingle_k": k, 
            "minhash_signature": json.dumps(signature), 
            "smart_metadata": smart_meta 
        }