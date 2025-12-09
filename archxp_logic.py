# -*- coding: utf-8 -*-
import os
import re
import json
import logging
from archxp_brain import CognitiveGraph

logger = logging.getLogger('archxp')

class FolderLogic:
    def __init__(self, db_manager):
        self.db = db_manager
        self.brain = CognitiveGraph(db_manager)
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
        MODIFICADO: Stub de compatibilidad. 
        En v2.0, la categorización principal la hace el Clusterer (Vectores).
        Aquí retornamos una categoría genérica basada en reglas simples si existen.
        """
        
        # Lógica simplificada sin NGramCategorizer
        matched_rules = []
        cat1, cat2, cat3 = "General", "General", "General"

        # Intento básico de usar reglas cacheadas si existen
        rules = self._load_rules()
        content_lower = (text_content + " " + filename).lower()
        
        for r in rules:
            if r['keyword_trigger'].lower() in content_lower:
                cat1 = r['category_primary']
                cat2 = r['category_secondary'] or "General"
                matched_rules.append(r['keyword_trigger'])
                break # Prioridad a la primera regla encontrada
        
        # Brain Boost (Mantenemos esto, ya que archxp_brain sí existe)
        brain_boosts = self.brain.get_concept_boost(ngrams_list)
        if not matched_rules and brain_boosts:
            # Tomar la categoría con mayor peso en el cerebro
            best_cat = max(brain_boosts, key=brain_boosts.get)
            if best_cat:
                cat1 = best_cat
                cat2 = "Aprendido"

        return cat1, cat2, cat3, matched_rules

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