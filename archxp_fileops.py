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
import re
from datetime import datetime

class FileManager:
    def __init__(self, db_path="archxp_core.db"):
        self.db_path = db_path
        # Caracteres prohibidos en Windows (NTFS)
        self.forbidden_chars = r'[<>:"/\\|?*]'
        self.max_path_length = 250  # Margen de seguridad bajo 260 chars

    def _get_db_connection(self):
        return sqlite3.connect(self.db_path)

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
        if not os.path.exists(dest_path):
            return dest_path

        base, ext = os.path.splitext(dest_path)
        counter = 1
        new_path = f"{base} (Copia {counter}){ext}"
        
        while os.path.exists(new_path):
            counter += 1
            new_path = f"{base} (Copia {counter}){ext}"
            
        return new_path

    def _log_transaction(self, conn, file_id, src, dest, status):
        """RF-14: Registra la operación para permitir Rollback."""
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO Transactions (file_id, original_path, new_path, operation_type)
            VALUES (?, ?, ?, ?)
        """, (file_id, src, dest, status))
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

    def safe_move_file(self, file_id, src_path, target_folder, new_filename=None):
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
            final_dest = self._handle_collision(proposed_dest)

            # 4. Transacción y Movimiento
            # Loguear intención 'MOVE'
            trans_id = self._log_transaction(conn, file_id, src_path, final_dest, 'MOVE_START')
            conn.commit()

            try:
                shutil.move(src_path, final_dest)
                
                # Actualizar DB
                conn.execute("UPDATE library_files SET file_path = ?, file_name = ? WHERE id = ?", 
                             (final_dest, os.path.basename(final_dest), file_id))
                conn.commit()
                
                # Limpieza
                self.prune_empty_folders(os.path.dirname(src_path))
                
                return True, "Movimiento exitoso", final_dest

            except Exception as e:
                # Si falla el shutil.move, no necesitamos rollback físico (no se movió),
                # pero sí loguear el fallo.
                conn.execute("UPDATE Transactions SET operation_type = 'ERROR' WHERE trans_id = ?", (trans_id,))
                conn.commit()
                return False, f"Error I/O crítico: {str(e)}", src_path

        except Exception as e:
            return False, f"Error de sistema: {str(e)}", src_path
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