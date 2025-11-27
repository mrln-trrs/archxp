# -*- coding: utf-8 -*-
import os
import hashlib
import json
import time
from archxp_schema import DatabaseManager
from archxp_engine import AdaptiveEngine
from archxp_readers import ReaderFactory

class IngestionManager:
    def __init__(self, db_path="archxp_core.db"):
        self.db_manager = DatabaseManager(db_path)
        self.db_manager.initialize_schema()
        
        # CARGAR STOPWORDS DESDE DB
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM app_settings WHERE key='stopwords_list'")
        row = cursor.fetchone()
        stopwords_raw = row['value'] if row else ""
        conn.close()
        
        # Inicializar motor con configuración personalizada
        stopwords_list = stopwords_raw.split(',') if stopwords_raw else []
        self.engine = AdaptiveEngine(custom_stopwords_list=stopwords_list)
        
        self.factory = ReaderFactory()
        self.stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": 0}

    def _calculate_file_hash(self, filepath):
        sha256 = hashlib.sha256()
        try:
            with open(filepath, 'rb') as f:
                while True:
                    data = f.read(65536)
                    if not data: break
                    sha256.update(data)
            return sha256.hexdigest()
        except: return None

    def scan_directory(self, root_folder):
        self.stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": time.time()}
        conn = self.db_manager.get_connection()
        
        # Obtener lista negra
        cur = conn.cursor()
        cur.execute("SELECT value FROM app_settings WHERE key='ignore_list'")
        ignore_row = cur.fetchone()
        ignore_list = ignore_row['value'].lower().split(',') if ignore_row else []

        try:
            for root, dirs, files in os.walk(root_folder):
                # Filtrar carpetas ignoradas
                dirs[:] = [d for d in dirs if d.lower() not in ignore_list and not d.startswith('.')]
                
                for file in files:
                    if file.startswith('~'): continue
                    filepath = os.path.join(root, file)
                    
                    try:
                        f_hash = self._calculate_file_hash(filepath)
                        if not f_hash: continue
                        
                        # Verificar si existe y si es Gold Standard (Ya validado)
                        cur.execute("SELECT id, status FROM library_files WHERE file_hash = ?", (f_hash,))
                        row = cur.fetchone()
                        
                        if row:
                            # Si existe, actualizamos ruta y seguimos
                            conn.execute("UPDATE library_files SET file_path=?, last_seen=CURRENT_TIMESTAMP WHERE id=?", (filepath, row['id']))
                            conn.commit()
                            self.stats["skipped"] += 1
                            continue

                        # Lectura
                        reader = self.factory.get_reader(filepath)
                        if not reader: continue
                        payload = reader.read(filepath)
                        
                        if payload.error:
                            self.stats["errors"] += 1
                            continue

                        # Análisis Cognitivo
                        res = self.engine.analyze_document(payload.raw_text, file)
                        
                        # Guardar
                        cur.execute("INSERT INTO library_files (file_hash, file_path, file_name, size_bytes, status) VALUES (?,?,?,?,?)", 
                                   (f_hash, filepath, file, os.path.getsize(filepath), 'INDEXED'))
                        fid = cur.lastrowid
                        
                        cur.execute("INSERT INTO knowledge_index (file_id, shingle_k, minhash_signature, smart_metadata, raw_text_fragment) VALUES (?,?,?,?,?)",
                                   (fid, res['shingle_k'], res['minhash_signature'], json.dumps(res['smart_metadata']), payload.raw_text[:2000]))
                        
                        conn.commit()
                        self.stats["processed"] += 1
                        
                    except Exception as e:
                        print(f"Error en {file}: {e}")
                        self.stats["errors"] += 1

        finally:
            conn.close()