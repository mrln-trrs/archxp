# -*- coding: utf-8 -*-
"""
MÓDULO DE PERSISTENCIA - ARCHXP.AI (v2.1 - VECTORIZED MEMORY)
---------------------------------------------------------------
Novedades:
- Esquema actualizado para soportar embeddings vectoriales (BLOBs).
- Eliminación de campos obsoletos (minhash, shingle_k).
- Nueva tabla 'processing_logs' para un seguimiento de errores granular.
- Lógica de migración de esquema para actualizar bases de datos existentes.
"""

import sqlite3
import os
import logging

# Configurar un logger específico para el módulo de schema
logger = logging.getLogger('archxp.schema')

DB_FILENAME = "archxp_core.db"

# Lista base de stopwords (Sin cambios)
DEFAULT_STOPWORDS = """
a,ante,bajo,cabe,con,contra,de,desde,en,entre,hacia,hasta,para,por,según,sin,so,sobre,tras,
el,la,los,las,un,una,unos,unas,y,o,pero,si,no,
"""
DEFAULT_STOPWORDS = ",".join([word.strip() for word in DEFAULT_STOPWORDS.strip().replace('\n', ',').split(',') if word.strip()])


class DatabaseManager:
    def __init__(self, db_path=None):
        if db_path is None:
            self.db_path = os.path.join(os.getcwd(), DB_FILENAME)
        else:
            self.db_path = db_path
            
    def get_connection(self):
        """
        Establece y devuelve una conexión a la base de datos SQLite,
        optimizada para concurrencia y rendimiento con el modo WAL.
        """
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

    def _perform_migration(self, cursor):
        """
        Realiza una migración de esquema en la tabla 'knowledge_index' para
        actualizarla desde versiones anteriores. Añade y elimina columnas
        según sea necesario.
        """
        logger.info("Verificando necesidad de migración de esquema...")
        cursor.execute("PRAGMA table_info(knowledge_index)")
        columns = [info['name'] for info in cursor.fetchall()]
        
        migrated = False

        # Eliminar columnas obsoletas (requiere SQLite 3.35.0+)
        try:
            if 'shingle_k' in columns:
                logger.warning("Columna obsoleta 'shingle_k' encontrada. Intentando eliminar...")
                cursor.execute("ALTER TABLE knowledge_index DROP COLUMN shingle_k")
                migrated = True
            if 'minhash_signature' in columns:
                logger.warning("Columna obsoleta 'minhash_signature' encontrada. Intentando eliminar...")
                cursor.execute("ALTER TABLE knowledge_index DROP COLUMN minhash_signature")
                migrated = True
        except sqlite3.OperationalError as e:
            logger.error(f"No se pudieron eliminar columnas obsoletas: {e}. "
                         "Esto puede ocurrir en versiones antiguas de SQLite. "
                         "Considere recrear la base de datos para un esquema limpio.")

        # Añadir nuevas columnas
        if 'embedding_blob' not in columns:
            logger.info("Añadiendo columna 'embedding_blob' al esquema.")
            cursor.execute("ALTER TABLE knowledge_index ADD COLUMN embedding_blob BLOB")
            migrated = True
        
        if 'topology_data' not in columns:
            logger.info("Añadiendo columna 'topology_data' al esquema.")
            cursor.execute("ALTER TABLE knowledge_index ADD COLUMN topology_data JSON")
            migrated = True
            
        if migrated:
            logger.info("Migración de esquema completada exitosamente.")
        else:
            logger.info("El esquema ya está actualizado. No se requiere migración.")


    def initialize_schema(self):
        """
        Crea y/o actualiza el esquema completo de la base de datos.
        Es idempotente y maneja la migración de esquemas antiguos.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        
        try:
            # --- TABLAS BASE (v1.0 - Sin cambios) ---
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
                status TEXT DEFAULT 'PENDING' -- PENDING, INDEXED, PROCESSED, ERROR
            );""")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_filepath ON library_files(file_path);")

            # --- TABLA DE CONOCIMIENTO (v2.1 - Vectorizada) ---
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_index (
                index_id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER NOT NULL,
                smart_metadata JSON,
                raw_text_fragment TEXT,
                inferred_category TEXT,
                inferred_title TEXT,
                is_gold_standard BOOLEAN DEFAULT 0,
                embedding_blob BLOB,
                topology_data JSON,
                FOREIGN KEY(file_id) REFERENCES library_files(id) ON DELETE CASCADE
            );""")

            # --- TABLAS DE CONFIGURACIÓN Y TRANSACCIONES (Sin cambios) ---
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                description TEXT
            );""")
            
            defaults = [
                ('ignore_list', 'System32,node_modules,.git,$RECYCLE.BIN', 'Carpetas a ignorar'),
                ('pruning_enabled', '1', 'Borrar carpetas vacías'),
                ('stopwords_list', DEFAULT_STOPWORDS, 'Diccionario de exclusión semántica'),
                ('theme_mode', 'auto', 'Preferencia visual'),
                ('ai_mode', 'heuristic', 'heuristic|neural'),
                ('collision_policy', 'rename', 'rename|overwrite|skip')
            ]
            cursor.executemany("INSERT OR IGNORE INTO app_settings (key, value, description) VALUES (?, ?, ?)", defaults)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                trans_id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER,
                original_path TEXT,
                new_path TEXT,
                operation_type TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );""")

            # --- TABLAS DE APRENDIZAJE (v2.0 - Sin cambios) ---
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
            
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS category_rules (
                rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_primary TEXT NOT NULL,
                category_secondary TEXT DEFAULT 'General',
                keyword_trigger TEXT UNIQUE NOT NULL,
                weight INTEGER DEFAULT 1
            );""")
            
            # --- NUEVA TABLA DE LOGS (v2.1) ---
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS processing_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_id INTEGER NOT NULL,
                stage TEXT NOT NULL, -- Ej: 'READING', 'ANALYSIS', 'EMBEDDING'
                message TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(file_id) REFERENCES library_files(id) ON DELETE CASCADE
            );""")
            
            # --- EJECUTAR MIGRACIÓN DE ESQUEMA ---
            # Esto se ejecuta después de los CREATE IF NOT EXISTS para manejar
            # bases de datos creadas con versiones anteriores del esquema.
            self._perform_migration(cursor)

            conn.commit()
            logger.info("Esquema v2.1 (Vectorized Memory) verificado y listo.")
            
        except sqlite3.Error as e:
            logger.critical(f"Error crítico durante la inicialización del esquema: {e}", exc_info=True)
            conn.rollback()
        finally:
            conn.close()

if __name__ == "__main__":
    # Configuración de logging para prueba directa
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(name)s: %(message)s')
    print("Inicializando/Verificando el esquema de la base de datos...")
    # Crear una DB de prueba para verificar la migración
    if os.path.exists("test_migration.db"):
        os.remove("test_migration.db")
    
    # 1. Crear una DB con el esquema antiguo
    print("\n--- PASO 1: Creando DB con esquema antiguo... ---")
    old_db = DatabaseManager("test_migration.db")
    conn_old = old_db.get_connection()
    conn_old.execute("""
        CREATE TABLE knowledge_index (
            index_id INTEGER PRIMARY KEY, file_id INTEGER, shingle_k INTEGER, minhash_signature BLOB
        );""")
    conn_old.commit()
    print("Esquema antiguo creado. Columnas:", [c['name'] for c in conn_old.execute("PRAGMA table_info(knowledge_index)")])
    conn_old.close()

    # 2. Ejecutar el nuevo inicializador, que debería migrarla
    print("\n--- PASO 2: Ejecutando initialize_schema() para migrar... ---")
    new_db = DatabaseManager("test_migration.db")
    new_db.initialize_schema()

    # 3. Verificar el resultado
    print("\n--- PASO 3: Verificando el esquema migrado... ---")
    conn_new = new_db.get_connection()
    final_columns = [c['name'] for c in conn_new.execute("PRAGMA table_info(knowledge_index)")]
    print("Columnas finales en knowledge_index:", final_columns)
    conn_new.close()

    assert 'shingle_k' not in final_columns
    assert 'minhash_signature' not in final_columns
    assert 'embedding_blob' in final_columns
    assert 'topology_data' in final_columns
    print("\n✅ Verificación de migración exitosa.")
    
    # Limpieza
    if os.path.exists("test_migration.db"):
        os.remove("test_migration.db")