# -*- coding: utf-8 -*-
"""
MÓDULO DE CATEGORIZACIÓN DINÁMICA - ARCHXP.AI (v2.1)
-----------------------------------------------------
Responsabilidad: Generar categorías dinámicamente (1-5) basadas en análisis de n-gramas.
Características:
- Ciclos de procesamiento (5 iniciales) para generar n-gramas viables
- Generación de reglas emergentes a partir de n-gramas frecuentes
- Análisis holístico por documento
- Almacenamiento de reglas en DB para mejora iterativa
"""

import sqlite3
import json
import logging
from collections import Counter
from archxp_schema import DatabaseManager

logger = logging.getLogger('archxp')

class NGramCategorizer:
    """
    Sistema de categorización dinámica basado en n-gramas.
    Aprende patrones de categorización a través de múltiples ciclos de procesamiento.
    """
    
    def __init__(self, db_manager: DatabaseManager, max_categories=5, min_categories=1):
        self.db = db_manager
        self.max_categories = max_categories
        self.min_categories = min_categories
        self._cycle_cache = None
        self._ngram_patterns = None
        
    def _get_processing_cycle(self):
        """Obtiene el ciclo de procesamiento actual (1-5 inicialmente)."""
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) as count FROM app_settings 
                WHERE key = 'current_processing_cycle'
            """)
            exists = cursor.fetchone()['count'] > 0
            
            if not exists:
                cursor.execute(
                    "INSERT INTO app_settings (key, value, description) VALUES (?, ?, ?)",
                    ('current_processing_cycle', '1', 'Ciclo actual de análisis (1-5 inicial)')
                )
                conn.commit()
                return 1
            
            cursor.execute("SELECT value FROM app_settings WHERE key = 'current_processing_cycle'")
            row = cursor.fetchone()
            return int(row['value']) if row else 1
        finally:
            conn.close()
    
    def _increment_processing_cycle(self):
        """Incrementa el ciclo de procesamiento (máximo 5 inicial, luego reinicia)."""
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            current = self._get_processing_cycle()
            new_cycle = (current % 5) + 1  # 1->2->3->4->5->1
            cursor.execute(
                "UPDATE app_settings SET value = ? WHERE key = 'current_processing_cycle'",
                (str(new_cycle),)
            )
            conn.commit()
            logger.info(f"[NGramCategorizer] Ciclo avanzado: {current} -> {new_cycle}")
            return new_cycle
        finally:
            conn.close()
    
    def extract_ngram_patterns(self, ngrams_list):
        """
        Analiza n-gramas para extraer patrones temáticos.
        Retorna: {tema: [n-gramas relevantes], frecuencia: int}
        """
        if not ngrams_list:
            return {}
        
        # Tokenizar cada n-grama en palabras clave
        patterns = {}
        
        for ngram in ngrams_list:
            words = ngram.lower().split()
            
            # Extraer palabras clave (>3 letras, no números)
            keywords = [w for w in words if len(w) > 3 and not w.isdigit()]
            
            for keyword in keywords:
                if keyword not in patterns:
                    patterns[keyword] = {
                        'ngrams': [],
                        'frequency': 0
                    }
                patterns[keyword]['ngrams'].append(ngram)
                patterns[keyword]['frequency'] += 1
        
        return patterns
    
    def _estimate_category_count(self, doc_length, ngram_diversity, matched_rules_count=0):
        """
        Estima dinámicamente cuántas categorías debe tener un documento.
        
        Lógica:
        - Corto (<500 palabras): 1-2 categorías
        - Mediano (500-2000): 2-3 categorías
        - Largo (>2000): 3-5 categorías
        - Bonus por diversidad de n-gramas y reglas coincidentes
        
        Args:
            doc_length: Número de palabras en el documento
            ngram_diversity: Cantidad de n-gramas únicos
            matched_rules_count: Cuántas reglas coincidieron
        """
        if doc_length < 500:
            base = 1
            max_cat = 2
        elif doc_length < 2000:
            base = 2
            max_cat = 3
        else:
            base = 3
            max_cat = 5
        
        # Ajuste por diversidad: Si hay muchos n-gramas distintos, más categorías
        # Incremento: +1 por cada 20 n-gramas únicos (más sensible)
        diversity_bonus = min(2, int(ngram_diversity / 20))
        
        # Bonus por reglas coincidentes: Más reglas → posiblemente más categorías
        rules_bonus = min(1, int(matched_rules_count / 3))
        
        estimated = min(base + diversity_bonus + rules_bonus, max_cat)
        return max(self.min_categories, estimated)
    
    def _generate_emergent_rules(self, ngrams_list, inferred_categories):
        """
        Genera reglas emergentes basadas en n-gramas frecuentes.
        Almacena en DB para mejora iterativa.
        """
        if not ngrams_list or not inferred_categories:
            return
        
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            
            # Tomar los 3 n-gramas más relevantes como triggers potenciales
            for i, ngram in enumerate(ngrams_list[:3]):
                # Procesar solo n-gramas sustanciales (>10 caracteres)
                if len(ngram) < 10:
                    continue
                
                # Principal categoría
                primary = inferred_categories[0] if inferred_categories else "General"
                secondary = inferred_categories[1] if len(inferred_categories) > 1 else "General"
                
                # Verificar si la regla ya existe
                cursor.execute(
                    "SELECT weight FROM category_rules WHERE keyword_trigger = ?",
                    (ngram,)
                )
                existing = cursor.fetchone()
                
                if existing:
                    # Reforzar regla existente
                    new_weight = existing['weight'] + 1
                    cursor.execute(
                        """UPDATE category_rules 
                           SET weight = ? WHERE keyword_trigger = ?""",
                        (new_weight, ngram)
                    )
                    logger.debug(f"[NGramCategorizer] Regla reforzada: {ngram} (peso: {new_weight})")
                else:
                    # Crear nueva regla emergente
                    cursor.execute(
                        """INSERT INTO category_rules 
                           (category_primary, category_secondary, keyword_trigger, weight)
                           VALUES (?, ?, ?, 1)""",
                        (primary, secondary, ngram)
                    )
                    logger.debug(f"[NGramCategorizer] Nueva regla emergente: {ngram} -> {primary}/{secondary}")
            
            conn.commit()
        except Exception as e:
            logger.error(f"[NGramCategorizer] Error generando reglas: {e}")
        finally:
            conn.close()
    
    def infer_categories_dynamic(self, text_content, ngrams_list, filename=""):
        """
        Inferencia de categorías dinámica (1-5 categorías).
        
        Proceso:
        1. Análisis de patrones de n-gramas
        2. Consulta de reglas en DB
        3. Estimación dinámica de cantidad de categorías
        4. Scoring y selección
        """
        text = text_content.lower()
        doc_length = len(text.split())
        
        # 1. Extrae patrones temáticos de n-gramas
        patterns = self.extract_ngram_patterns(ngrams_list)
        
        # 2. Consulta reglas de categorización
        rules = self._load_categorization_rules()
        
        # 3. Scoring: Empareja n-gramas con reglas
        category_scores = {}  # {categoria: score}
        matched_rules = []
        
        for rule in rules:
            trigger = rule['keyword_trigger'].lower()
            primary = rule['category_primary']
            secondary = rule['category_secondary']
            weight = rule['weight']
            
            # Buscar trigger en texto o en n-gramas
            if trigger in text or any(trigger in ngram for ngram in ngrams_list):
                key = (primary, secondary)
                category_scores[key] = category_scores.get(key, 0) + weight
                matched_rules.append((trigger, primary, secondary, weight))
        
        # 4. Estima cantidad dinámicamente
        ngram_diversity = len(set(ngrams_list))
        estimated_cat_count = self._estimate_category_count(
            doc_length, 
            ngram_diversity,
            matched_rules_count=len(matched_rules)
        )
        
        # 5. Selecciona top N categorías
        if not category_scores:
            # Fallback: Categoría general
            categories = ["General", "Sin_Especificar"]
        else:
            sorted_cats = sorted(category_scores.items(), key=lambda x: x[1], reverse=True)
            # Asegurar mínimo de categorías
            selected = sorted_cats[:max(1, estimated_cat_count)]
            categories = [f"{primary}/{secondary}" for (primary, secondary), _ in selected]
        
        # 6. Genera reglas emergentes para mejora iterativa
        self._generate_emergent_rules(ngrams_list, categories)
        
        logger.info(
            f"[NGramCategorizer] Doc: {filename}, Largo: {doc_length} palabras, "
            f"N-gramas: {ngram_diversity}, Reglas coincidentes: {len(matched_rules)}, "
            f"Categorías asignadas: {len(categories)}, Ciclo: {self._get_processing_cycle()}"
        )
        
        return {
            'categories': categories,
            'category_count': len(categories),
            'doc_length': doc_length,
            'ngram_diversity': ngram_diversity,
            'processing_cycle': self._get_processing_cycle(),
            'matched_rules': matched_rules
        }
    
    def _load_categorization_rules(self):
        """Carga reglas de categorización desde DB."""
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT category_primary, category_secondary, keyword_trigger, weight FROM category_rules ORDER BY weight DESC"
            )
            return cursor.fetchall()
        except Exception as e:
            logger.error(f"[NGramCategorizer] Error cargando reglas: {e}")
            return []
        finally:
            conn.close()
    
    def get_cycle_summary(self):
        """Retorna resumen del ciclo actual de procesamiento."""
        cycle = self._get_processing_cycle()
        conn = self.db.get_connection()
        try:
            cursor = conn.cursor()
            
            # Contar documentos procesados en este ciclo
            cursor.execute(
                """SELECT COUNT(*) as count FROM knowledge_index 
                   WHERE json_extract(smart_metadata, '$.processing_cycle') = ?""",
                (cycle,)
            )
            doc_count = cursor.fetchone()['count']
            
            # Contar reglas totales
            cursor.execute("SELECT COUNT(*) as count FROM category_rules")
            rule_count = cursor.fetchone()['count']
            
            return {
                'current_cycle': cycle,
                'documents_this_cycle': doc_count,
                'total_rules': rule_count,
                'is_learning_phase': cycle <= 5
            }
        finally:
            conn.close()
    
    def should_complete_learning_phase(self):
        """Verifica si se completó la fase de aprendizaje (5 ciclos)."""
        cycle = self._get_processing_cycle()
        return cycle == 1  # Después del 5, vuelve a 1


# Helper para usar en archxp_logic.py
def create_dynamic_categorizer(db_manager):
    """Factory function para crear instancia del categorizador."""
    return NGramCategorizer(db_manager)
