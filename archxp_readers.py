# -*- coding: utf-8 -*-
"""
MÓDULO DE LECTURA DE FORMATOS (READERS) - ARCHXP.AI
---------------------------------------------------
Responsabilidad: Abstracción de la lectura de archivos. Convierte
formatos binarios propietarios (.docx, .pdf) en texto plano zonificado.
Patrón: Factory Method.
"""

import os

# Intentos de importación segura para dependencias externas
try:
    import docx
except ImportError:
    docx = None

try:
    from pypdf import PdfReader as PyPDFReader
except ImportError:
    PyPDFReader = None

class DocumentPayload:
    """Estructura estandarizada que devuelve cualquier lector."""
    def __init__(self, raw_text, zone_a_header="", zone_d_footer="", error=None):
        self.raw_text = raw_text
        self.zone_a_header = zone_a_header # Primeros 1000 chars o Pág 1
        self.zone_d_footer = zone_d_footer # Últimos 2000 chars (Referencias)
        self.char_count = len(raw_text)
        self.error = error

class BaseReader:
    def read(self, filepath):
        raise NotImplementedError

class TextFileReader(BaseReader):
    def read(self, filepath):
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                # Heurística simple: Primer 10% es cabecera, último 10% referencias
                limit = int(len(content) * 0.1)
                return DocumentPayload(
                    raw_text=content,
                    zone_a_header=content[:limit],
                    zone_d_footer=content[-limit:] if limit > 0 else ""
                )
        except Exception as e:
            return DocumentPayload("", error=str(e))

class DocxReader(BaseReader):
    def read(self, filepath):
        if not docx:
            return DocumentPayload("", error="Librería 'python-docx' no instalada.")
        
        try:
            doc = docx.Document(filepath)
            full_text = []
            header_text = []
            
            # Estrategia: Leer párrafos
            for i, para in enumerate(doc.paragraphs):
                text = para.text.strip()
                if text:
                    full_text.append(text)
                    # Asumimos primeros 5 párrafos como Zona A/B candidata
                    if i < 5: header_text.append(text)
            
            joined_text = "\n".join(full_text)
            
            return DocumentPayload(
                raw_text=joined_text,
                zone_a_header="\n".join(header_text),
                zone_d_footer=joined_text[-2000:] # Aproximación final
            )
        except Exception as e:
            return DocumentPayload("", error=f"Word corrupto o ilegible: {str(e)}")

class PDFReader(BaseReader):
    def read(self, filepath):
        if not PyPDFReader:
            return DocumentPayload("", error="Librería 'pypdf' no instalada.")
        
        try:
            reader = PyPDFReader(filepath)
            full_text = []
            header_text = ""
            
            # Leer todas las páginas
            for i, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                full_text.append(text)
                if i == 0: header_text = text # Pág 1 es Header
            
            joined_text = "\n".join(full_text)
            
            return DocumentPayload(
                raw_text=joined_text,
                zone_a_header=header_text,
                zone_d_footer=joined_text[-2000:]
            )
        except Exception as e:
            return DocumentPayload("", error=f"PDF encriptado o ilegible: {str(e)}")

class ReaderFactory:
    @staticmethod
    def get_reader(filepath):
        ext = os.path.splitext(filepath)[1].lower()
        
        if ext in ['.txt', '.md', '.py', '.json', '.xml', '.csv']:
            return TextFileReader()
        elif ext in ['.docx', '.doc']: # .doc antiguo suele fallar con python-docx
            return DocxReader()
        elif ext == '.pdf':
            return PDFReader()
        else:
            return None # Formato no soportado