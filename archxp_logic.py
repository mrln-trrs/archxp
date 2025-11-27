# -*- coding: utf-8 -*-
import os
import re
import json
from collections import Counter

class FolderLogic:
    def __init__(self, db_manager):
        self.db = db_manager

    def is_garbage_filename(self, filename):
        """Verifica si el nombre actual es genérico o basura."""
        name = filename.lower()
        patterns = [
            r'^doc\d+$', r'^sin\s*t[ií]tulo', r'^nuevo', r'^archivo', 
            r'^\[sin-clasificar\]', r'^[0-9_\-\s]+$', r'^documento\d*'
        ]
        # Si tiene pocas letras reales
        if len(re.sub(r'[^a-z]', '', name)) < 4: return True
        
        for p in patterns:
            if re.search(p, name): return True
        return False

    def select_best_title(self, structural_candidates, top_ngrams):
        """
        Selecciona el título basándose en valor descriptivo.
        Prioridad: Títulos visuales (Mayúsculas, cortos) > N-gramas más frecuentes.
        """
        # 1. Intentar con candidatos estructurales (Visuales)
        for cand in structural_candidates:
            # Limpiar
            clean = re.sub(r'[^\w\s]', '', cand).strip()
            # Validar que no sea una fecha o número de página
            if len(clean) > 10 and not clean.isdigit():
                return clean.title()
        
        # 2. Fallback a N-gramas (Semánticos)
        # Tomar el n-grama más largo y frecuente
        if top_ngrams:
            # Preferir los que son más largos (4-5 palabras)
            long_ngrams = [n for n in top_ngrams if len(n.split()) >= 4]
            if long_ngrams:
                return long_ngrams[0].title()
            return top_ngrams[0].title()
            
        return "Documento_Procesado"

    def infer_categories(self, text_content, filename):
        """
        Determina múltiples niveles de categoría.
        Retorna: (Principal, Secundaria, Terciaria, Tags[])
        """
        text = text_content.lower()
        tags = []
        
        # Diccionario de reglas (En el futuro vendrá de DB)
        rules = {
            "Académico": ["tesis", "informe final", "investigación", "universidad", "facultad"],
            "Administrativo": ["factura", "boleta", "contrato", "ruc", "presupuesto"],
            "Personal": ["cv", "currículum", "carta", "recuerdo", "foto"],
            "Técnico": ["manual", "guía", "código", "python", "sql", "arquitectura"]
        }
        
        cat_scores = {k: 0 for k in rules}
        
        for cat, keywords in rules.items():
            for k in keywords:
                if k in text: 
                    cat_scores[cat] += 1
                    tags.append(k) # Agregar palabra clave como tag
        
        # Ordenar categorías por score
        sorted_cats = sorted(cat_scores.items(), key=lambda x: x[1], reverse=True)
        
        principal = sorted_cats[0][0] if sorted_cats[0][1] > 0 else "General"
        secundaria = sorted_cats[1][0] if len(sorted_cats) > 1 and sorted_cats[1][1] > 0 else "Varios"
        terciaria = "Sin_Especificar"
        
        # Lógica específica para Terciaria
        if principal == "Académico":
            if "tesis" in text: terciaria = "Tesis"
            elif "proyecto" in text: terciaria = "Proyectos"
        elif principal == "Administrativo":
            if "factura" in text: terciaria = "Facturas"
        
        return principal, secundaria, terciaria, list(set(tags))

    def suggest_organization(self, file_name, smart_metadata_json):
        meta = json.loads(smart_metadata_json) if smart_metadata_json else {}
        ctx = meta.get('context_learning', {})
        
        # Recuperar análisis
        structural = ctx.get('structural_candidates', [])
        ngrams = ctx.get('top_50_ngrams', [])
        
        # 1. TÍTULO
        base, ext = os.path.splitext(file_name)
        if self.is_garbage_filename(base):
            final_title = self.select_best_title(structural, ngrams)
        else:
            final_title = base # Conservar si parece bueno
            
        # Sanitizar título
        final_title = re.sub(r'[\\/*?:"<>|]', "", final_title).strip()
        final_title = " ".join(final_title.split()) # Quitar dobles espacios
        
        # 2. CATEGORÍAS (MULTINIVEL)
        # Usamos los ngramas como proxy del contenido para velocidad
        content_proxy = " ".join(ngrams) + " " + " ".join(structural) + " " + file_name
        cat1, cat2, cat3, tags = self.infer_categories(content_proxy, file_name)
        
        # Carpeta física sugerida (Jerárquica)
        target_folder = os.path.join(cat1, cat2, cat3)
        
        # Retornamos estructura rica para la UI
        return {
            "target_folder": target_folder,
            "new_name": final_title + ext,
            "categories": [cat1, cat2, cat3],
            "tags": tags[:10] # Top 10 tags
        }