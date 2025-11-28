# -*- coding: utf-8 -*-
import os
import re
import json
import logging
from archxp_brain import CognitiveGraph
from archxp_ngram_categorizer import NGramCategorizer

logger = logging.getLogger('archxp')

class FolderLogic:
    def __init__(self, db_manager):
        self.db = db_manager
        self.brain = CognitiveGraph(db_manager)
        self.ngram_categorizer = NGramCategorizer(db_manager)
        self._rules_cache = None

    def _load_rules(self):
        """Carga reglas desde DB (Lazy loading + Cache)."""
        if self._rules_cache is not None: return self._rules_cache
        
        conn = self.db.get_connection()
        try:
            cursor = conn.execute("SELECT category_primary, category_secondary, keyword_trigger FROM category_rules")
            self._rules_cache = cursor.fetchall() # Lista de Rows [(cat1, cat2, key), ...]
        except Exception:
            self._rules_cache = []
        finally:
            conn.close()
        return self._rules_cache

    def is_garbage_filename(self, filename):
        name = filename.lower()
        patterns = [
            r'^doc\d+$', r'^sin\s*t[ií]tulo', r'^nuevo', r'^archivo', 
            r'^\[sin-clasificar\]', r'^[0-9_\-\s]+$', r'^documento\d*',
            r'^img_', r'^scan', r'^whatsapp'
        ]
        if len(re.sub(r'[^a-z0-9]', '', name)) < 4: return True
        for p in patterns:
            if re.search(p, name): return True
        return False

    def get_settings(self):
        """Recupera configuración como diccionario."""
        conn = self.db.get_connection()
        res = {}
        try:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            for r in rows: res[r['key']] = r['value']
        except: pass
        finally: conn.close()
        return res

    def infer_categories(self, text_content, ngrams_list, use_brain_boost=True, filename=""):
        """
        DEPRECATED: Usar infer_categories_dynamic en su lugar.
        Se mantiene por compatibilidad backwards.
        """
        return self.infer_categories_dynamic(text_content, ngrams_list, filename)
    
    def infer_categories_dynamic(self, text_content, ngrams_list, filename=""):
        """
        NUEVA: Categorización dinámica (1-5 categorías).
        Usa el NGramCategorizer para generar categorías basadas en n-gramas.
        
        Returns:
            Tuple: (categories_list, category_count, analysis_data)
        """
        # Usar el categorizador dinámico
        analysis = self.ngram_categorizer.infer_categories_dynamic(
            text_content, 
            ngrams_list, 
            filename
        )
        
        categories = analysis['categories']
        
        # Brain Boost: Potenciar categorías conocidas
        brain_boosts = self.brain.get_concept_boost(ngrams_list)
        
        # Retornar en formato compatible con llamadas antiguas (para transición)
        # Parsear categorías: "Técnico/Manuales" o "Técnico/Manuales/General"
        def parse_category(cat_str):
            parts = cat_str.split('/')
            if len(parts) >= 2:
                return parts[0], parts[1]  # cat1, cat2
            else:
                return parts[0], "General"
        
        if len(categories) == 0:
            cat1, cat2, cat3 = "General", "General", "General"
        elif len(categories) == 1:
            cat1, cat2 = parse_category(categories[0])
            cat3 = "General"
        elif len(categories) == 2:
            cat1, cat2 = parse_category(categories[0])
            _, cat3 = parse_category(categories[1])
        else:
            # Más de 2 categorías: usar la primera como cat1/cat2, segunda como cat3
            cat1, cat2 = parse_category(categories[0])
            _, cat3 = parse_category(categories[1])
        
        return cat1, cat2, cat3, analysis['matched_rules']

    def suggest_organization(self, file_name, smart_metadata_json):
        meta = json.loads(smart_metadata_json) if smart_metadata_json else {}
        ctx = meta.get('context_learning', {})
        
        # Recuperar datos
        structural = ctx.get('structural_candidates', [])
        ngrams = ctx.get('top_50_ngrams', [])
        
        # Lógica de Categorización Dinámica
        # Proxy de contenido para búsqueda rápida
        content_proxy = " ".join(ngrams) + " " + " ".join(structural) + " " + file_name
        cat1, cat2, cat3, tags = self.infer_categories_dynamic(content_proxy, ngrams, file_name)
        
        # Crear estructura de carpetas dinámicamente
        # Si hay solo 2 categorías, omitir el nivel 3
        if cat3 == "General" or cat3 == cat2:
            target_folder = os.path.join(cat1, cat2)
        else:
            target_folder = os.path.join(cat1, cat2, cat3)
        
        # Nombre del archivo
        base, ext = os.path.splitext(file_name)
        new_name_base = base
        
        return {
            "target_folder": target_folder,
            "new_name": new_name_base + ext, # La GUI puede sobreescribir esto con inferred_title
            "categories": [cat1, cat2, cat3],
            "tags": tags[:10]
        }