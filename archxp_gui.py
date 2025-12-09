# -*- coding: utf-8 -*-
"""
INTERFAZ GRÁFICA MAESTRA - ARCHXP.AI (v1.9 - ADVANCED OPS)
--------------------------------------------------
Correcciones:
- Opciones de escaneo avanzadas (filtros, profundidad).
- Modo simulación (Dry Run) y gestión de colisiones.
- Menú contextual con edición en lote e ignorar.
"""

import sys, os, json, winreg, logging
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFileDialog, QTreeWidget, QTreeWidgetItem, QProgressBar, QTextEdit, QHeaderView, QFrame, QCheckBox, QSplitter, QLineEdit, QMessageBox, QGroupBox, QFormLayout, QTabWidget, QPlainTextEdit, QDialog, QSpinBox, QDateEdit, QMenu, QDialogButtonBox, QTableWidget, QTableWidgetItem)
from PySide6.QtCore import Qt, QThread, Signal, QDate
from PySide6.QtGui import QIcon, QFont, QColor, QAction

from archxp_orchestrator import PipelineOrchestrator
from archxp_fileops import FileManager
from archxp_schema import DatabaseManager, DEFAULT_STOPWORDS
from datetime import datetime # Necesario para filtros de fecha
from archxp_brain import CognitiveGraph # Importar el cerebro
from archxp_logic import FolderLogic
from archxp_logger import setup_logging, QtLogHandler
from archxp_cluster import DocumentClusterer # <-- 1. Importar el nuevo módulo

logger, log_format = setup_logging()

