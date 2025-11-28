# -*- coding: utf-8 -*-
"""
INTERFAZ GRÁFICA MAESTRA - ARCHXP.AI (v1.8 - DIAGNOSTICS)
--------------------------------------------------
Correcciones:
- Ventana de Configuración modal (QDialog) para asegurar funcionamiento.
- Integración con Motor Diverso.
- Consola de diagnóstico en tiempo real.
"""

import sys, os, json, winreg, logging
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFileDialog, QTableWidget, QTableWidgetItem, QProgressBar, QTextEdit, QHeaderView, QFrame, QCheckBox, QSplitter, QLineEdit, QMessageBox, QGroupBox, QFormLayout, QTabWidget, QPlainTextEdit, QDialog)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QFont, QColor

from archxp_ingestor import IngestionManager
from archxp_fileops import FileManager
from archxp_schema import DatabaseManager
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
QMainWindow {{ background-color: {CURRENT_THEME['bg_main']}; color: {CURRENT_THEME['text_main']}; }}
QWidget {{ font-family: 'Segoe UI', sans-serif; font-size: 10pt; color: {CURRENT_THEME['text_main']}; }}
QFrame#InspectorPanel {{ background-color: {CURRENT_THEME['bg_panel']}; border-left: 1px solid {CURRENT_THEME['border']}; }}
QTableWidget {{ background-color: {CURRENT_THEME['bg_main']}; gridline-color: {CURRENT_THEME['border']}; border: none; alternate-background-color: {CURRENT_THEME['table_alt']}; }}
QHeaderView::section {{ background-color: {CURRENT_THEME['bg_panel']}; padding: 6px; border: none; border-bottom: 2px solid {CURRENT_THEME['accent']}; font-weight: bold; }}
QTextEdit, QLineEdit, QPlainTextEdit {{ background-color: {CURRENT_THEME['bg_main']}; border: 1px solid {CURRENT_THEME['border']}; color: {CURRENT_THEME['text_main']}; font-family: Consolas; }}
QPushButton {{ background-color: {CURRENT_THEME['accent']}; border: none; padding: 8px 16px; border-radius: 4px; color: white; font-weight: 600; }}
QPushButton:hover {{ background-color: {CURRENT_THEME['accent_hover']}; }}
QGroupBox {{ border: 1px solid {CURRENT_THEME['border']}; margin-top: 10px; font-weight: bold; color: {CURRENT_THEME['accent']}; }}
QTabWidget::pane {{ border: 1px solid {CURRENT_THEME['border']}; }}
QTabBar::tab {{ background: {CURRENT_THEME['bg_panel']}; color: {CURRENT_THEME['text_main']}; padding: 8px 12px; }}
QTabBar::tab:selected {{ background: {CURRENT_THEME['accent']}; color: white; }}
"""

class ScanWorker(QThread):
    finished = Signal(dict)
    def __init__(self, f, db): super().__init__(); self.f=f; self.db=db
    def run(self):
        try:
            ingestor = IngestionManager(self.db)
            logger.info(f"🚀 Iniciando Scan Inteligente en: {self.f}")
            ingestor.scan_directory(self.f)
            self.finished.emit(ingestor.stats)
        except Exception as e: self.progress.emit(f"❌ {e}")

class ExecutionWorker(QThread):
    log_signal = Signal(str); finished_signal = Signal(int)
    def __init__(self, tasks, base, db): 
        super().__init__()
        self.tasks=tasks
        self.base=base
        self.db_path=db
        # Instancias propias para el hilo
        self.file_ops = None
        self.db_manager = None
        self.brain = CognitiveGraph(self.db_manager)

    def run(self):
        self.db_manager = DatabaseManager(self.db_path)
        self.file_ops = FileManager(self.db_path)
        self.brain = CognitiveGraph(self.db_manager)
        cnt = 0; conn = self.db_manager.get_connection()
        for t in self.tasks:
            full = os.path.join(self.base, t['target_folder'])
            ok, msg, _ = self.file_ops.safe_move_file(t['file_id'], t['src'], full, t['new_name'])
            if ok:
                self.log_signal.emit(f"✔ OK: {os.path.basename(t['src'])}")
                cnt += 1
                
                # --- APRENDIZAJE POR CONFIRMACIÓN (v2.0) ---
                # Cualquier acción confirmada por el usuario es un refuerzo positivo.
                # Usamos learn_from_correction para dar un impulso fuerte y directo.
                logger.info(f"Reforzando aprendizaje para file_id {t['file_id']}. Categoría confirmada: {t['target_folder'].split(os.sep)[0]}")
                self.brain.learn_from_correction(t['ngrams'], t['target_folder'].split(os.sep)[0])

                conn.execute("UPDATE knowledge_index SET is_gold_standard=1, inferred_title=?, inferred_category=? WHERE file_id=?", (t['new_name'], t['target_folder'], t['file_id'])) # Marcado como verificado
                conn.commit()
            else: self.log_signal.emit(f"❌ {msg}")
        conn.close(); self.file_ops.prune_empty_folders(self.base); self.finished_signal.emit(cnt)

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
        self.chk_prune = QCheckBox("Eliminar carpetas vacías"); self.chk_prune.setChecked(self.settings.get('pruning_enabled')=='1')
        l1.addRow("Ignorar Carpetas:", self.inp_ign)
        l1.addRow("Higiene:", self.chk_prune)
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
        self.tbl_rules = QTableWidget()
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

    def load_rules_to_table(self):
        conn = self.db.get_connection()
        rules = conn.execute("SELECT rule_id, category_primary, category_secondary, keyword_trigger FROM category_rules ORDER BY category_primary").fetchall()
        self.tbl_rules.setRowCount(len(rules))
        for i, rule in enumerate(rules):
            self.tbl_rules.setItem(i, 0, QTableWidgetItem(str(rule['rule_id'])))
            self.tbl_rules.setItem(i, 1, QTableWidgetItem(rule['category_primary']))
            self.tbl_rules.setItem(i, 2, QTableWidgetItem(rule['category_secondary']))
            self.tbl_rules.setItem(i, 3, QTableWidgetItem(rule['keyword_trigger']))
        conn.close()

    def add_rule(self):
        row_count = self.tbl_rules.rowCount()
        self.tbl_rules.insertRow(row_count)

    def delete_rule(self):
        current_row = self.tbl_rules.currentRow()
        if current_row < 0: return
        if QMessageBox.question(self, "Confirmar", "¿Eliminar esta regla?", QMessageBox.Yes|QMessageBox.No) == QMessageBox.Yes:
            rule_id_item = self.tbl_rules.item(current_row, 0)
            if rule_id_item: # Si tiene ID, borrar de la DB
                conn = self.db.get_connection()
                conn.execute("DELETE FROM category_rules WHERE rule_id = ?", (int(rule_id_item.text()),))
                conn.commit()
                conn.close()
            self.tbl_rules.removeRow(current_row)

    def save(self):
        conn = self.db.get_connection()
        conn.execute("UPDATE app_settings SET value=? WHERE key='ignore_list'", (self.inp_ign.text(),))
        conn.execute("UPDATE app_settings SET value=? WHERE key='pruning_enabled'", ('1' if self.chk_prune.isChecked() else '0',))
        clean_stops = ",".join([s.strip() for s in self.txt_stop.toPlainText().replace('\n', ',').split(',') if s.strip()])
        conn.execute("UPDATE app_settings SET value=? WHERE key='stopwords_list'", (clean_stops,))

        # Guardar cambios en las reglas
        for i in range(self.tbl_rules.rowCount()):
            rule_id = self.tbl_rules.item(i, 0)
            cat1 = self.tbl_rules.item(i, 1).text()
            cat2 = self.tbl_rules.item(i, 2).text()
            keyword = self.tbl_rules.item(i, 3).text()
            if not all([cat1, keyword]): continue # Campos obligatorios

            if rule_id: # Actualizar existente
                conn.execute("UPDATE category_rules SET category_primary=?, category_secondary=?, keyword_trigger=? WHERE rule_id=?", (cat1, cat2, keyword, int(rule_id.text())))
            else: # Insertar nueva
                conn.execute("INSERT OR IGNORE INTO category_rules (category_primary, category_secondary, keyword_trigger) VALUES (?,?,?)", (cat1, cat2, keyword))

        conn.commit(); conn.close()
        QMessageBox.information(self, "Guardado", "Configuración guardada.")
        self.accept()

# --- APP ---
class ArchxpApp(QMainWindow):
    def __init__(self):
        super().__init__()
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
        splitter = QSplitter(Qt.Horizontal)
        
        left = QWidget(); l_lay = QVBoxLayout(left)
        top = QHBoxLayout()
        self.btn_sel = QPushButton("📂 Carpeta"); self.btn_sel.clicked.connect(self.sel)
        self.btn_ana = QPushButton("🧠 Analizar"); self.btn_ana.clicked.connect(self.scan); self.btn_ana.setEnabled(False)
        self.btn_tgl = QPushButton("☑ Todo"); self.btn_tgl.clicked.connect(self.tog); self.btn_tgl.setEnabled(False)
        self.btn_set = QPushButton("⚙ Config"); self.btn_set.clicked.connect(self.conf)
        self.btn_run = QPushButton("⚡ EJECUTAR"); self.btn_run.clicked.connect(self.run_op); self.btn_run.setVisible(False)
        self.btn_run.setStyleSheet(f"background-color: {CURRENT_THEME['success']}; color: white;")
        
        top.addWidget(self.btn_sel); top.addWidget(self.btn_ana); top.addWidget(self.btn_tgl); top.addWidget(self.btn_set); top.addStretch(); top.addWidget(self.btn_run)
        l_lay.addLayout(top)
        
        self.tbl = QTableWidget(); self.tbl.setColumnCount(7)
        self.tbl.setHorizontalHeaderLabels(["ID", "Original", "Cat (Edit)", "Título (Edit)", "Conf.", "Acción", "Meta"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch); self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tbl.hideColumn(0); self.tbl.hideColumn(6); self.tbl.setAlternatingRowColors(True)
        self.tbl.itemClicked.connect(self.insp)
        
        # Panel inferior con la consola de diagnóstico
        bottom_panel = QSplitter(Qt.Vertical)
        bottom_panel.addWidget(self.tbl)
        
        console_widget = QWidget()
        console_layout = QVBoxLayout(console_widget)
        console_layout.setContentsMargins(0,5,0,0)
        console_layout.addWidget(QLabel("📜 Consola de Diagnóstico en Tiempo Real"))
        self.console = QPlainTextEdit(); self.console.setReadOnly(True); self.console.setFont(QFont("Consolas", 9));
        console_layout.addWidget(self.console)
        bottom_panel.addWidget(console_widget)
        bottom_panel.setSizes([600, 200])
        l_lay.addWidget(bottom_panel)
        splitter.addWidget(left)
        
        self.ins = QFrame(); self.ins.setObjectName("InspectorPanel"); self.ins.setFixedWidth(450)
        i_lay = QVBoxLayout(self.ins); i_lay.addWidget(QLabel("🔬 INSPECTOR"))
        self.lbl_f = QLabel("-"); self.lbl_f.setStyleSheet(f"color: {CURRENT_THEME['accent']}; font-weight: bold;"); i_lay.addWidget(self.lbl_f)
        i_lay.addWidget(QLabel("Confianza:")); self.bar = QProgressBar(); self.bar.setTextVisible(True); i_lay.addWidget(self.bar)
        
        grp_n = QGroupBox("Top N-gramas (Diversos)"); self.lst_n = QTextEdit(); self.lst_n.setReadOnly(True); v=QVBoxLayout(); v.addWidget(self.lst_n); grp_n.setLayout(v); i_lay.addWidget(grp_n)
        grp_r = QGroupBox("Datos Ricos"); self.txt_r = QTextEdit(); self.txt_r.setReadOnly(True); self.txt_r.setMaximumHeight(100); v2=QVBoxLayout(); v2.addWidget(self.txt_r); grp_r.setLayout(v2); i_lay.addWidget(grp_r)
        
        i_lay.addStretch(); splitter.addWidget(self.ins); splitter.setSizes([1000, 450]); lay.addWidget(splitter)

    def apply_styles(self): 
        self.setStyleSheet(STYLESHEET)
        # Conectar el logger a la GUI
        handler = QtLogHandler(self)
        handler.setFormatter(log_format)
        logger.addHandler(handler)
        handler.new_record.connect(self.log)
        logger.info("GUI iniciada y logger conectado.")

    def log(self, m): self.console.appendPlainText(m)
    
    def sel(self): 
        f = QFileDialog.getExistingDirectory(self, "Sel"); 
        if f: self.target_folder=f; self.btn_ana.setEnabled(True); logger.info(f"Carpeta de trabajo seleccionada: {f}")
    
    def conf(self): 
        # Se pasa 'self' como parent para centrar la ventana
        SettingsDialog(self.db_path, self).exec()
    
    def scan(self): 
        self.btn_ana.setEnabled(False); self.btn_run.setVisible(False); self.tbl.setRowCount(0)
        self.w = ScanWorker(self.target_folder, self.db_path); self.w.finished.connect(self.done); self.w.start()
    
    def done(self, s): self.btn_ana.setEnabled(True); self.btn_tgl.setEnabled(True); self.fill()
    
    def fill(self):
        conn = self.db_manager.get_connection(); cur = conn.cursor()
        # 1. Obtener todos los documentos pendientes
        cur.execute("""
            SELECT f.id, f.file_path, f.file_name, k.smart_metadata, k.minhash_signature
            FROM library_files f 
            LEFT JOIN knowledge_index k ON f.id=k.file_id 
            WHERE (k.is_gold_standard IS NULL OR k.is_gold_standard = 0) AND f.file_path LIKE ?
        """, (self.target_folder + '%',))
        rows = cur.fetchall()
        
        # 2. --- ANÁLISIS GLOBAL POR CLUSTERING ---
        # El clusterer nos dará sugerencias consistentes para grupos de archivos.
        clusterer = DocumentClusterer(self.db_manager)
        clustered_suggestions = clusterer.generate_clustered_suggestions(rows)

        self.tbl.setRowCount(len(rows))
        for i, r in enumerate(rows):
            # 3. Usar la sugerencia del clúster si existe, si no, la individual
            suggestion = clustered_suggestions.get(r['id'])
            if suggestion:
                res = suggestion
            else: # Fallback por si un archivo no entró en el clustering
                res = self.logic.suggest_organization(r['file_name'], r['smart_metadata'])

            tgt, name = res['target_folder'], res['new_name']
            meta = json.loads(r['smart_metadata'] or "{}"); sc = meta.get('identity', {}).get('confidence_score', 0)
            conf, bg = f"{sc}%", QColor(CURRENT_THEME['bg_main'])
            
            self.tbl.setItem(i,0,QTableWidgetItem(str(r['id'])))
            it_path = QTableWidgetItem(r['file_name']); it_path.setData(Qt.UserRole, r['file_path']); self.tbl.setItem(i,1,it_path)
            it_c = QTableWidgetItem(tgt); it_c.setBackground(bg); it_c.setData(Qt.UserRole, tgt); self.tbl.setItem(i,2,it_c) # Guardar sugerencia original
            it_n = QTableWidgetItem(name); it_n.setBackground(bg); self.tbl.setItem(i,3,it_n)
            self.tbl.setItem(i,4,QTableWidgetItem(conf))
            cw = QWidget(); chk = QCheckBox(); chk.setChecked(True); hl = QHBoxLayout(cw); hl.addWidget(chk); hl.setAlignment(Qt.AlignCenter); hl.setContentsMargins(0,0,0,0); self.tbl.setCellWidget(i,5,cw)
            self.tbl.setItem(i,6,QTableWidgetItem(r['smart_metadata']))
        conn.close()
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch); self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        logger.info(f"Tabla actualizada. Mostrando {len(rows)} archivos pendientes de revisión.")
        if rows: self.btn_run.setVisible(True)

    def insp(self, item):
        row = item.row(); meta = self.tbl.item(row, 6).text(); self.lbl_f.setText(self.tbl.item(row, 1).text())
        try:
            m = json.loads(meta); ctx = m.get('context_learning', {})
            self.bar.setValue(m.get('identity', {}).get('confidence_score', 0))
            self.lst_n.setText("\n".join([f"• {s}" for s in m.get('fingerprint', {}).get('shingle_samples', [])]))
            rich = ctx.get('rich_data', {})
            self.txt_r.setText(f"Años: {rich.get('years')}\nEmails: {rich.get('emails')}")
        except: pass

    def tog(self): self.all_selected = not self.all_selected; [self.tbl.cellWidget(i,5).findChild(QCheckBox).setChecked(self.all_selected) for i in range(self.tbl.rowCount())]
    
    def run_op(self):
        tasks = []
        for i in range(self.tbl.rowCount()):
            if self.tbl.cellWidget(i,5).findChild(QCheckBox).isChecked():
                # Comprobar si el usuario editó la categoría
                original_category = self.tbl.item(i,2).data(Qt.UserRole) # Recuperar sugerencia original
                current_category = self.tbl.item(i,2).text()
                was_edited = original_category != current_category
                
                # Extraer ngrams para el aprendizaje
                meta = json.loads(self.tbl.item(i,6).text() or '{}')
                ngrams = meta.get('context_learning', {}).get('top_50_ngrams', [])

                tasks.append({
                    "file_id": int(self.tbl.item(i,0).text()),
                    # Usamos la ruta completa desde la DB para evitar problemas con subcarpetas
                    # El `item(i,1)` solo tiene el nombre del archivo, no su ruta relativa.
                    "src": self.tbl.item(i,1).data(Qt.UserRole),
                    "target_folder": current_category, "new_name": self.tbl.item(i,3).text(),
                    "was_edited": was_edited, "ngrams": ngrams
                })
        if not tasks: return
        if QMessageBox.question(self, "Confirmar", f"¿Procesar {len(tasks)}?", QMessageBox.Yes|QMessageBox.No) == QMessageBox.Yes:
            self.btn_run.setEnabled(False)
            self.ew = ExecutionWorker(tasks, self.target_folder, self.db_path); self.ew.log_signal.connect(lambda msg: logger.info(f"EJECUCIÓN: {msg}")); self.ew.finished_signal.connect(lambda: [self.scan(), self.btn_run.setEnabled(True)]); self.ew.start()

if __name__ == "__main__": app = QApplication(sys.argv); window = ArchxpApp(); window.show(); sys.exit(app.exec())