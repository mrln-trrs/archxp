# -*- coding: utf-8 -*-
"""
MÓDULO DE CEREBRO (BRAIN) - ARCHXP.AI (v1.0)
--------------------------------------------
Responsabilidad: Gestionar la memoria a largo plazo (Grafo de Conceptos).
Permite que el sistema 'aprenda' asociaciones entre palabras y categorías
basándose en el historial de archivos procesados.
"""

import sqlite3
import math
from archxp_schema import DatabaseManager

class CognitiveGraph:
    def __init__(self, db_manager):
        self.db = db_manager

    def learn_from_document(self, file_id, ngrams, inferred_category):
        """
        Feedback Loop: El sistema consume el resultado del análisis para
        reforzar o debilitar conceptos en la memoria global.
        """
        if not ngrams or not inferred_category:
            return

        conn = self.db.get_connection()
        cursor = conn.cursor()
        
        try:
            for ngram in ngrams:
                token = ngram.lower().strip()
                if len(token) < 4: continue # Ignorar ruido muy corto

                # Upsert Logic (Insertar o Actualizar)
                cursor.execute("SELECT frequency_global, weight_score, associated_category FROM global_concept_graph WHERE concept_token = ?", (token,))
                row = cursor.fetchone()

                if row:
                    # Refuerzo: Si ya existe, aumentamos frecuencia
                    new_freq = row['frequency_global'] + 1
                    
                    # Decaimiento logarítmico del peso para palabras muy comunes (Stopwords ocultas)
                    # Si una palabra aparece > 1000 veces, pierde relevancia.
                    old_weight = row['weight_score']
                    if new_freq > 1000:
                        new_weight = max(0.1, old_weight * 0.95)
                    else:
                        new_weight = min(1.0, old_weight + 0.05) # Bonificación por reaparición

                    # Lógica de corrección de categoría:
                    # Si el nuevo peso es mayor, la categoría actual es más relevante.
                    category_to_set = inferred_category if new_weight > old_weight else row['associated_category']

                    cursor.execute("""
                        UPDATE global_concept_graph 
                        SET frequency_global = ?, weight_score = ?, associated_category = ?, 
                            last_seen_file_id = ?, last_updated_at = CURRENT_TIMESTAMP
                        WHERE concept_token = ?
                    """, (new_freq, new_weight, category_to_set, file_id, token))

                else:
                    # Aprendizaje Nuevo: Nace un concepto
                    cursor.execute("""
                        INSERT INTO global_concept_graph (concept_token, frequency_global, associated_category, weight_score, last_seen_file_id)
                        VALUES (?, 1, ?, 0.5, ?)
                    """, (token, inferred_category, file_id))
            
            conn.commit()
            # print(f"[Brain] Aprendidos {len(ngrams)} conceptos del archivo {file_id}")
            
        except Exception as e:
            print(f"[Brain] Error de aprendizaje: {e}")
        finally:
            conn.close()

    def get_concept_boost(self, tokens):
        """
        Consulta la memoria para ver si algún token de la lista es 'famoso'
        o importante históricamente. Ayuda a desempatar categorías.
        Retorna: {category: score_boost}
        """
        conn = self.db.get_connection()
        boosts = {}
        
        try:
            # Crear placeholders para query IN
            placeholders = ','.join(['?'] * len(tokens))
            query = f"SELECT concept_token, associated_category, weight_score FROM global_concept_graph WHERE concept_token IN ({placeholders})"
            
            cursor = conn.execute(query, tokens)
            rows = cursor.fetchall()
            
            for row in rows:
                cat = row['associated_category']
                weight = row['weight_score']
                
                if cat not in boosts: boosts[cat] = 0
                boosts[cat] += weight

        except Exception:
            pass
        finally:
            conn.close()
            
        return boosts

    def learn_from_correction(self, ngrams, corrected_category):
        """
        Aprende de una corrección manual del usuario.
        Refuerza la asociación de los n-gramas con la categoría correcta.
        """
        if not ngrams or not corrected_category:
            return

        conn = self.db.get_connection()
        cursor = conn.cursor()
        
        try:
            for ngram in ngrams:
                token = ngram.lower().strip()
                if len(token) < 4: continue

                cursor.execute("SELECT weight_score, associated_category FROM global_concept_graph WHERE concept_token = ?", (token,))
                row = cursor.fetchone()

                if row:
                    # Si el concepto existe, lo forzamos a asociarse con la categoría corregida
                    # y le damos un fuerte impulso de peso.
                    new_weight = min(1.0, row['weight_score'] + 0.25) # Fuerte bonificación por corrección
                    cursor.execute("""
                        UPDATE global_concept_graph 
                        SET weight_score = ?, associated_category = ?, last_updated_at = CURRENT_TIMESTAMP
                        WHERE concept_token = ?
                    """, (new_weight, corrected_category, token))
                else:
                    # Si el concepto es nuevo, lo creamos con la categoría correcta y un peso inicial alto.
                    cursor.execute("""
                        INSERT INTO global_concept_graph (concept_token, associated_category, weight_score) VALUES (?, ?, 0.75)
                    """, (token, corrected_category))
            conn.commit()
        except Exception as e:
            print(f"[Brain] Error en aprendizaje por corrección: {e}")
        finally:
            conn.close()