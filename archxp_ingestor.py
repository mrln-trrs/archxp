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
import json, datetime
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
        self.titler = TitleGenerator(db_manager=self.db_manager, ai_mode=ai_mode)
        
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

    def scan_directory(self, root_folder, options):
        self.stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": time.time()}
        conn = self.db_manager.get_connection()
        
        ignore_list = self.engine.stopwords # Reutilizar la lista de stopwords si es la misma, o cargarla una vez.

        walk_target = os.walk(root_folder) if options.get('recursive', True) else [next(os.walk(root_folder))] if os.path.isdir(root_folder) else (None, None, [])

        try:
            for root, dirs, files in (walk_target or []):
                # Filtrar carpetas ignoradas (In-place modification)
                dirs[:] = [d for d in dirs if d.lower() not in ignore_list and not d.startswith('.')]
                
                for file in files:
                    if file.startswith('~'): continue # Ignorar temporales de Word
                    filepath = os.path.join(root, file)
                    logger.debug(f"Procesando archivo: {filepath}")

                    # --- APLICAR FILTROS DE ESCANEO ---
                    try:
                        # Filtro de extensión
                        _, ext = os.path.splitext(file)
                        if options.get('ext_include') and not any(file.endswith(e.replace('*','')) for e in options['ext_include']): continue
                        if options.get('ext_exclude') and any(file.endswith(e.replace('*','')) for e in options['ext_exclude']): continue

                        # Filtro de tamaño y fecha
                        stat = os.stat(filepath)
                        if options.get('min_size_kb', 0) > 0 and stat.st_size < options['min_size_kb'] * 1024: continue
                        if options.get('max_size_mb', 0) > 0 and stat.st_size > options['max_size_mb'] * 1024 * 1024: continue
                        
                        mod_time = datetime.datetime.fromtimestamp(stat.st_mtime).date()
                        if options.get('mod_after') and mod_time < options['mod_after']: continue

                    except Exception as filter_e:
                        logger.warning(f"Error aplicando filtro a {file}: {filter_e}")
                        continue
                    
                    try:
                        # --- PASO 1: HASHING (Identidad) ---
                        f_hash = self._calculate_file_hash(filepath)
                        if not f_hash: continue
                        
                        # Check Existencia
                        cur = conn.cursor()
                        cur.execute("SELECT id, status FROM library_files WHERE file_hash = ?", (f_hash,))
                        row = cur.fetchone()
                        
                        if row:
                            # Si se fuerza el re-análisis, eliminamos el registro para procesarlo de nuevo.
                            if options.get('reanalyze_all', False):
                                logger.info(f"Forzando re-análisis de '{file}'. Eliminando registro antiguo.")
                                conn.execute("DELETE FROM knowledge_index WHERE file_id = ?", (row['id'],))
                                conn.execute("DELETE FROM library_files WHERE id = ?", (row['id'],))
                                conn.commit()
                                # El código continuará y lo procesará como un archivo nuevo.
                            else:
                                # Comportamiento normal: si ya existe, lo omitimos.
                                # Actualizamos su ruta y lo dejamos pasar para que se muestre si está pendiente.
                                conn.execute("UPDATE library_files SET file_path=?, last_seen=CURRENT_TIMESTAMP WHERE id=?", (filepath, row['id']))
                                conn.commit()
                                logger.debug(f"Archivo ya existente (hash: {f_hash[:10]}...). Omitiendo análisis, actualizando ruta.")
                                self.stats["skipped"] += 1
                                continue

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
                        logger.debug("Generando título con TitleGenerator v3.0 (Smart Extraction)...")
                        inferred_title, title_confidence, title_origin = self.titler.generate_title(
                            raw_text=payload.raw_text,  # Contenido completo para búsqueda de títulos reales
                            ngrams=top_ngrams,
                            structural_candidates=structural_cands,
                            filename=file
                        )
                        
                        logger.info(f"[Titler] Título generado: '{inferred_title}' (confianza: {title_confidence}, origen: {title_origin})")
                        
                        # Inyectamos el título inferido en el metadata para la GUI
                        smart_meta['inferred_title_proposal'] = inferred_title
                        smart_meta['title_confidence'] = title_confidence
                        smart_meta['title_origin'] = title_origin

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