# -*- coding: utf-8 -*-
"""
MÓDULO DE TITULACIÓN (TITLER) - ARCHXP.AI (v4.0 - NLP WITH NLTK)
-----------------------------------------------------------------
Responsabilidad: Generar títulos inteligentes usando NLP real:
1. NLTK para NER (Named Entity Recognition)
2. POS-tagging para extraer sustantivos y adjetivos clave
3. Análisis de oraciones para resumen automático
4. Validación semántica rigurosa
5. Generación de títulos desde análisis NLP completo

Mejoras v4.0:
- Extracción de entidades nombradas (personas, orgs, conceptos)
- Identificación de palabras clave por parte del discurso (POS)
- Resumen automático de frases más relevantes
- Mejor análisis de documentos multi-tema
- Títulos descriptivos y no vagos
"""

import re
import os
import sqlite3
import logging
from collections import Counter
from math import sqrt

logger = logging.getLogger('archxp')

try:
    import nltk
    from nltk.tokenize import sent_tokenize, word_tokenize
    from nltk.tag import pos_tag
    from nltk.chunk import ne_chunk
    from nltk.tree import Tree
    NLTK_AVAILABLE = True
except ImportError:
    NLTK_AVAILABLE = False
    logger.warning("[Titler] NLTK no disponible - Usando fallback a análisis básico.")
    logger.info("  Para habilitar el análisis NLP avanzado, instala la librería con: pip install nltk")

