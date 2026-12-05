"""Colores, tamaños y hoja de estilo de la interfaz."""

TAM = 180
FONDO = "#16161A"
NARANJA = "#D9822B"

ESTILO = f"""
QMainWindow, QSplitter, QStackedWidget, QWidget#pagina {{ background: {FONDO}; }}
QLabel {{ color: #E6E1D8; }}
QLabel#titulo {{ font-size: 20px; font-weight: bold; }}
QListWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none; }}
QListWidget#panel {{ background: #1C1C21; }}
QListWidget::item {{ padding: 6px; }}
QListWidget::item:hover {{ background: #26262D; }}
QListWidget::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
QPushButton {{ background: #26262D; color: #E6E1D8; border: none; padding: 8px 12px; border-radius: 4px; }}
QPushButton:hover {{ background: #3A2A1A; color: {NARANJA}; }}
QTableWidget {{ background: transparent; color: #E6E1D8; border: none; gridline-color: transparent;
               alternate-background-color: #1A1A1F; selection-background-color: #3A2A1A;
               selection-color: {NARANJA}; }}
QHeaderView::section {{ background: {FONDO}; color: #8F8A80; border: none; padding: 6px; }}
QTreeWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none;
              alternate-background-color: #1A1A1F; }}
QTreeWidget::item {{ padding: 4px; }}
QTreeWidget::item:hover {{ background: #26262D; }}
QTreeWidget::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
QWidget#barra {{ background: #1C1C21; border-top: 1px solid #2A2A30; }}
QLabel#np_titulo {{ font-size: 14px; font-weight: bold; }}
QLabel#np_sub, QLabel#tiempo {{ color: #8F8A80; }}
QPushButton#ctl {{ background: transparent; font-size: 15px; padding: 6px 10px; }}
QPushButton#play {{ background: {NARANJA}; color: #16161A; font-size: 15px; border-radius: 18px;
                   min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; padding: 0; }}
QPushButton#play:hover {{ background: #E8963F; color: #16161A; }}
QSlider::groove:horizontal {{ height: 4px; background: #333; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {NARANJA}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #E6E1D8; width: 12px; margin: -4px 0; border-radius: 6px; }}
QComboBox {{ background: #26262D; color: #E6E1D8; border: none; padding: 6px 10px; border-radius: 4px; }}
QComboBox QAbstractItemView {{ background: #1C1C21; color: #E6E1D8;
                              selection-background-color: #3A2A1A; selection-color: {NARANJA}; }}
QDockWidget {{ color: #8F8A80; }}
QDockWidget::title {{ background: #1C1C21; padding: 8px; }}
QListWidget#cola {{ background: #1C1C21; }}
QCheckBox {{ color: #8F8A80; padding: 6px 8px; }}
QMenu {{ background: #1C1C21; color: #E6E1D8; border: 1px solid #333; }}
QMenu::item:selected {{ background: #3A2A1A; color: {NARANJA}; }}
"""


def fmt_duracion(seg):
    if not seg:
        return ""
    m, s = divmod(int(seg), 60)
    return f"{m}:{s:02d}"
