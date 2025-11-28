# -*- coding: utf-8 -*-
import os
import re
import json
from archxp_brain import CognitiveGraph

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

    def infer_categories(self, text_content, ngrams_list, use_brain_boost=True):
        """
        Determina categoría usando DB Rules + Brain Boost.
        """
        text = text_content.lower()
        rules = self._load_rules()
        
        # 1. Scoring Base (Reglas Explícitas)
        scores = {} # {(Cat1, Cat2): score}
        tags = []
        
        for rule in rules:
            cat1 = rule['category_primary']
            cat2 = rule['category_secondary']
            trigger = rule['keyword_trigger'].lower()
            
            # Buscamos el trigger en el texto completo
            if trigger in text:
                key = (cat1, cat2)
                scores[key] = scores.get(key, 0) + 1
                tags.append(trigger)

        # 2. Scoring Cognitivo (Brain Boost)
        if use_brain_boost:
            # Consultamos al cerebro si los n-gramas tienen historia
            brain_boosts = self.brain.get_concept_boost(ngrams_list)
            
            # Aplicar boost a las categorías principales
            for (c1, c2), score in scores.items():
                if c1 in brain_boosts:
                    scores[(c1, c2)] += brain_boosts[c1] * 0.5 # Factor de peso del cerebro

        # 3. Decisión
        if not scores:
            return "General", "Varios", "Sin_Especificar", []

        # Ordenar por score descendente
        best = sorted(scores.items(), key=lambda x: x[1], reverse=True)[0]
        (final_cat1, final_cat2) = best[0]
        
        # Inferencia de Nivel 3 (Derivado de tags específicos)
        cat3 = "General"
        if len(tags) > 0:
            # Usar el tag más largo como sub-contexto
            longest_tag = sorted(tags, key=len, reverse=True)[0]
            cat3 = longest_tag.title()

        return final_cat1, final_cat2, cat3, list(set(tags))

    def suggest_organization(self, file_name, smart_metadata_json):
        meta = json.loads(smart_metadata_json) if smart_metadata_json else {}
        ctx = meta.get('context_learning', {})
        
        # Recuperar datos
        structural = ctx.get('structural_candidates', [])
        ngrams = ctx.get('top_50_ngrams', [])
        
        # NOTA: La generación de título ahora se delega al 'Titler' en engine/gui,
        # pero aquí podemos proveer un fallback lógico si el nombre actual es basura.
        base, ext = os.path.splitext(file_name)
        
        # Si el Engine ya generó un título inferido (vía Titler), úsalo.
        # Si no, usa el nombre del archivo.
        if self.is_garbage_filename(base) and structural:
             # Fallback simple
             pass 
             
        # Lógica de Categorización
        # Proxy de contenido para búsqueda rápida
        content_proxy = " ".join(ngrams) + " " + " ".join(structural) + " " + file_name
        cat1, cat2, cat3, tags = self.infer_categories(content_proxy, ngrams)
        
        target_folder = os.path.join(cat1, cat2, cat3)
        
        # Importante: El nombre nuevo idealmente viene del Titler en el paso de Engine.
        # Aquí solo validamos si el usuario no tiene nombre.
        new_name_base = base
        
        return {
            "target_folder": target_folder,
            "new_name": new_name_base + ext, # La GUI puede sobreescribir esto con inferred_title
            "categories": [cat1, cat2, cat3],
            "tags": tags[:10]
        }