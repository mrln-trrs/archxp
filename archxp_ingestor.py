# -*- coding: utf-8 -*-
"""
MÓDULO DE INGESTA Y ORQUESTACIÓN - ARCHXP.AI (v2.0 - COGNITIVE LOOP)
--------------------------------------------------------------------
Novedades:
- Integración del ciclo de aprendizaje (Brain Learning).
- Generación de títulos automática durante el escaneo (Titler).
- Flujo: Leer -> Analizar -> Titular -> Indexar -> Aprender.
"""

import os
import hashlib
import json
import time
import logging
from archxp_schema import DatabaseManager
from archxp_engine import AdaptiveEngine
from archxp_readers import ReaderFactory
from archxp_brain import CognitiveGraph
from archxp_titler import TitleGenerator

logger = logging.getLogger('archxp')

class IngestionManager:
    def __init__(self, db_path="archxp_core.db"):
        self.db_manager = DatabaseManager(db_path)
        self.db_manager.initialize_schema() # Asegura que existan tablas v2.0
        
        # 1. Cargar Configuración
        logger.debug("IngestionManager: Cargando configuración...")
        settings = self._load_settings()
        stopwords_raw = settings.get('stopwords_list', '')
        ai_mode = settings.get('ai_mode', 'heuristic')
        
        # 2. Inicializar Subsistemas
        stopwords_list = stopwords_raw.split(',') if stopwords_raw else []
        
        self.engine = AdaptiveEngine(custom_stopwords_list=stopwords_list)
        self.factory = ReaderFactory()
        self.brain = CognitiveGraph(self.db_manager)
        self.titler = TitleGenerator(ai_mode=ai_mode)
        
        self.stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": 0}

    def _load_settings(self):
        """Helper para leer config cruda."""
        conn = self.db_manager.get_connection()
        res = {}
        try:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            for r in rows: res[r['key']] = r['value']
            logger.debug("Configuración cargada exitosamente desde la DB.")
        except Exception as e:
            logger.error(f"No se pudo cargar la configuración: {e}")
        finally: conn.close()
        return res

    def _calculate_file_hash(self, filepath):
        sha256 = hashlib.sha256()
        try:
            with open(filepath, 'rb') as f:
                while True:
                    data = f.read(65536)
                    if not data: break
                    sha256.update(data)
            return sha256.hexdigest()
        except Exception as e:
            logger.error(f"No se pudo calcular el hash para {filepath}: {e}")
            return None

    def scan_directory(self, root_folder):
        self.stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": time.time()}
        conn = self.db_manager.get_connection()
        
        # Obtener lista negra actualizada
        settings = self._load_settings()
        ignore_list = settings.get('ignore_list', '').lower().split(',')

        try:
            for root, dirs, files in os.walk(root_folder):
                # Filtrar carpetas ignoradas (In-place modification)
                dirs[:] = [d for d in dirs if d.lower() not in ignore_list and not d.startswith('.')]
                if dirs:
                    logger.debug(f"Escaneando subdirectorios: {dirs}")
                
                for file in files:
                    if file.startswith('~'): continue # Ignorar temporales de Word
                    filepath = os.path.join(root, file)
                    logger.debug(f"Procesando archivo: {filepath}")
                    
                    try:
                        # --- PASO 1: HASHING (Identidad) ---
                        f_hash = self._calculate_file_hash(filepath)
                        if not f_hash: continue
                        
                        # Check Existencia
                        cur = conn.cursor()
                        cur.execute("SELECT id, status FROM library_files WHERE file_hash = ?", (f_hash,))
                        row = cur.fetchone()
                        
                        if row:
                            # El archivo ya existe. Verificamos si ya fue procesado y verificado.
                            cur.execute("SELECT is_gold_standard FROM knowledge_index WHERE file_id = ?", (row['id'],))
                            k_row = cur.fetchone()
                            
                            # Si ya es 'gold standard', lo omitimos de verdad.
                            if k_row and k_row['is_gold_standard'] == 1:
                                logger.debug(f"Archivo verificado (hash: {f_hash[:10]}...). Omitiendo.")
                                self.stats["skipped"] += 1
                                continue
                            # Si no, solo actualizamos su ruta y lo dejamos pasar para que aparezca en la GUI.
                            conn.execute("UPDATE library_files SET file_path=?, last_seen=CURRENT_TIMESTAMP WHERE id=?", (filepath, row['id']))
                            conn.commit()
                            logger.debug(f"Archivo pendiente encontrado (hash: {f_hash[:10]}...). Recargando en GUI.")
                            self.stats["processed"] += 1 # Contarlo como procesado para la UI
                            continue # Lo dejamos pasar para que se muestre en la tabla

                        # --- PASO 2: LECTURA (IO) ---
                        reader = self.factory.get_reader(filepath)
                        if not reader: continue
                        logger.debug(f"Usando reader: {reader.__class__.__name__}")
                        payload = reader.read(filepath)
                        
                        if payload.error:
                            logger.warning(f"Error de lectura en '{file}': {payload.error}")
                            self.stats["errors"] += 1
                            continue

                        # --- PASO 3: ANÁLISIS (CPU) ---
                        # El motor extrae los datos crudos (N-gramas, Fechas, etc)
                        logger.debug("Iniciando análisis con AdaptiveEngine...")
                        res = self.engine.analyze_document(payload.raw_text, file)
                        smart_meta = res['smart_metadata']
                        
                        # Recuperar N-gramas para procesos cognitivos
                        top_ngrams = smart_meta['context_learning']['top_50_ngrams']
                        structural_cands = smart_meta['context_learning'].get('structural_candidates', [file])
                        
                        # --- PASO 4: TITULACIÓN (Cognitivo 1) ---
                        # Generamos el título ANTES de guardar
                        logger.debug("Generando título con TitleGenerator...")
                        inferred_title = self.titler.generate_title(top_ngrams, structural_cands)
                        
                        # Inyectamos el título inferido en el metadata para la GUI
                        smart_meta['inferred_title_proposal'] = inferred_title

                        # --- PASO 5: PERSISTENCIA (DB) ---
                        logger.debug(f"Insertando en DB. file_id (futuro): {cur.lastrowid+1}, título: '{inferred_title}'")
                        cur.execute("INSERT INTO library_files (file_hash, file_path, file_name, size_bytes, status) VALUES (?,?,?,?,?)", 
                                   (f_hash, filepath, file, os.path.getsize(filepath), 'INDEXED'))
                        fid = cur.lastrowid
                        
                        # Guardamos con el título inferido
                        cur.execute("""
                            INSERT INTO knowledge_index 
                            (file_id, shingle_k, minhash_signature, smart_metadata, raw_text_fragment, inferred_title) 
                            VALUES (?,?,?,?,?,?)
                        """, (
                            fid, 
                            res['shingle_k'], 
                            res['minhash_signature'], 
                            json.dumps(smart_meta), 
                            payload.raw_text[:2000],
                            inferred_title # <--- NUEVO CAMPO
                        ))
                        
                        # --- PASO 6: APRENDIZAJE POSPUESTO ---
                        # El aprendizaje ahora se realiza en ExecutionWorker, después de la validación del usuario.
                        # Esto evita entrenar al cerebro con sugerencias potencialmente incorrectas.
                        
                        conn.commit()
                        self.stats["processed"] += 1
                        
                    except Exception as e:
                        logger.error(f"Error crítico procesando {file}: {e}", exc_info=True)
                        self.stats["errors"] += 1

        finally:
            conn.close()