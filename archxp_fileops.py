# -*- coding: utf-8 -*-
"""
MÓDULO DE OPERACIONES DE ARCHIVOS (FILE OPS) - ARCHXP.AI
--------------------------------------------------------
Responsabilidad: Ejecución segura de movimientos, validación de bloqueos
y gestión de transacciones reversibles.
Principio: "Safety First" - Nunca sobrescribir, nunca mover si hay dudas.
"""

import os
import shutil
import sqlite3
import re, logging
from datetime import datetime
from archxp_schema import DatabaseManager

logger = logging.getLogger('archxp')

class FileManager:
    def __init__(self, db_path="archxp_core.db"):
        self.db_path = db_path
        self.settings = self._load_settings()
        # Caracteres prohibidos en Windows (NTFS)
        self.forbidden_chars = r'[<>:"/\\|?*]'
        self.max_path_length = 250  # Margen de seguridad bajo 260 chars

    def _get_db_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _load_settings(self):
        return DatabaseManager(self.db_path).get_all_settings()

    def _sanitize_filename(self, filename):
        """RF-11: Limpia caracteres ilegales para Windows."""
        # Reemplazar prohibidos por guion bajo
        clean_name = re.sub(self.forbidden_chars, '_', filename)
        # Eliminar espacios dobles y trim
        clean_name = re.sub(r'\s+', ' ', clean_name).strip()
        return clean_name

    def _is_file_locked(self, filepath):
        """RF-13: Verifica si el archivo está en uso por otro proceso (Word, Excel)."""
        if not os.path.exists(filepath): return True
        try:
            # Intentar renombrar el archivo a su mismo nombre.
            # Es una técnica atómica en Windows para verificar bloqueos.
            os.rename(filepath, filepath)
            return False
        except OSError:
            return True

    def _handle_collision(self, dest_path):
        """RF-12: Si el destino existe, genera un nombre único incremental."""
        policy = self.settings.get('collision_policy', 'rename')

        if os.path.exists(dest_path):
            if policy == 'overwrite':
                return dest_path, 'overwrite'
            elif policy == 'skip':
                return dest_path, 'skip'
            else: # 'rename' es el default
                base, ext = os.path.splitext(dest_path)
                counter = 1
                new_path = f"{base} (Copia {counter}){ext}"
                while os.path.exists(new_path):
                    counter += 1
                    new_path = f"{base} (Copia {counter}){ext}"
                return new_path, 'move'
        else:
            return dest_path, 'move'

    def _log_transaction(self, conn, file_id, src, dest, op_type):
        """RF-14: Registra la operación para permitir Rollback."""
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO Transactions (file_id, original_path, new_path, operation_type)
            VALUES (?, ?, ?, ?)
        """, (file_id, src, dest, op_type))
        return cursor.lastrowid

    def prune_empty_folders(self, folder_path):
        """RF-08: Elimina carpetas vacías recursivamente hacia arriba."""
        try:
            if not os.path.isdir(folder_path): return
            
            # Solo borrar si no hay archivos ni carpetas dentro
            if not os.listdir(folder_path):
                os.rmdir(folder_path)
                print(f"[Limpieza] Carpeta eliminada: {folder_path}")
                # Intentar limpiar al padre también
                self.prune_empty_folders(os.path.dirname(folder_path))
        except Exception:
            pass # Si falla por permisos, ignorar silenciosamente

    def safe_move_file(self, file_id, src_path, target_folder, new_filename=None, is_simulation=False):
        """
        EJECUCIÓN MAESTRA DE MOVIMIENTO SEGURO.
        Retorna: (Success: bool, Message: str, NewPath: str)
        """
        conn = self._get_db_connection()
        try:
            # 1. Validaciones Previas
            if not os.path.exists(src_path):
                return False, "Archivo origen no encontrado", src_path
            
            if self._is_file_locked(src_path):
                return False, "Archivo bloqueado por otro proceso", src_path

            # 2. Preparación de Destino
            if new_filename:
                clean_name = self._sanitize_filename(new_filename)
            else:
                clean_name = self._sanitize_filename(os.path.basename(src_path))

            if not os.path.exists(target_folder):
                os.makedirs(target_folder, exist_ok=True)

            proposed_dest = os.path.join(target_folder, clean_name)
            
            # Validación de Longitud (Windows)
            if len(proposed_dest) > self.max_path_length:
                return False, "Ruta destino excede límite de caracteres", src_path

            # 3. Resolución de Colisiones
            final_dest, action = self._handle_collision(proposed_dest)
            if action == 'skip':
                return True, f"Omitido (colisión): {os.path.basename(src_path)}", src_path

            # 4. Transacción y Movimiento
            if is_simulation:
                op_type = "SIM_MOVE" if action == 'move' else "SIM_OVERWRITE"
                self._log_transaction(conn, file_id, src_path, final_dest, op_type)
                conn.commit() # Guardar la simulación en el historial
                return True, f"Simulación: Mover a {final_dest}", final_dest

            op_type = "MOVE" if action == 'move' else "OVERWRITE"
            trans_id = self._log_transaction(conn, file_id, src_path, final_dest, op_type)
            conn.commit() # Guardar la transacción ANTES de mover

            try:
                if action == 'overwrite' and os.path.exists(final_dest):
                    os.remove(final_dest) # shutil.move no sobrescribe en todas las plataformas
                shutil.move(src_path, final_dest)
                
                # Actualizar DB
                conn.execute("UPDATE library_files SET file_path = ?, file_name = ? WHERE id = ?", 
                             (final_dest, os.path.basename(final_dest), file_id))
                conn.commit()

                # Limpieza
                if self.settings.get('pruning_enabled') == '1':
                    self.prune_empty_folders(os.path.dirname(src_path))
                
                return True, "Movimiento exitoso", final_dest

            except Exception as e:
                # Si falla el shutil.move, no necesitamos rollback físico (no se movió),
                # pero sí loguear el fallo.
                conn.execute("UPDATE Transactions SET operation_type = ? WHERE trans_id = ?", (f"ERROR_{op_type}", trans_id))
                conn.commit()
                return False, f"Error I/O crítico: {str(e)}", src_path

        except Exception as e:
            return False, f"Error de sistema: {str(e)}", src_path
        finally:
            conn.close()

    def undo_move(self, trans_id, current_path, original_path):
        """
        Revierte una operación de movimiento.
        """
        if not os.path.exists(current_path):
            return False, "El archivo a revertir no existe en su nueva ubicación."

        conn = self._get_db_connection()
        try:
            # Asegurarse que la carpeta de destino original exista
            original_dir = os.path.dirname(original_path)
            os.makedirs(original_dir, exist_ok=True)

            # Revertir el movimiento
            shutil.move(current_path, original_path)

            # Registrar la operación de deshacer
            self._log_transaction(conn, trans_id, current_path, original_path, 'UNDO')
            
            # Marcar la transacción original como deshecha
            conn.execute("UPDATE Transactions SET operation_type = operation_type || '_UNDONE' WHERE trans_id = ?", (trans_id,))
            conn.commit()
            
            return True, "Operación deshecha."
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()

# --- PRUEBA DE INTEGRACIÓN ---
if __name__ == "__main__":
    # Simulación rápida
    # Crear un archivo dummy para probar
    dummy_file = "test_document.txt"
    with open(dummy_file, "w") as f: f.write("Contenido de prueba")
    
    fm = FileManager()
    
    # 1. Prueba de Bloqueo (Simulada, no podemos bloquear fácilmente desde script sin librerías externas)
    print(f"¿Archivo bloqueado?: {fm._is_file_locked(dummy_file)}")
    
    # 2. Prueba de Movimiento a carpeta 'Output_Test'
    # Nota: Pasamos ID 0 y DB ficticia porque es prueba standalone
    success, msg, path = fm.safe_move_file(0, dummy_file, "Output_Test", "Nuevo Nombre: Ilegal?.txt")
    
    print(f"Resultado: {msg}")
    print(f"Ruta Final: {path}")