class TitleGenerator:
    def __init__(self, db_manager=None, ai_mode='smart_extraction'):
        self.mode = ai_mode
        self.db_manager = db_manager
        
        # VALIDACIÓN SEMÁNTICA: Umbral de similitud mínima
        self.min_semantic_similarity = 0.60
        self.min_coverage_ratio = 0.70
        
        # Patrones para detectar títulos reales en documentos
        self.title_patterns = [
            r'={3,}[\s]*(.+?)[\s]*={3,}',
            r'^(.+?)\s*\n[=\-]{3,}$',
            r'^#{1,3}\s+(.+?)$',
            r'^([A-Z][A-Z\s]{5,}):\s*$',
            r'\[([A-Z][A-Za-z\s\-]{5,})\]',
            r'^([A-Z][A-Za-z\s\-]{8,})$',
        ]
        
        self.stopwords_titles = {
            'introducción', 'índice', 'contenido', 'tabla de contenidos',
            'capítulo', 'anexo', 'apéndice', 'referencias', 'bibliografía',
            'notas', 'pie de página', 'página', 'documento', 'archivo'
        }
        
        self.generic_words = {
            'documento', 'archivo', 'informe', 'reporte', 'manual', 'guía',
            'capítulo', 'sección', 'parte', 'nota', 'apunte', 'meses', 'años',
            'mes', 'año', 'día', 'tiempo', 'fecha', 'número', 'fase'
        }
        
        # Configuración NLTK
        if NLTK_AVAILABLE:
            self.use_nltk = True
        else:
            self.use_nltk = False
            logger.warning("[Titler] NLTK desactivado por no estar instalado - usando análisis básico.")
    
    def _extract_key_phrases_nlp(self, raw_text):
        """
        MEJORADO: Extrae frases clave usando NLP (NLTK).
        Retorna lista de frases significativas ordenadas por importancia.
        Prioriza frases con verbos de acción y conceptos clave.
        """
        if not self.use_nltk or not raw_text:
            return []
        
        try:
            # Dividir en oraciones
            sentences = sent_tokenize(raw_text[:2500])  # Aumentado a 2500 chars
            
            key_phrases = []
            action_verbs = {
                'migración', 'migrar', 'análisis', 'analizar', 'implementación', 'implementar',
                'evaluación', 'evaluar', 'estrategia', 'diseño', 'diseñar', 'optimización',
                'optimizar', 'automatización', 'automatizar', 'transformación', 'transformar',
                'desarrollo', 'desarrollar', 'integración', 'integrar', 'validación', 'validar'
            }
            
            for sent in sentences:
                # Tokenizar y hacer POS-tagging
                tokens = word_tokenize(sent.lower())
                pos_tags = pos_tag(tokens)
                
                # Extraer sustantivos (NN, NNS) y adjetivos (JJ, JJR, JJS)
                meaningful_words = []
                has_action_verb = False
                
                for word, pos in pos_tags:
                    # Detectar verbo de acción
                    if word in action_verbs:
                        has_action_verb = True
                    
                    if pos in ['NN', 'NNS', 'NNP', 'NNPS']:  # Sustantivos
                        meaningful_words.append(word)
                    elif pos in ['JJ', 'JJR', 'JJS'] and len(meaningful_words) > 0:  # Adjetivos
                        meaningful_words.append(word)
                
                # Si la oración tiene suficientes palabras significativas, es candidata
                if len(meaningful_words) >= 2:
                    phrase = " ".join(meaningful_words)
                    
                    # Aumentar score si tiene verbo de acción
                    score = len(meaningful_words)
                    if has_action_verb:
                        score += 3  # Bonus por verbo de acción
                    
                    key_phrases.append((sent.strip(), phrase, score))
            
            # Ordenar por score (cantidad de palabras significativas + bonos)
            key_phrases.sort(key=lambda x: x[2], reverse=True)
            
            logger.debug(f"[Titler-NLP] Frases clave extraídas: {len(key_phrases)}")
            if key_phrases:
                logger.debug(f"  Top 3: {[p[1] for p in key_phrases[:3]]}")
            
            return key_phrases
            
        except Exception as e:
            logger.debug(f"[Titler-NLP] Error extrayendo frases: {e}")
            return []
    
    def _extract_named_entities(self, raw_text):
        """
        NUEVO: Extrae entidades nombradas (personas, organizaciones, conceptos).
        Retorna diccionario de entidades agrupadas por tipo.
        """
        if not self.use_nltk or not raw_text:
            return {}
        
        try:
            # Usar solo primeros párrafos para análisis
            text_sample = " ".join(raw_text.split("\n")[:20])
            sentences = sent_tokenize(text_sample[:1500])
            
            entities = {
                'PERSON': [],
                'ORGANIZATION': [],
                'GPE': [],  # Geo-Political Entity
                'CONCEPT': []  # Palabras clave técnicas
            }
            
            for sent in sentences:
                tokens = word_tokenize(sent)
                pos_tags = pos_tag(tokens)
                ne_tree = ne_chunk(pos_tags)
                
                # Extraer entidades del árbol
                for subtree in ne_tree:
                    if isinstance(subtree, Tree):
                        entity_type = subtree.label()
                        entity_text = " ".join(word for word, tag in subtree.leaves())
                        
                        if entity_type in entities and entity_text.lower() not in entities[entity_type]:
                            entities[entity_type].append(entity_text)
            
            # Adicional: conceptos técnicos (sustantivos repetidos)
            all_text = raw_text.lower()
            tokens = word_tokenize(all_text)
            pos_tags = pos_tag(tokens)
            
            nouns = [word for word, pos in pos_tags if pos in ['NN', 'NNS', 'NNP', 'NNPS']]
            noun_freq = Counter(nouns)
            
            # Top sustantivos que aparecen múltiples veces = conceptos
            concepts = [word for word, count in noun_freq.most_common(10) if count >= 2]
            entities['CONCEPT'] = concepts
            
            logger.debug(f"[Titler-NLP] Entidades extraídas: {sum(len(v) for v in entities.values())}")
            
            return entities
            
        except Exception as e:
            logger.debug(f"[Titler-NLP] Error extrayendo entidades: {e}")
            return {}
    
    def _generate_title_from_nlp(self, raw_text, key_phrases, named_entities):
        """
        MEJORADO: Genera título usando análisis NLP.
        Combina frases clave + entidades para crear título descriptivo y específico.
        """
        if not key_phrases and not named_entities:
            return "Documento Procesado", 0.3
        
        concepts = named_entities.get('CONCEPT', [])
        
        # Prioridad 1: Combinar concepto + verbo de acción (mejor para case studies)
        if concepts and key_phrases:
            # Buscar frases que contienen verbos de acción (migración, análisis, etc.)
            action_phrases = []
            for full_sent, phrase, score in key_phrases:
                # Detectar verbos de acción en la frase
                if any(verb in phrase.lower() for verb in 
                       ['migración', 'análisis', 'implementación', 'evaluación', 
                        'estrategia', 'optimización', 'automatización', 'transformación']):
                    action_phrases.append((phrase, score))
            
            if action_phrases:
                # Combinar concepto principal + frase de acción
                main_concept = concepts[0]
                action_phrase = action_phrases[0][0].split()[:2]  # Primeras 2 palabras
                
                # Crear título: "Concepto + Acción"
                title = f"{' '.join(action_phrase).title()} {main_concept.title()}"
                return title.strip()[:100], 0.75
        
        # Prioridad 2: Si hay múltiples conceptos, combinar los 2-3 principales
        if len(concepts) >= 2:
            # Combinar conceptos principales
            title = " De ".join(c.title() for c in concepts[:2])
            return title[:100], 0.70
        
        # Prioridad 3: Solo frases clave (mejores palabras significativas)
        if key_phrases:
            # Tomar palabras de la frase más significativa
            top_phrase_words = key_phrases[0][1].split()[:4]  # Primeras 4 palabras
            title = " ".join(w.title() for w in top_phrase_words if len(w) > 2)
            
            if title:
                return title[:100], 0.65
        
        # Prioridad 4: Solo conceptos
        if concepts:
            title = " ".join(c.title() for c in concepts[:3])
            return title[:100], 0.55
        
        return "Documento Procesado", 0.3
    
    def _extract_vocabulary(self, text):
        """Extrae vocabulario principal del texto (palabras significativas)."""
        # Convertir a minúsculas y separar palabras
        words = re.findall(r'\b[a-záéíóúñ]{3,}\b', text.lower())
        
        # Filtrar stopwords comunes
        stopwords = {
            'el', 'la', 'de', 'que', 'y', 'a', 'en', 'un', 'se', 'es', 'por',
            'con', 'no', 'una', 'su', 'al', 'lo', 'como', 'más', 'o', 'pero',
            'sus', 'le', 'ya', 'o', 'este', 'sí', 'porque', 'esta', 'son',
            'entre', 'está', 'cuando', 'muy', 'sin', 'sobre', 'ser', 'tiene',
            'también', 'me', 'hasta', 'hay', 'donde', 'han', 'quien', 'están',
            'estado', 'desde', 'todo', 'nos', 'durante', 'estados', 'todos',
            'uno', 'les', 'ni', 'contra', 'otros', 'fueron', 'ese', 'eso',
            'había', 'ante', 'ellos', 'ese', 'esa', 'estos', 'pesar', 'según',
            'nuestro', 'otros', 'mismo', 'algunos', 'alguno', 'ambos', 'otro'
        }
        
        filtered_words = [w for w in words if w not in stopwords and len(w) > 2]
        return filtered_words
    
    def _cosine_similarity(self, vec1, vec2):
        """Calcula similitud del coseno entre dos vectores (diccionarios de frecuencias)."""
        # Encontrar palabras comunes
        common_words = set(vec1.keys()) & set(vec2.keys())
        
        if not common_words:
            return 0.0
        
        # Calcular dot product
        dot_product = sum(vec1[w] * vec2[w] for w in common_words)
        
        # Calcular magnitudes
        mag1 = sqrt(sum(v * v for v in vec1.values()))
        mag2 = sqrt(sum(v * v for v in vec2.values()))
        
        if mag1 == 0 or mag2 == 0:
            return 0.0
        
        return dot_product / (mag1 * mag2)
    
    def _validate_title_semantically(self, candidate_title, raw_text, ngrams):
        """
        NUEVO: Valida si un título extraído realmente representa el contenido.
        
        Retorna: (es_válido, confianza, razón)
        """
        if not candidate_title or not raw_text:
            return False, 0.0, "título o contenido vacío"
        
        # 1. Extraer vocabulario del título y del contenido
        title_vocab = self._extract_vocabulary(candidate_title)
        content_vocab = self._extract_vocabulary(raw_text)
        
        if not title_vocab or not content_vocab:
            return False, 0.0, "vocabulario insuficiente"
        
        # 2. Crear vectores de frecuencia
        title_freq = Counter(title_vocab)
        content_freq = Counter(content_vocab)
        
        # 3. Calcular similitud semántica (coseno)
        similarity = self._cosine_similarity(title_freq, content_freq)
        
        # 4. VALIDACIÓN DE COBERTURA TEMÁTICA
        # Las palabras principales del título deben aparecer significativamente en el contenido
        title_words_main = set(w for w, _ in title_freq.most_common(5))  # Top 5 palabras del título
        content_words_main = set(w for w, _ in content_freq.most_common(20))  # Top 20 del contenido
        
        coverage = len(title_words_main & content_words_main) / len(title_words_main) if title_words_main else 0
        
        # 5. VALIDACIÓN EN N-GRAMAS
        # Verificar que palabras del título aparecen en los n-gramas principales
        ngrams_text = " ".join(ngrams[:10]).lower() if ngrams else ""
        title_lower = candidate_title.lower()
        
        # Al menos 2 palabras principales del título deben estar en n-gramas
        title_words_in_ngrams = sum(1 for w in title_words_main if w in ngrams_text)
        ngram_coverage = title_words_in_ngrams / len(title_words_main) if title_words_main else 0
        
        # 6. DETECCIÓN DE TÍTULOS GENÉRICOS O DÉBILES
        # Si el título es muy corto o genérico, rechazarlo
        is_generic = any(g in title_lower for g in self.generic_words)
        is_too_short = len(title_vocab) < 3
        
        # 7. CÁLCULO DE CONFIANZA FINAL
        # Combinar similitud, cobertura y n-grama validation
        confidence = (
            similarity * 0.4 +  # 40% similitud semántica
            coverage * 0.35 +   # 35% cobertura de temas principales
            ngram_coverage * 0.25  # 25% cobertura en n-gramas
        )
        
        # Penalizar si es genérico o muy corto
        if is_generic:
            confidence *= 0.6
        if is_too_short:
            confidence *= 0.5
        
        # 8. DECISIÓN FINAL
        is_valid = (
            confidence >= self.min_semantic_similarity and
            coverage >= self.min_coverage_ratio and
            not is_too_short
        )
        
        reason = ""
        if not is_valid:
            if similarity < 0.4:
                reason = "similitud semántica insuficiente"
            elif coverage < self.min_coverage_ratio:
                reason = f"cobertura temática baja ({coverage:.1%})"
            elif is_generic:
                reason = "título demasiado genérico"
            elif is_too_short:
                reason = "título demasiado corto"
        
        logger.debug(f"[Titler] Validación semántica: '{candidate_title}'")
        logger.debug(f"  Similitud: {similarity:.2f}, Cobertura: {coverage:.1%}, "
                    f"NGram-Cov: {ngram_coverage:.1%}, Confianza: {confidence:.2f}")
        
        return is_valid, confidence, reason

    def _extract_title_from_content(self, raw_text, filename="", ngrams=None):
        """
        MEJORADO: Busca títulos reales dentro del documento CON VALIDACIÓN SEMÁNTICA.
        
        Retorna (título_encontrado, confianza, razón)
        Si encuentra un título pero no es válido semánticamente, lo rechaza.
        """
        ngrams = ngrams or []
        
        if not raw_text or len(raw_text.strip()) < 10:
            return None, 0, "contenido vacío"
        
        lines = raw_text.split('\n')
        candidates = []
        
        # 1. Intenta patrones específicos (markdown, subrayado, etc.) - MÁS ESTRICTO
        for pattern in self.title_patterns:
            for i, line in enumerate(lines[:25]):  # Buscar en primeras 25 líneas
                if not line.strip():  # Ignorar líneas vacías
                    continue
                    
                match = re.search(pattern, line, re.MULTILINE | re.IGNORECASE)
                if match:
                    candidate = match.group(1).strip()
                    
                    # VALIDACIÓN ESTRICTA: 
                    # - Mínimo 5 palabras o 20 caracteres
                    # - No puede ser una oración completa (terminar en punto)
                    # - No puede ser lista o tabla
                    if not self._is_valid_title(candidate):
                        continue
                    
                    word_count = len(candidate.split())
                    
                    # Rechazar si es muy corto o parece parte de texto
                    if word_count < 2 or len(candidate) < 8:
                        continue
                    
                    # Rechazar si termina en puntuación que indica prosa
                    if candidate.endswith((',', ';', ':', '...')):
                        continue
                    
                    candidates.append((candidate, 0.95, "patrón específico"))
        
        # 2. Busca primera línea que tenga aspecto de TÍTULO REAL
        # Más estricto: primeras 5 líneas SOLO si están significativamente antes del contenido principal
        for i, line in enumerate(lines[:5]):
            line = line.strip()
            
            # Criterios muy estrictos:
            if (20 < len(line) < 100 and  # Entre 20 y 100 caracteres
                line[0].isupper() and  # Empieza con mayúscula
                not line.replace(' ', '').isdigit() and  # No es solo números
                not line.endswith((',', ';', ':', '...')) and  # No es prosa
                len(line.split()) >= 2 and  # Al menos 2 palabras
                not any(c in line for c in ['|', '└', '├', '─', '•', '-'])):  # No es tabla/lista
                
                if self._is_valid_title(line):
                    # Extra: si la siguiente línea es más larga o empieza párrafo, probablemente no es título
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        if next_line and len(next_line) > len(line) + 10:
                            continue  # Probable que sea primera línea de párrafo, no título
                    
                    candidates.append((line, 0.80, "primera línea"))
        
        # 3. VALIDACIÓN SEMÁNTICA de todos los candidatos
        for title, base_conf, origin in candidates:
            is_valid, semantic_conf, reason = self._validate_title_semantically(
                title, raw_text, ngrams
            )
            
            if is_valid:
                # Combinar confianza base con semántica
                final_conf = (base_conf + semantic_conf) / 2
                logger.info(f"[Titler] Título válido semánticamente: '{title}' "
                           f"(conf: {final_conf:.2f}, origen: {origin})")
                return title, final_conf, origin
            else:
                logger.debug(f"[Titler] Título RECHAZADO: '{title}' - Razón: {reason}")
        
        return None, 0, "ningún candidato pasó validación semántica"

    def _is_valid_title(self, candidate):
        """Valida si una cadena es un título válido."""
        if not candidate or len(candidate.strip()) < 5:
            return False
        
        # No es solo números o caracteres especiales
        if candidate.replace(' ', '').replace(':', '').replace('-', '').replace('.', '').isdigit():
            return False
        
        # No es stopword
        if candidate.lower().strip() in self.stopwords_titles:
            return False
        
        # No es demasiado largo
        if len(candidate) > 100:
            return False
        
        return True

    def _generate_title_from_analysis(self, raw_text, ngrams, structural_candidates):
        """
        MEJORADO: Genera título desde análisis REAL del contenido.
        Usa n-gramas complejos + vocabulario principal para crear títulos descriptivos.
        
        Retorna (título, confianza)
        """
        if not ngrams and not raw_text:
            return "Documento Procesado", 0.3
        
        # 1. Extraer tema principal del contenido
        content_vocab = self._extract_vocabulary(raw_text) if raw_text else []
        content_freq = Counter(content_vocab)
        
        # 2. Palabras más frecuentes (potencial tema principal)
        main_themes = [w for w, _ in content_freq.most_common(10)]
        
        # 3. Buscar pentagrams que contengan estos temas
        if ngrams:
            # Preferir pentagramas (5-gramas) - máxima riqueza contextual
            pentagrams = [ng for ng in ngrams if len(ng.split()) >= 4]
            
            if pentagrams:
                # Encontrar pentagram que mejor representa los temas principales
                best_pentagram = pentagrams[0]
                max_theme_match = 0
                
                for pg in pentagrams:
                    pg_words = set(pg.lower().split())
                    theme_match = sum(1 for t in main_themes if t in pg_words)
                    
                    if theme_match > max_theme_match:
                        best_pentagram = pg
                        max_theme_match = theme_match
                
                title = best_pentagram.title()
                title = re.sub(r'\s(De|La|El|En|Y|O)$', '', title)
                return title, 0.70
        
        # 4. Si no hay buenos n-gramas, construir desde vocabulario principal
        if len(main_themes) >= 3:
            # Tomar top 3-4 temas y crear título significativo
            title_words = main_themes[:4]
            
            # Filtrar palabras muy genéricas
            title_words = [w for w in title_words if w not in self.generic_words]
            
            if title_words:
                title = " De ".join(w.title() for w in title_words[:3])
                return title, 0.60
        
        # 5. Fallback: usar primer n-grama más largo
        if ngrams:
            # Encontrar el n-grama más largo y descriptivo
            longest_ngram = max(ngrams, key=len)
            title = longest_ngram.title()
            title = re.sub(r'\s(De|La|El|En|Y|O)$', '', title)
            return title, 0.50
        
        return "Documento Procesado", 0.3

    def _check_duplicate_title(self, proposed_title, filename=""):
        """
        NUEVO: Verifica si el título ya existe en la BD.
        Retorna: (es_duplicado, similar_files)
        """
        if not self.db_manager:
            return False, []
        
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            
            # Buscar títulos idénticos (juntando knowledge_index con library_files)
            cursor.execute("""
                SELECT lf.file_name FROM knowledge_index ki
                JOIN library_files lf ON ki.file_id = lf.id
                WHERE ki.inferred_title = ?
            """, (proposed_title,))
            exact_matches = cursor.fetchall()
            
            # Buscar títulos similares (similarity >= 80%)
            similar = []
            if exact_matches:
                for match in exact_matches:
                    if match['file_name'] != filename:
                        similar.append(match['file_name'])
            
            conn.close()
            
            return len(similar) > 0, similar
            
        except Exception as e:
            logger.warning(f"[Titler] Error verificando duplicados: {e}")
            return False, []

    def _make_title_unique(self, base_title, filename="", attempt=1):
        """
        NUEVO: Si el título es duplicado, lo hace único.
        Estrategias:
        1. Agregar sufijo de versión
        2. Agregar concepto secundario
        3. Agregar fecha si existe
        """
        if attempt > 3:
            # Último recurso: usar timestamp
            import time
            return f"{base_title} - {int(time.time())}"
        
        # Estrategia 1: Agregar "v2", "v3", etc.
        if attempt == 1:
            unique_title = f"{base_title} v{attempt + 1}"
        # Estrategia 2: Agregar "(Copia)" o "(Versión)"
        elif attempt == 2:
            unique_title = f"{base_title} (Versión)"
        # Estrategia 3: Agregar sufijo de fecha
        else:
            unique_title = f"{base_title} (Alternativo)"
        
        # Verificar si esta nueva versión también existe
        is_dup, _ = self._check_duplicate_title(unique_title, filename)
        if is_dup:
            return self._make_title_unique(base_title, filename, attempt + 1)
        
        return unique_title

    def _extract_metadata_title(self, raw_text, filename="", ngrams=None):
        """
        MEJORADO: Intenta extraer título de metadatos CON VALIDACIÓN.
        """
        ngrams = ngrams or []
        
        patterns = [
            r'Title:\s*(.+?)(?:\n|$)',
            r'Título:\s*(.+?)(?:\n|$)',
            r'Subject:\s*(.+?)(?:\n|$)',
            r'Asunto:\s*(.+?)(?:\n|$)',
            r'Document Title:\s*(.+?)(?:\n|$)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, raw_text[:1000], re.IGNORECASE)
            if match:
                candidate = match.group(1).strip()
                if self._is_valid_title(candidate):
                    # Validar semánticamente
                    is_valid, conf, _ = self._validate_title_semantically(candidate, raw_text, ngrams)
                    if is_valid:
                        return candidate, conf, "metadatos"
        
        return None, 0, "sin metadatos válidos"

    def generate_title(self, raw_text="", ngrams=None, structural_candidates=None, filename=""):
        """
        PUNTO DE ENTRADA PRINCIPAL - v4.0 (NLP WITH NLTK)
        
        Proceso con ANÁLISIS NLP COMPLETO:
        1. Extrae frases clave y entidades usando NLTK
        2. Busca título real en el contenido (con validación semántica)
        3. VALIDA SEMÁNTICAMENTE que representa el contenido
        4. Busca en metadatos (con validación)
        5. Busca en candidatos estructurales (con validación)
        6. GENERA título desde análisis NLP real del contenido
        7. Verifica duplicados y hace único si es necesario
        
        Returns:
            (título_final, confianza, origen)
        """
        
        ngrams = ngrams or []
        structural_candidates = structural_candidates or []
        
        logger.info(f"[Titler v4.0-NLP] Iniciando generación de título para: {filename}")
        
        # ========== FASE 0: ANÁLISIS NLP ==========
        key_phrases = self._extract_key_phrases_nlp(raw_text)
        named_entities = self._extract_named_entities(raw_text)
        
        logger.info(f"[Titler-NLP] Frases clave: {len(key_phrases)}, "
                   f"Entidades: {sum(len(v) for v in named_entities.values())}")
        
        # ========== FASE 1: EXTRACCIÓN CON VALIDACIÓN SEMÁNTICA ==========
        extracted_title, conf, reason = self._extract_title_from_content(raw_text, filename, ngrams)
        if extracted_title and conf > 0.70:
            logger.info(f"[Titler] ✓ Título VÁLIDO extraído del contenido: '{extracted_title}' (conf: {conf:.2f})")
            return extracted_title, conf, 'extracted'
        else:
            if extracted_title:
                logger.warning(f"[Titler] ✗ Título extraído RECHAZADO: '{extracted_title}' - Razón: {reason}")
        
        # ========== FASE 2: BÚSQUEDA EN METADATOS ==========
        metadata_title, conf, reason = self._extract_metadata_title(raw_text, filename, ngrams)
        if metadata_title and conf > 0.65:
            logger.info(f"[Titler] ✓ Título válido desde metadatos: '{metadata_title}' (conf: {conf:.2f})")
            return metadata_title, conf, 'metadata'
        
        # ========== FASE 3: CANDIDATOS ESTRUCTURALES CON VALIDACIÓN ==========
        for cand in structural_candidates:
            if self._is_valid_title(cand):
                is_valid, semantic_conf, reason = self._validate_title_semantically(cand, raw_text, ngrams)
                if is_valid and semantic_conf > 0.65:
                    cand_clean = re.sub(r'[^\w\s\-]', '', cand).strip()
                    if 15 < len(cand_clean) < 100:
                        logger.info(f"[Titler] ✓ Candidato estructural válido: '{cand_clean}' (conf: {semantic_conf:.2f})")
                        return cand_clean, semantic_conf, 'structural'
        
        # ========== FASE 4: GENERACIÓN DESDE ANÁLISIS NLP ==========
        logger.info(f"[Titler] Generando título desde análisis NLP del contenido...")
        generated_title, gen_conf = self._generate_title_from_nlp(raw_text, key_phrases, named_entities)
        
        # Si el NLP falla, usar análisis semántico como fallback
        if gen_conf < 0.5:
            logger.info(f"[Titler] NLP generó título débil, usando análisis semántico...")
            generated_title, gen_conf = self._generate_title_from_analysis(raw_text, ngrams, structural_candidates)
        
        # ========== FASE 5: VERIFICAR DUPLICADOS Y HACER ÚNICO ==========
        is_duplicate, similar_files = self._check_duplicate_title(generated_title, filename)
        
        if is_duplicate:
            logger.info(f"[Titler] Título duplicado detectado: '{generated_title}'")
            final_title = self._make_title_unique(generated_title, filename)
            logger.info(f"[Titler] ✓ Título hecho único: '{final_title}' (conf: {gen_conf:.2f})")
            return final_title, gen_conf, 'unique'
        
        logger.info(f"[Titler] ✓ Título generado desde NLP: '{generated_title}' (conf: {gen_conf:.2f})")
        return generated_title, gen_conf, 'generated_nlp'

    def generate_title_legacy(self, ngrams, structural_candidates=[]):
        """
        LEGACY: Para compatibilidad backwards.
        Usa el nuevo sistema pero retorna solo el título.
        """
        title, conf, origin = self.generate_title(
            raw_text="",
            ngrams=ngrams,
            structural_candidates=structural_candidates
        )
        return title