# -*- coding: utf-8 -*-
"""
MÓDULO DE LOGGING CENTRALIZADO - ARCHXP.AI
-------------------------------------------
Configura un único logger para toda la aplicación para centralizar
la salida de diagnóstico a un archivo y a la GUI.
"""

import logging
from PySide6.QtCore import QObject, Signal

class QtLogHandler(logging.Handler, QObject):
    """
    Un handler de logging que emite una señal de PySide6 por cada registro.
    Esto permite conectar los logs a un widget de la GUI de forma segura entre hilos.
    """
    new_record = Signal(str)

    def __init__(self, parent=None):
        super().__init__()
        QObject.__init__(self, parent)

    def emit(self, record):
        msg = self.format(record)
        self.new_record.emit(msg)

def setup_logging():
    """Configura el logger 'archxp'."""
    log_format = logging.Formatter('%(asctime)s - %(levelname)-8s - %(module)-15s - %(message)s', datefmt='%H:%M:%S')
    logger = logging.getLogger('archxp')
    logger.setLevel(logging.DEBUG) # Capturar todos los niveles de logs
    return logger, log_format