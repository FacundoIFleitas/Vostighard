COVER_SIZE = 180
BACKGROUND = "#16161A"
ORANGE = "#D9822B"
TEXT = "#E6E1D8"
MUTED = "#8F8A80"
LINK = "#C9A27A"
PANEL = "#1C1C21"
EXCLUDED = "#5E5A54"

STYLESHEET = f"""
QMainWindow, QSplitter, QStackedWidget, QWidget#page {{ background: {BACKGROUND}; }}
QLabel {{ color: #E6E1D8; }}
QLabel#title {{ font-size: 20px; font-weight: bold; }}
QListWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none; }}
QListWidget#panel {{ background: #1C1C21; }}
QListWidget::item {{ padding: 6px; }}
QListWidget::item:hover {{ background: #26262D; }}
QListWidget::item:selected {{ background: #3A2A1A; color: {ORANGE}; }}
QPushButton {{ background: #26262D; color: #E6E1D8; border: none; padding: 8px 12px; border-radius: 4px; }}
QPushButton:hover {{ background: #3A2A1A; color: {ORANGE}; }}
QTableWidget {{ background: transparent; color: #E6E1D8; border: none; gridline-color: transparent;
               alternate-background-color: #1A1A1F; selection-background-color: #3A2A1A;
               selection-color: {ORANGE}; }}
QHeaderView::section {{ background: {BACKGROUND}; color: #8F8A80; border: none; padding: 6px; }}
QTreeWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none;
              alternate-background-color: #1A1A1F; }}
QTreeWidget::item {{ padding: 4px; }}
QTreeWidget::item:hover {{ background: #26262D; }}
QTreeWidget::item:selected {{ background: #3A2A1A; color: {ORANGE}; }}
QWidget#player_bar {{ background: #1C1C21; border-top: 1px solid #2A2A30; }}
QLabel#np_title {{ font-size: 14px; font-weight: bold; }}
QLabel#np_sub, QLabel#time {{ color: #8F8A80; }}
QLabel#np_format {{ color: #6E6A62; font-size: 11px; }}
QPushButton#toggle {{ background: transparent; color: #6E6A62; font-size: 11px; padding: 4px 8px;
                      border: 1px solid #2A2A30; border-radius: 4px; }}
QPushButton#toggle:checked {{ color: {ORANGE}; border-color: {ORANGE}; }}
QSlider::sub-page:horizontal:disabled {{ background: #4A4038; }}
QSlider::handle:horizontal:disabled {{ background: #6E6A62; }}
QPushButton#ctl {{ background: transparent; font-size: 15px; padding: 6px 10px; }}
QPushButton#play {{ background: {ORANGE}; color: #16161A; font-size: 15px; border-radius: 18px;
                   min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; padding: 0; }}
QPushButton#play:hover {{ background: #E8963F; color: #16161A; }}
QSlider::groove:horizontal {{ height: 4px; background: #333; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ORANGE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #E6E1D8; width: 12px; margin: -4px 0; border-radius: 6px; }}
QComboBox {{ background: #26262D; color: #E6E1D8; border: none; padding: 6px 10px; border-radius: 4px; }}
QComboBox QAbstractItemView {{ background: #1C1C21; color: #E6E1D8;
                              selection-background-color: #3A2A1A; selection-color: {ORANGE}; }}
QDockWidget {{ color: #8F8A80; }}
QDockWidget::title {{ background: #1C1C21; padding: 8px; }}
QListWidget#queue {{ background: #1C1C21; }}
QCheckBox {{ color: #8F8A80; padding: 6px 8px; }}
QMenu {{ background: #1C1C21; color: #E6E1D8; border: 1px solid #333; }}
QMenu::item:selected {{ background: #3A2A1A; color: {ORANGE}; }}
"""


def format_duration(seconds):
    if not seconds:
        return ""
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"