# --- TEMA (Mismo código) ---
def is_windows_dark_mode():
    try:
        r = winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER)
        k = winreg.OpenKey(r, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        return v == 0
    except: return True

THEME_DARK = { "bg_main": "#1e1e1e", "bg_panel": "#252526", "text_main": "#ffffff", "text_dim": "#aaaaaa", "accent": "#007acc", "accent_hover": "#0098ff", "border": "#3e3e42", "success": "#4ec9b0", "error": "#f44747", "table_alt": "#2d2d30" }
THEME_LIGHT = { "bg_main": "#f3f3f3", "bg_panel": "#ffffff", "text_main": "#333333", "text_dim": "#666666", "accent": "#0078d4", "accent_hover": "#2b88d8", "border": "#cccccc", "success": "#107c10", "error": "#a80000", "table_alt": "#f9f9f9" }
CURRENT_THEME = THEME_DARK if is_windows_dark_mode() else THEME_LIGHT

STYLESHEET = f"""
QMainWindow, QDialog {{ background-color: {CURRENT_THEME['bg_main']}; color: {CURRENT_THEME['text_main']}; }}
QWidget {{ font-family: 'Segoe UI', sans-serif; font-size: 9pt; color: {CURRENT_THEME['text_main']}; }}
QFrame#InspectorPanel {{ background-color: {CURRENT_THEME['bg_panel']}; border-left: 1px solid {CURRENT_THEME['border']}; }}
QTreeWidget, QTableWidget {{ background-color: {CURRENT_THEME['bg_main']}; gridline-color: {CURRENT_THEME['border']}; border: none; alternate-background-color: {CURRENT_THEME['table_alt']}; }}
QHeaderView::section {{ background-color: {CURRENT_THEME['bg_panel']}; padding: 6px; border: none; border-bottom: 2px solid {CURRENT_THEME['accent']}; font-weight: bold; }}
QTextEdit, QLineEdit, QPlainTextEdit, QSpinBox, QDateEdit {{ background-color: {CURRENT_THEME['bg_main']}; border: 1px solid {CURRENT_THEME['border']}; color: {CURRENT_THEME['text_main']}; padding: 4px; }}
QPushButton {{ background-color: {CURRENT_THEME['accent']}; border: none; padding: 8px 16px; border-radius: 4px; color: white; font-weight: 600; }}
QPushButton:hover {{ background-color: {CURRENT_THEME['accent_hover']}; }}
QPushButton#SimulateButton {{ background-color: #f0ad4e; }} QPushButton#SimulateButton:hover {{ background-color: #eea236; }}
QGroupBox {{ border: 1px solid {CURRENT_THEME['border']}; margin-top: 10px; font-weight: bold; color: {CURRENT_THEME['accent']}; }}
QTabWidget::pane {{ border: 1px solid {CURRENT_THEME['border']}; }}
QTabBar::tab {{ background: {CURRENT_THEME['bg_panel']}; color: {CURRENT_THEME['text_main']}; padding: 8px 12px; }}
QTabBar::tab:selected {{ background: {CURRENT_THEME['accent']}; color: white; }}
QSlider::groove:horizontal {{ border: 1px solid {CURRENT_THEME['border']}; background: {CURRENT_THEME['bg_main']}; height: 8px; border-radius: 4px; }}
QSlider::handle:horizontal {{ background: {CURRENT_THEME['accent']}; border: 1px solid {CURRENT_THEME['accent']}; width: 18px; margin: -5px 0; border-radius: 9px; }}
"""

class ScanWorker(QThread):
    finished = Signal(dict, dict) # Cambio: stats(dict), suggestions(dict)
    def __init__(self, folder, db_path, scan_options):
        super().__init__(); self.folder=folder; self.db_path=db_path; self.scan_options = scan_options
    def run(self):
        try:
            orchestrator = PipelineOrchestrator(self.db_path)
            stats = {"processed": 0, "skipped": 0, "errors": 0, "start_time": datetime.now()}
            
            opts = self.scan_options
            reanalyze = opts.get('reanalyze_all', False)
            
            if reanalyze:
                logger.warning("Modo 'Forzar re-análisis' activado. El orquestador v2.0 gestiona duplicados por hash; no se eliminarán entradas existentes.")

            logger.info(f"🚀 Iniciando Scan v2.0 en: {self.folder} con opciones: {opts}")

            # Prepare filters
            ext_include = tuple(e.lower().replace('*', '') for e in opts.get('ext_include', []))
            ext_exclude = tuple(e.lower().replace('*', '') for e in opts.get('ext_exclude', []))
            min_size = opts.get('min_size_kb', 0) * 1024
            max_size = opts.get('max_size_mb', 0) * 1024 * 1024 if opts.get('max_size_mb', 0) > 0 else -1
            mod_after = opts.get('mod_after')

            for root, _, files in os.walk(self.folder):
                if not opts.get('recursive', True) and root != self.folder:
                    break

                for filename in files:
                    filepath = os.path.join(root, filename)
                    
                    try:
                        if ext_include and not any(filename.lower().endswith(ext) for ext in ext_include): continue
                        if ext_exclude and any(filename.lower().endswith(ext) for ext in ext_exclude): continue
                        
                        file_stat = os.stat(filepath)
                        if min_size > 0 and file_stat.st_size < min_size: continue
                        if max_size != -1 and file_stat.st_size > max_size: continue
                        if mod_after and datetime.fromtimestamp(file_stat.st_mtime).date() < mod_after: continue
                    except OSError:
                        stats['skipped'] += 1; continue

                    if orchestrator.process_file(filepath):
                        stats["processed"] += 1
                    else:
                        stats["skipped"] += 1
            
            logger.info(f"Scan finalizado. Procesados: {stats['processed']}, Omitidos/Errores: {stats['skipped']}")
            
            # AL FINAL DEL ESCANEO, DENTRO DEL HILO:
            logger.info("Iniciando clustering en segundo plano...")
            
            # Necesitamos una conexión fresca para leer lo que acabamos de insertar
            # Nota: Es seguro crear un DatabaseManager aquí porque estamos en un hilo
            temp_db = DatabaseManager(self.db_path)
            conn = temp_db.get_connection()
            rows = conn.execute("""
                SELECT f.id, k.inferred_title, k.embedding_blob
                FROM library_files f 
                JOIN knowledge_index k ON f.id=k.file_id 
                WHERE (k.is_gold_standard IS NULL OR k.is_gold_standard = 0)
            """).fetchall()
            
            # Convertir rows a lista de diccionarios para el clusterer
            pending_docs = [dict(row) for row in rows]
            
            clusterer = DocumentClusterer(temp_db)
            suggestions = clusterer.generate_clustered_suggestions(pending_docs)
            
            conn.close()
            
            self.finished.emit(stats, suggestions) # Emitimos los resultados calculados
        except Exception as e:
            logger.error(f"❌ Error fatal en el worker de escaneo: {e}", exc_info=True)
            self.finished.emit({"processed": 0, "skipped": 0, "errors": 1, "start_time": 0}, {})

class ExecutionWorker(QThread):
    log_signal = Signal(str); finished_signal = Signal(int)
    def __init__(self, tasks, base, db, is_simulation=False): 
        super().__init__(); self.tasks=tasks; self.base=base; self.db_path=db; self.is_simulation = is_simulation
        # Instancias propias para el hilo
        self.file_ops = None # Se inicializarán en run()
        self.db_manager = None # Se inicializarán en run()
        self.brain = None # Se inicializarán en run()

    def run(self):
        self.db_manager = DatabaseManager(self.db_path)
        self.file_ops = FileManager(self.db_path)
        self.brain = CognitiveGraph(self.db_manager)
        cnt = 0
        conn = self.db_manager.get_connection()
        
        try:
            for t in self.tasks:
                full_target_folder = os.path.join(self.base, t['target_folder'])
                ok, msg, _ = self.file_ops.safe_move_file(t['file_id'], t['src'], full_target_folder, t['new_name'], is_simulation=self.is_simulation)
                if ok:
                    log_prefix = "✔ SIMULADO:" if self.is_simulation else "✔ OK:"
                    self.log_signal.emit(f"{log_prefix} {os.path.basename(t['src'])}")
                    cnt += 1
                    
                    if not self.is_simulation:
                        logger.info(f"Reforzando aprendizaje para file_id {t['file_id']}. Categoría confirmada: {t['target_folder'].split(os.sep)[0]}")
                        self.brain.learn_from_correction(t['ngrams'], t['target_folder'].split(os.sep)[0])
                        
                        conn.execute("UPDATE knowledge_index SET is_gold_standard=1, inferred_title=?, inferred_category=? WHERE file_id=?", (t['new_name'], t['target_folder'], t['file_id']))
                        conn.commit()
                else: 
                    self.log_signal.emit(f"❌ {msg}")
        finally:
            conn.close()
        
        self.finished_signal.emit(cnt)

# --- SETTINGS (FIXED) ---
class SettingsDialog(QDialog): # Cambiado a QDialog para modalidad correcta
    def __init__(self, db_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configuración del Sistema")
        self.resize(600, 500)
        self.db = DatabaseManager(db_path)
        self.logic = FolderLogic(self.db)
        self.settings = self.logic.get_settings()
        self.rules_model = None # Para la tabla de reglas
        self.init_ui(); self.setStyleSheet(STYLESHEET)

    def init_ui(self):
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        
        tab1 = QWidget(); l1 = QFormLayout(tab1)
        self.inp_ign = QLineEdit(self.settings.get('ignore_list', ''))
        self.inp_col = QLineEdit(self.settings.get('collision_policy', 'rename'))
        self.chk_prune = QCheckBox("Eliminar carpetas vacías"); self.chk_prune.setChecked(self.settings.get('pruning_enabled')=='1')
        l1.addRow("Ignorar Carpetas:", self.inp_ign)
        l1.addRow("Gestión de Colisiones (rename|overwrite|skip):", self.inp_col)
        l1.addRow("Higiene:", self.chk_prune)
        
        btn_reset_stops = QPushButton("Restaurar Stopwords por Defecto")
        btn_reset_stops.clicked.connect(self.reset_stopwords)
        l1.addRow(btn_reset_stops)
        tabs.addTab(tab1, "General")
        
        tab2 = QWidget(); l2 = QVBoxLayout(tab2)
        l2.addWidget(QLabel("Diccionario de Exclusión (Stopwords):"))
        l2.addWidget(QLabel("Palabras que el motor ignorará al crear N-gramas (separadas por coma)."))
        self.txt_stop = QPlainTextEdit()
        self.txt_stop.setPlainText(self.settings.get('stopwords_list', ''))
        l2.addWidget(self.txt_stop)
        tabs.addTab(tab2, "Memoria Semántica")

        # --- NUEVA PESTAÑA DE REGLAS ---
        tab3 = QWidget(); l3 = QVBoxLayout(tab3)
        l3.addWidget(QLabel("Reglas de Categorización Dinámica:"))
        self.tbl_rules = QTableWidget() # Usamos QTableWidget aquí por simplicidad de edición
        self.tbl_rules.setColumnCount(4)
        self.tbl_rules.setHorizontalHeaderLabels(["ID", "Categoría Primaria", "Categoría Secundaria", "Palabra Clave"])
        self.tbl_rules.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl_rules.hideColumn(0)
        l3.addWidget(self.tbl_rules)

        rule_btns = QHBoxLayout()
        btn_add_rule = QPushButton("Añadir Regla")
        btn_del_rule = QPushButton("Eliminar Seleccionada")
        btn_add_rule.clicked.connect(self.add_rule)
        btn_del_rule.clicked.connect(self.delete_rule)
        rule_btns.addWidget(btn_add_rule); rule_btns.addWidget(btn_del_rule)
        l3.addLayout(rule_btns)
        tabs.addTab(tab3, "Reglas de Categorización")
        self.load_rules_to_table()
        
        lay.addWidget(tabs)
        btn = QPushButton("Guardar Cambios"); btn.clicked.connect(self.save); lay.addWidget(btn)

    def reset_stopwords(self):
        self.txt_stop.setPlainText(DEFAULT_STOPWORDS)

    def load_rules_to_table(self):
        conn = self.db.get_connection()
        rules = conn.execute("SELECT rule_id, category_primary, category_secondary, keyword_trigger FROM category_rules ORDER BY category_primary").fetchall()
        self.tbl_rules.setRowCount(len(rules))
        for i, rule in enumerate(rules):
            self.tbl_rules.setItem(i, 0, QTableWidgetItem(str(rule['rule_id'])))
            self.tbl_rules.setItem(i, 1, QTableWidgetItem(rule['category_primary']))
            self.tbl_rules.setItem(i, 2, QTableWidgetItem(rule['category_secondary'] or ""))
            self.tbl_rules.setItem(i, 3, QTableWidgetItem(rule['keyword_trigger']))
        conn.close()

    def add_rule(self):
        row_count = self.tbl_rules.rowCount()
        self.tbl_rules.insertRow(row_count)

    def delete_rule(self):
        current_row = self.tbl_rules.currentRow()
        if current_row < 0:
            QMessageBox.warning(self, "Aviso", "Selecciona una regla para eliminar.")
            return
        if QMessageBox.question(self, "Confirmar", "¿Eliminar esta regla?", QMessageBox.Yes|QMessageBox.No) == QMessageBox.Yes:
            rule_id_item = self.tbl_rules.item(current_row, 0)
            if rule_id_item and rule_id_item.text():
                conn = self.db.get_connection()
                conn.execute("DELETE FROM category_rules WHERE rule_id = ?", (int(rule_id_item.text()),))
                conn.commit()
                conn.close()
            self.tbl_rules.removeRow(current_row)

    def save(self):
        conn = self.db.get_connection()
        conn.execute("UPDATE app_settings SET value=? WHERE key='ignore_list'", (self.inp_ign.text(),))
        conn.execute("UPDATE app_settings SET value=? WHERE key='collision_policy'", (self.inp_col.text(),))
        conn.execute("UPDATE app_settings SET value=? WHERE key='pruning_enabled'", ('1' if self.chk_prune.isChecked() else '0',))
        clean_stops = ",".join([s.strip() for s in self.txt_stop.toPlainText().replace('\n', ',').split(',') if s.strip()])
        conn.execute("UPDATE app_settings SET value=? WHERE key='stopwords_list'", (clean_stops,))

        # Guardar cambios en las reglas
        for i in range(self.tbl_rules.rowCount()):
            rule_id_item = self.tbl_rules.item(i, 0)
            cat1_item = self.tbl_rules.item(i, 1)
            cat2_item = self.tbl_rules.item(i, 2)
            keyword_item = self.tbl_rules.item(i, 3)
            
            cat1 = cat1_item.text() if cat1_item else ""
            cat2 = cat2_item.text() if cat2_item else "General"
            keyword = keyword_item.text() if keyword_item else ""
            
            if not all([cat1, keyword]):
                continue

            if rule_id_item and rule_id_item.text():
                conn.execute("UPDATE category_rules SET category_primary=?, category_secondary=?, keyword_trigger=? WHERE rule_id=?", (cat1, cat2, keyword, int(rule_id_item.text())))
            else:
                conn.execute("INSERT OR IGNORE INTO category_rules (category_primary, category_secondary, keyword_trigger) VALUES (?,?,?)", (cat1, cat2, keyword))

        conn.commit()
        conn.close()
        QMessageBox.information(self, "Guardado", "Configuración guardada.")
        self.accept()

class ScanOptionsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Opciones de Análisis")
        self.layout = QVBoxLayout(self)
        
        # Profundidad
        self.recursive_check = QCheckBox("Analizar subcarpetas (recursivo)"); self.recursive_check.setChecked(True)
        self.layout.addWidget(self.recursive_check)

        # Forzar re-análisis
        self.reanalyze_check = QCheckBox("Forzar re-análisis de todos los archivos (ignora estado 'pendiente')"); self.reanalyze_check.setChecked(False)
        self.layout.addWidget(self.reanalyze_check)

        # Filtros
        group = QGroupBox("Filtros de Archivo")
        form = QFormLayout()
        self.ext_include = QLineEdit("*.pdf, *.docx, *.txt"); form.addRow("Incluir extensiones:", self.ext_include)
        self.ext_exclude = QLineEdit("*.tmp, *.log"); form.addRow("Excluir extensiones:", self.ext_exclude)
        self.min_size = QSpinBox(); self.min_size.setRange(0, 100000); self.min_size.setSuffix(" KB"); form.addRow("Tamaño mínimo:", self.min_size)
        self.max_size = QSpinBox(); self.max_size.setRange(0, 100000); self.max_size.setSuffix(" MB"); form.addRow("Tamaño máximo:", self.max_size)
        self.mod_after = QDateEdit(); self.mod_after.setCalendarPopup(True); self.mod_after.setDate(QDate(2000,1,1)); form.addRow("Modificado después de:", self.mod_after)
        group.setLayout(form)
        self.layout.addWidget(group)

        # Botones
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.layout.addWidget(self.buttons)

    def get_options(self):
        return {
            "recursive": self.recursive_check.isChecked(),
            "reanalyze_all": self.reanalyze_check.isChecked(),
            "ext_include": [e.strip() for e in self.ext_include.text().split(',') if e.strip()],
            "ext_exclude": [e.strip() for e in self.ext_exclude.text().split(',') if e.strip()],
            "min_size_kb": self.min_size.value(),
            "max_size_mb": self.max_size.value(),
            "mod_after": self.mod_after.date().toPython()
        }

    @staticmethod
    def getScanOptions(parent=None):
        dialog = ScanOptionsDialog(parent)
        if dialog.exec():
            return dialog.get_options()
        return None

# --- APP ---
class ArchxpApp(QMainWindow):
    def __init__(self):
        super().__init__(); self.target_folder = ""
        self.setWindowTitle("Archxp.ai - Diagnostic v1.8")
        self.resize(1500, 950)
        self.db_path = os.path.join(os.getcwd(), "archxp_core.db")
        DatabaseManager(self.db_path).initialize_schema()
        self.db_manager = DatabaseManager(self.db_path) # <-- Instancia reutilizable
        self.logic = FolderLogic(DatabaseManager(self.db_path))
        self.target_folder = ""; self.all_selected = True
        self.init_ui(); self.apply_styles()

    def init_ui(self):
        main = QWidget(); self.setCentralWidget(main); lay = QHBoxLayout(main)
        
        # Layout principal con pestañas
        self.tabs = QTabWidget()
        main_view = QWidget()
        history_view = QWidget()
        self.tabs.addTab(main_view, "Análisis Principal")
        self.tabs.addTab(history_view, "Historial de Transacciones")
        lay.addWidget(self.tabs)

        # --- Pestaña Principal ---
        main_layout = QHBoxLayout(main_view)
        splitter = QSplitter(Qt.Horizontal)
        
        left_panel = QWidget(); l_lay = QVBoxLayout(left_panel)
        top = QHBoxLayout()
        self.btn_sel = QPushButton("📂 Carpeta"); self.btn_sel.clicked.connect(self.sel)
        self.btn_ana = QPushButton("🧠 Analizar"); self.btn_ana.clicked.connect(self.scan); self.btn_ana.setEnabled(False)
        self.btn_tgl = QPushButton("☑ Todo"); self.btn_tgl.clicked.connect(self.tog); self.btn_tgl.setEnabled(False)
        self.btn_set = QPushButton("⚙ Config"); self.btn_set.clicked.connect(self.conf)
        self.btn_sim = QPushButton("🔬 Simular"); self.btn_sim.setObjectName("SimulateButton"); self.btn_sim.clicked.connect(lambda: self.run_op(simulation=True)); self.btn_sim.setVisible(False)
        self.btn_run = QPushButton("⚡ EJECUTAR"); self.btn_run.clicked.connect(lambda: self.run_op(simulation=False)); self.btn_run.setVisible(False)
        self.btn_run.setStyleSheet(f"background-color: {CURRENT_THEME['success']}; color: white;")
        
        top.addWidget(self.btn_sel); top.addWidget(self.btn_ana); top.addWidget(self.btn_tgl); top.addWidget(self.btn_set); top.addStretch(); top.addWidget(self.btn_sim); top.addWidget(self.btn_run)
        l_lay.addLayout(top)

        # Vista de Árbol en lugar de tabla
        self.tree = QTreeWidget(); self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Archivo / Categoría", "Título Sugerido", "Conf.", "Acción", "Ruta Original"])
        self.tree.setColumnHidden(4, True) # Ocultar ruta original
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemClicked.connect(self.insp)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.open_context_menu)
        self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        
        # Panel inferior con la consola de diagnóstico
        bottom_panel = QSplitter(Qt.Vertical)
        bottom_panel.addWidget(self.tree)
        
        console_widget = QWidget()
        console_layout = QVBoxLayout(console_widget)
        console_layout.setContentsMargins(0,5,0,0)
        console_layout.addWidget(QLabel("📜 Consola de Diagnóstico en Tiempo Real"))
        self.console = QPlainTextEdit(); self.console.setReadOnly(True); self.console.setFont(QFont("Consolas", 8));
        console_layout.addWidget(self.console)
        bottom_panel.addWidget(console_widget)
        bottom_panel.setSizes([600, 200])
        l_lay.addWidget(bottom_panel)
        splitter.addWidget(left_panel)
        
        self.ins = QFrame(); self.ins.setObjectName("InspectorPanel"); self.ins.setFixedWidth(450)
        i_lay = QVBoxLayout(self.ins); i_lay.addWidget(QLabel("🔬 INSPECTOR"))
        self.lbl_f = QLabel("-"); self.lbl_f.setStyleSheet(f"color: {CURRENT_THEME['accent']}; font-weight: bold;"); i_lay.addWidget(self.lbl_f)
        
        # Dashboard de estadísticas
        stats_group = QGroupBox("Estadísticas del Análisis")
        stats_layout = QFormLayout()
        self.stat_total_files = QLabel("0"); stats_layout.addRow("Archivos a procesar:", self.stat_total_files)
        self.stat_total_size = QLabel("0 MB"); stats_layout.addRow("Espacio a organizar:", self.stat_total_size)
        self.stat_avg_conf = QLabel("0%"); stats_layout.addRow("Confianza promedio:", self.stat_avg_conf)
        stats_group.setLayout(stats_layout)
        i_lay.addWidget(stats_group)

        grp_n = QGroupBox("Top N-gramas (Diversos)"); self.lst_n = QTextEdit(); self.lst_n.setReadOnly(True); v=QVBoxLayout(); v.addWidget(self.lst_n); grp_n.setLayout(v); i_lay.addWidget(grp_n)
        grp_r = QGroupBox("Datos Ricos"); self.txt_r = QTextEdit(); self.txt_r.setReadOnly(True); self.txt_r.setMaximumHeight(100); v2=QVBoxLayout(); v2.addWidget(self.txt_r); grp_r.setLayout(v2); i_lay.addWidget(grp_r)
        
        i_lay.addStretch(); splitter.addWidget(self.ins); splitter.setSizes([1000, 450]); main_layout.addWidget(splitter)

        # --- Pestaña de Historial ---
        history_layout = QVBoxLayout(history_view)
        history_layout.addWidget(QLabel("Historial de operaciones de archivos. Selecciona una para deshacer."))
        self.tbl_history = QTableWidget()
        self.tbl_history.setColumnCount(5)
        self.tbl_history.setHorizontalHeaderLabels(["ID", "Operación", "Ruta Original", "Ruta Nueva", "Fecha"])
        self.tbl_history.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_history.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tbl_history.setColumnHidden(0, True)
        self.tbl_history.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_history.setEditTriggers(QTableWidget.NoEditTriggers)
        history_layout.addWidget(self.tbl_history)

        history_buttons = QHBoxLayout()
        btn_refresh_history = QPushButton("Refrescar Historial")
        btn_refresh_history.clicked.connect(self.load_history)
        btn_undo = QPushButton("Deshacer Operación Seleccionada")
        btn_undo.clicked.connect(self.undo_transaction)
        history_buttons.addWidget(btn_refresh_history)
        history_buttons.addWidget(btn_undo)
        history_layout.addLayout(history_buttons)

        self.tabs.currentChanged.connect(self.tab_changed)

    def apply_styles(self): 
        self.setStyleSheet(STYLESHEET)
        # Conectar el logger a la GUI
        handler = QtLogHandler(self)
        handler.setFormatter(log_format)
        logger.addHandler(handler)
        handler.new_record.connect(self.log)
        logger.info("GUI iniciada y logger conectado.")

    def tab_changed(self, index):
        if self.tabs.tabText(index) == "Historial de Transacciones":
            self.load_history()

    def log(self, m): self.console.appendPlainText(m)
    
    def sel(self):
        f = QFileDialog.getExistingDirectory(self, "Seleccionar Carpeta de Trabajo")
        if f:
            self.target_folder = f
            self.btn_ana.setEnabled(True)
            logger.info(f"Carpeta de trabajo seleccionada: {f}")
    
    def conf(self): 
        # Se pasa 'self' como parent para centrar la ventana
        SettingsDialog(self.db_path, self).exec()
    
    def scan(self):
        options = ScanOptionsDialog.getScanOptions(self)
        if not options:
            return

        self.btn_ana.setEnabled(False)
        self.btn_run.setVisible(False)
        self.btn_sim.setVisible(False)
        self.tree.clear()
        self.w = ScanWorker(self.target_folder, self.db_path, options)
        self.w.finished.connect(self.done)
        self.w.start()
    
    def done(self, stats, suggestions): # Recibir suggestions
        self.btn_ana.setEnabled(True)
        self.btn_tgl.setEnabled(True)
        self.fill(suggestions_cache=suggestions)
    
    def fill(self, suggestions_cache=None):
        conn = self.db_manager.get_connection(); cur = conn.cursor()
        self.tree.clear()

        cur.execute("""
            SELECT f.id, f.file_path, f.file_name, k.smart_metadata, k.inferred_title, k.embedding_blob
            FROM library_files f 
            LEFT JOIN knowledge_index k ON f.id=k.file_id 
            WHERE (k.is_gold_standard IS NULL OR k.is_gold_standard = 0) AND f.file_path LIKE ?
        """, (self.target_folder + '%',))
        rows = cur.fetchall()
        
        clustered_suggestions = suggestions_cache if suggestions_cache else {}

        # Agrupar por categoría para la vista de árbol
        grouped_by_cat = {}
        total_size = 0
        total_conf = 0

        for r in rows:
            # Ahora confiamos en que el clusterer nos da la sugerencia para cada archivo.
            res = clustered_suggestions.get(r['id'])
            if not res: continue
            cat_key = res['category']
            if cat_key not in grouped_by_cat:
                grouped_by_cat[cat_key] = []
            
            # La confianza ya no se calcula/almacena de la misma manera en v2.0. Usamos un placeholder.
            conf = 80 # Placeholder
            
            # El clusterer proporciona un título consistente para el grupo.
            inferred_title = res['title']
            
            # Extraer extensión original del archivo
            _, file_ext = os.path.splitext(r['file_path'])

            grouped_by_cat[cat_key].append({
                "id": r['id'], "file_name": r['file_name'], "file_path": r['file_path'],
                "new_name": inferred_title, "conf": conf, "meta": r['smart_metadata'],
                "file_ext": file_ext  # NUEVO: Guardar extensión original
            })
            
            try: total_size += os.path.getsize(r['file_path'])
            except: pass
            total_conf += conf

        # Poblar el árbol
        for cat, files in sorted(grouped_by_cat.items()):
            parent = QTreeWidgetItem(self.tree, [f"{cat} ({len(files)} archivos)"])
            parent.setFlags(parent.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
            parent.setCheckState(3, Qt.Checked)
            
            for f in files:
                child = QTreeWidgetItem(parent)
                child.setFlags(child.flags() | Qt.ItemIsEditable | Qt.ItemIsUserCheckable)
                child.setCheckState(3, Qt.Checked)
                child.setText(0, f['file_name'])
                child.setText(1, f['new_name'])
                child.setText(2, f"{f['conf']}%")
                child.setText(4, f['file_path']) # Ruta original oculta
                child.setData(0, Qt.UserRole, f) # Guardar todos los datos en el item

        self.tree.expandAll()
        conn.close()
        
        # Actualizar dashboard
        self.stat_total_files.setText(str(len(rows)))
        self.stat_total_size.setText(f"{total_size / (1024*1024):.2f} MB")
        self.stat_avg_conf.setText(f"{total_conf / len(rows):.1f}%" if rows else "0%")

        logger.info(f"Tabla actualizada. Mostrando {len(rows)} archivos pendientes de revisión.")
        if rows: self.btn_run.setVisible(True); self.btn_sim.setVisible(True)

    def insp(self, item):
        data = item.data(0, Qt.UserRole)
        if data: # Es un archivo (los padres no tienen data)
            meta_str = data.get('meta', '{}')
            self.lbl_f.setText(data.get('file_name'))
            try:
                meta = json.loads(meta_str)
                # Mostrar conceptos detectados por el motor semántico v2.0
                concepts = meta.get('detected_concepts', [])
                self.lst_n.setText("\n".join([f"• {s.title()}" for s in concepts]))
                
                # Mostrar entidades detectadas (NER)
                entities = meta.get('detected_entities', {})
                rich_text = []
                for label, items in entities.items():
                    if items: rich_text.append(f"{label}: {', '.join(items)}")
                self.txt_r.setText("\n".join(rich_text) if rich_text else "N/A")
            except: pass

    def open_context_menu(self, position):
        menu = QMenu()
        selected_items = self.tree.selectedItems()
        if not selected_items: return

        is_file = not selected_items[0].childCount()

        if is_file:
            menu.addAction("Abrir archivo").triggered.connect(lambda: os.startfile(selected_items[0].text(4)))
            menu.addAction("Abrir carpeta contenedora").triggered.connect(lambda: os.startfile(os.path.dirname(selected_items[0].text(4))))
            menu.addSeparator()
            menu.addAction("Ignorar este archivo (marcar como verificado)").triggered.connect(self.ignore_selected_files)
            menu.addAction("Restablecer sugerencia de título").triggered.connect(self.reset_suggestion)
        
        # Acción de edición en lote
        change_cat_action = menu.addAction("Cambiar categoría de destino...")
        change_cat_action.triggered.connect(self.bulk_change_category)

        menu.exec(self.tree.viewport().mapToGlobal(position))

    def ignore_selected_files(self):
        conn = self.db_manager.get_connection()
        for item in self.tree.selectedItems():
            if not item.childCount():
                data = item.data(0, Qt.UserRole)
                conn.execute("UPDATE knowledge_index SET is_gold_standard=1 WHERE file_id=?", (data['id'],))
                item.setHidden(True)
        conn.commit(); conn.close()
        logger.info(f"{len(self.tree.selectedItems())} archivos marcados para ser ignorados.")

    def reset_suggestion(self):
        for item in self.tree.selectedItems():
            if not item.childCount(): # Es un archivo
                data = item.data(0, Qt.UserRole)
                res = self.logic.suggest_organization(data['file_name'], data['meta'])
                # Esto es complejo, requiere mover el item en el árbol.
                # Por ahora, solo reseteamos el nombre del título.
                meta = json.loads(data['meta'])
                inferred_title = meta.get('inferred_title_proposal', res['new_name'])
                item.setText(1, inferred_title)
                logger.info(f"Sugerencia de título para '{data['file_name']}' reseteada.")

    def bulk_change_category(self):
        new_cat_text, ok = QLineEdit.getText(self, "Cambio de Categoría en Lote", "Nueva Categoría de Destino (Ej: Principal/Sub):")
        if ok and new_cat_text:
            selected_items = self.tree.selectedItems()
            
            # Encontrar o crear el nuevo nodo de categoría padre
            new_parent_item = None
            for i in range(self.tree.topLevelItemCount()):
                parent = self.tree.topLevelItem(i)
                if parent.text(0).startswith(new_cat_text):
                    new_parent_item = parent
                    break
            
            if not new_parent_item:
                new_parent_item = QTreeWidgetItem(self.tree, [f"{new_cat_text} (0 archivos)"])
                new_parent_item.setFlags(new_parent_item.flags() | Qt.ItemIsAutoTristate | Qt.ItemIsUserCheckable)
                new_parent_item.setCheckState(3, Qt.Checked)

            # Mover los items seleccionados
            for item in selected_items:
                if not item.childCount(): # Solo mover archivos
                    old_parent = item.parent()
                    old_parent.removeChild(item)
                    new_parent_item.addChild(item)
                    
                    # Actualizar contador de padres
                    old_parent.setText(0, f"{old_parent.text(0).split(' (')[0]} ({old_parent.childCount()} archivos)")
                    new_parent_item.setText(0, f"{new_parent_item.text(0).split(' (')[0]} ({new_parent_item.childCount()} archivos)")
            
            logger.info(f"{len(selected_items)} archivos movidos a la categoría '{new_cat_text}' en la vista.")

    def tog(self):
        self.all_selected = not self.all_selected
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            cat_item = root.child(i)
            new_state = Qt.Checked if self.all_selected else Qt.Unchecked
            cat_item.setCheckState(3, new_state)
            for j in range(cat_item.childCount()):
                cat_item.child(j).setCheckState(3, new_state)
    
    def run_op(self, simulation=False):
        tasks = []
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            cat_item = root.child(i)
            for j in range(cat_item.childCount()):
                file_item = cat_item.child(j)
                if file_item.checkState(3) == Qt.Checked:
                    data = file_item.data(0, Qt.UserRole)
                    meta = json.loads(data.get('meta', '{}') or '{}')
                    ngrams = meta.get('detected_concepts', []) # Usar los nuevos conceptos semánticos
                    
                    # Obtener título sin extensión y agregar la extensión original
                    suggested_title = file_item.text(1)  # Título (puede ser editado)
                    file_ext = data.get('file_ext', '')  # Extensión original (.docx, .pdf, etc)
                    final_name = suggested_title + file_ext if file_ext else suggested_title
                    
                    task = {
                        "file_id": data['id'],
                        "src": data['file_path'],
                        "target_folder": cat_item.text(0).split(' (')[0], # Categoría del padre
                        "new_name": final_name,  # Título CON extensión
                        "ngrams": ngrams
                    }
                    tasks.append(task)

        if not tasks: return
        action_verb = "simular" if simulation else "procesar"
        if QMessageBox.question(self, "Confirmar", f"¿{action_verb.title()} {len(tasks)} archivos?", QMessageBox.Yes|QMessageBox.No) == QMessageBox.Yes:
            self.btn_run.setEnabled(False); self.btn_sim.setEnabled(False)
            self.ew = ExecutionWorker(tasks, self.target_folder, self.db_path, simulation)
            self.ew.log_signal.connect(lambda msg: logger.info(f"EJECUCIÓN: {msg}"))
            self.ew.finished_signal.connect(lambda: [self.scan() if not simulation else None, self.btn_run.setEnabled(True), self.btn_sim.setEnabled(True)])
            self.ew.start()

    def load_history(self):
        self.tbl_history.setRowCount(0)
        conn = self.db_manager.get_connection()
        rows = conn.execute("SELECT trans_id, operation_type, original_path, new_path, timestamp FROM Transactions ORDER BY timestamp DESC LIMIT 500").fetchall()
        self.tbl_history.setRowCount(len(rows))
        for i, r in enumerate(rows):
            self.tbl_history.setItem(i, 0, QTableWidgetItem(str(r['trans_id'])))
            self.tbl_history.setItem(i, 1, QTableWidgetItem(r['operation_type']))
            self.tbl_history.setItem(i, 2, QTableWidgetItem(r['original_path']))
            self.tbl_history.setItem(i, 3, QTableWidgetItem(r['new_path']))
            self.tbl_history.setItem(i, 4, QTableWidgetItem(r['timestamp']))
        conn.close()

    def undo_transaction(self):
        selected_rows = self.tbl_history.selectionModel().selectedRows()
        if not selected_rows: return
        
        row_idx = selected_rows[0].row()
        trans_id = int(self.tbl_history.item(row_idx, 0).text())
        original_path = self.tbl_history.item(row_idx, 2).text()
        new_path = self.tbl_history.item(row_idx, 3).text()

        if QMessageBox.question(self, "Confirmar Deshacer", f"¿Mover '{os.path.basename(new_path)}' de vuelta a '{os.path.dirname(original_path)}'?", QMessageBox.Yes|QMessageBox.No) != QMessageBox.Yes:
            return

        fm = FileManager(self.db_path)
        success, msg = fm.undo_move(trans_id, new_path, original_path)
        if success:
            QMessageBox.information(self, "Éxito", "La operación se ha deshecho correctamente.")
            self.load_history()
        else:
            QMessageBox.critical(self, "Error", f"No se pudo deshacer la operación: {msg}")
if __name__ == "__main__": app = QApplication(sys.argv); window = ArchxpApp(); window.show(); sys.exit(app.exec())