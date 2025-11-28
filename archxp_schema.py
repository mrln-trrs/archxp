# -*- coding: utf-8 -*-
"""
MÓDULO DE PERSISTENCIA - ARCHXP.AI (v2.0 - EVOLUTIONARY MEMORY)
---------------------------------------------------------------
Novedades:
- Tabla 'global_concept_graph': Memoria asociativa transversal.
- Tabla 'category_rules': Reglas dinámicas (adiós al hardcoding).
"""

import sqlite3
import os

DB_FILENAME = "archxp_core.db"

# Lista base de stopwords (Sin cambios)
DEFAULT_STOPWORDS = """
de,la,el,los,las,y,o,en,con,por,para,un,una,se,del,al,lo,como,mas,pero,sus,le,
ha,me,si,sin,sobre,este,ya,entre,cuando,todo,esta,ser,son,dos,tambien,fue,habia,
era,muy,años,hasta,desde,mi,porque,qué,solo,han,yo,hay,vez,puede,todos,asi,nos,
ni,parte,tiene,él,uno,donde,bien,tiempo,mismo,ese,ahora,cada,e,vida,otro,despues,
te,otros,aunque,esa,eso,hace,otra,gobierno,tan,durante,siempre,dia,tanto,ella,
tres,sí,dijo,sido,gran,país,según,menos,año,antes,estado,contra,sino,forma,caso,
nada,hacer,general,estaba,poco,estos,mayor,ante,unos,les,algo,hacia,casa,ellos,
ayer,hecho,primera,mucho,mientras,además,quien,momento,millones,esto,españa,hombre,
están,pues,hoy,lugar,madrid,nacional,trabajo,otras,mejor,nuevo,decir,algunos,
entonces,todas,dias,debe,política,cómo,casi,toda,tal,luego,pasado,primer,medio,
va,estas,sea,tenía,nunca,poder,aquí,ver,veces,embargo,partido,personas,grupo,
cuenta,pueden,tienen,misma,nueva,cual,fueron,mujer,frente,josé,tras,cosas,fin,
ciudad,he,social,manera,tener,sistema,será,historia,muchos,juan,tipo,cuatro,
dentro,nuestro,punto,dice,ello,cualquier,noche,aún,agua,parece,haber,situación,
fuera,bajo,grandes,todavía,hombres,usted,estados,hizo,nadie,paises,horas,posible,
tarde,ley,importante,guerra,desarrollo,proceso,realidad,sentido,lado,mí,tu,cambio,
allí,mano,eran,estar,san,número,sociedad,unas,centro,padre,gente,final,relación,
cuerpo,obra,incluso,través,último,madre,mis,modo,problemas,cinco,carlos,hijos,
ojos,muerte,nombre,algunas,público,mujeres,siglo,meses,aquel,varios,tener,nivel
""".replace('\n', '').strip()

class DatabaseManager:
    def __init__(self, db_path=None):
        if db_path is None:
            self.db_path = os.path.join(os.getcwd(), DB_FILENAME)
        else:
            self.db_path = db_path
            
    def get_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=15) # Aumentar timeout a 15 segundos
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;") 
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.row_factory = sqlite3.Row
        return conn

    def get_all_settings(self):
        """Recupera toda la configuración como un diccionario."""
        conn = self.get_connection()
        settings = {}
        try:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            for row in rows: settings[row['key']] = row['value']
        finally:
            conn.close()
        return settings

    def initialize_schema(self):
        conn = self.get_connection()
        cursor = conn.cursor()
        
        try:
            # --- TABLAS BASE (v1.0) ---
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS library_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_hash TEXT UNIQUE NOT NULL,
                file_path TEXT NOT NULL,
                file_name TEXT NOT NULL,
                size_bytes INTEGER,
                created_at DATETIME,
                modified_at DATETIME,
                last_seen DATETIME DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'PENDING'
            );""")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_filepath ON library_files(file_path);")

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_index (
                index_id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER NOT NULL,
                shingle_k INTEGER DEFAULT 5,
                minhash_signature BLOB,
                smart_metadata JSON,
                raw_text_fragment TEXT,
                inferred_category TEXT,
                inferred_title TEXT,
                is_gold_standard BOOLEAN DEFAULT 0,
                FOREIGN KEY(file_id) REFERENCES library_files(id) ON DELETE CASCADE
            );""")

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                description TEXT
            );""")
            
            # Defaults v1.6
            defaults = [
                ('ignore_list', 'System32,node_modules,.git,$RECYCLE.BIN', 'Carpetas a ignorar'),
                ('pruning_enabled', '1', 'Borrar carpetas vacías'),
                ('stopwords_list', DEFAULT_STOPWORDS, 'Diccionario de exclusión semántica'),
                ('theme_mode', 'auto', 'Preferencia visual'),
                ('ai_mode', 'heuristic', 'heuristic|neural'),
                ('collision_policy', 'rename', 'rename|overwrite|skip') # Política de colisión
            ]
            for d in defaults:
                cursor.execute("INSERT OR IGNORE INTO app_settings (key, value, description) VALUES (?, ?, ?)", d)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS Transactions (
                trans_id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER,
                original_path TEXT,
                new_path TEXT,
                operation_type TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );""")

            # --- NUEVAS TABLAS (v2.0) ---

            # 1. Grafo de Conceptos Global (Cerebro)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS global_concept_graph (
                concept_token TEXT PRIMARY KEY,
                frequency_global INTEGER DEFAULT 1,
                associated_category TEXT,
                weight_score REAL DEFAULT 0.5,
                last_seen_file_id INTEGER,
                first_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                last_updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );""")
            
            # 2. Reglas Dinámicas de Categorización (Reemplaza hardcoding)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS category_rules (
                rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_primary TEXT NOT NULL,
                category_secondary TEXT DEFAULT 'General',
                keyword_trigger TEXT UNIQUE NOT NULL,
                weight INTEGER DEFAULT 1
            );""")
            
            # Popular reglas iniciales si está vacía
            cursor.execute("SELECT count(*) as cnt FROM category_rules")
            if cursor.fetchone()['cnt'] == 0:
                initial_rules = [
                    # Académico
                    ('Académico', 'Tesis', 'tesis'), ('Académico', 'Tesis', 'informe final'),
                    ('Académico', 'Investigación', 'investigación'), ('Académico', 'General', 'universidad'),
                    # Administrativo
                    ('Administrativo', 'Facturación', 'factura'), ('Administrativo', 'Facturación', 'boleta'),
                    ('Administrativo', 'Legal', 'contrato'), ('Administrativo', 'Finanzas', 'presupuesto'),
                    ('Administrativo', 'Fiscal', 'ruc'),
                    # Personal
                    ('Personal', 'Laboral', 'cv'), ('Personal', 'Laboral', 'currículum'),
                    ('Personal', 'Recuerdos', 'foto'),
                    # Técnico
                    ('Técnico', 'Manuales', 'manual'), ('Técnico', 'Guías', 'guía'),
                    ('Técnico', 'Código', 'python'), ('Técnico', 'Código', 'sql'),
                    ('Técnico', 'Arquitectura', 'arquitectura')
                ]
                cursor.executemany("INSERT INTO category_rules (category_primary, category_secondary, keyword_trigger) VALUES (?,?,?)", initial_rules)
                print("[DB] Reglas base v2.0 inyectadas.")

            conn.commit()
            print(f"[DB] Esquema v2.0 (Cerebro Global) verificado.")
            
        except sqlite3.Error as e:
            print(f"[DB] Error crítico: {e}")
            conn.rollback()
        finally:
            conn.close()

if __name__ == "__main__":
    DatabaseManager().initialize_schema()