from pathlib import Path

COVER_SIZE = 240        # pixels of every cover image: the biggest the grids show
GRID_COVER = 180        # the grids' cover size until changed with Ctrl + mouse wheel
GRID_COVER_MIN = 100
GRID_COVER_STEP = 20
HEADER_COVER = 132
BACKGROUND = "#16161A"
ORANGE = "#D9822B"
TEXT = "#E6E1D8"
MUTED = "#8F8A80"
LINK = "#C9A27A"
PANEL = "#1C1C21"
EXCLUDED = "#5E5A54"
ARROW = (Path(__file__).resolve().parent.parent / "assets" / "arrow-down.svg").as_posix()

STYLESHEET = f"""
QMainWindow, QSplitter, QStackedWidget, QWidget#page {{ background: {BACKGROUND}; }}
QLabel {{ color: #E6E1D8; }}
QLabel#title {{ font-size: 22px; font-weight: bold; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 13px; }}
QLabel#sync_status {{ color: {MUTED}; font-size: 11px; padding: 0 4px; }}
QLabel#help {{ color: {MUTED}; font-size: 11px; }}
QLabel#badge {{ background: {ORANGE}; color: {BACKGROUND}; border-radius: 9px; padding: 2px 8px; font-weight: bold; }}
QLabel#toast {{ background: #26262D; color: {TEXT}; border: 1px solid {ORANGE}; border-radius: 8px;
               padding: 9px 16px; font-size: 13px; }}
QDialog QCheckBox {{ color: {TEXT}; padding: 2px 0; }}
QLabel#section {{ color: #6E6A62; font-size: 11px; font-weight: bold; padding: 14px 10px 4px 10px; }}
QPushButton#back {{ background: transparent; color: {MUTED}; padding: 2px 0; text-align: left; }}
QPushButton#back:hover {{ background: transparent; color: {ORANGE}; }}
QPushButton#primary {{ background: {ORANGE}; color: {BACKGROUND}; font-weight: bold; padding: 7px 16px;
                       border-radius: 14px; }}
QPushButton#primary:hover {{ background: #E8963F; color: {BACKGROUND}; }}
QPushButton#secondary {{ background: transparent; color: {TEXT}; padding: 6px 14px; border-radius: 14px;
                         border: 1px solid #3A3A42; }}
QPushButton#secondary:hover {{ border-color: {ORANGE}; color: {ORANGE}; background: transparent; }}
QListWidget {{ background: transparent; color: #E6E1D8; border: none; outline: none; }}
QListWidget#panel, QWidget#panel_footer {{ background: #1C1C21; }}
QListWidget::item {{ padding: 6px; border-radius: 4px; }}
QListWidget::item:hover {{ background: #26262D; }}
QListWidget::item:selected {{ background: #3A2A1A; color: {ORANGE}; }}
QPushButton {{ background: #26262D; color: #E6E1D8; border: none; padding: 8px 12px; border-radius: 4px; }}
QPushButton:hover {{ background: #3A2A1A; color: {ORANGE}; }}
QPushButton:disabled {{ color: #5E5A54; }}
QTableWidget {{ background: transparent; color: #E6E1D8; border: none; gridline-color: transparent;
               alternate-background-color: #1A1A1F; selection-background-color: #3A2A1A;
               selection-color: {ORANGE}; }}
QHeaderView::section {{ background: {BACKGROUND}; color: #8F8A80; border: none;
                        border-bottom: 1px solid #2A2A30; padding: 6px; }}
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
QSlider::groove:vertical {{ width: 4px; background: #333; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {ORANGE}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {TEXT}; height: 12px; margin: 0 -5px; border-radius: 6px; }}
QSlider::add-page:vertical:disabled {{ background: #4A4038; }}
QSlider::handle:vertical:disabled {{ background: #6E6A62; }}
QSlider::sub-page:horizontal:disabled {{ background: #4A4038; }}
QSlider::handle:horizontal:disabled {{ background: #6E6A62; }}
QPushButton#ctl {{ background: transparent; padding: 6px 10px; }}
QPushButton#ctl:hover {{ background: #26262D; }}
QPushButton#ctl:checked {{ background: #3A2A1A; color: {ORANGE}; }}
QPushButton#play {{ background: {ORANGE}; color: #16161A; border-radius: 18px;
                   min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; padding: 0; }}
QPushButton#play:hover {{ background: #E8963F; color: #16161A; }}
QSlider::groove:horizontal {{ height: 4px; background: #333; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ORANGE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #E6E1D8; width: 12px; margin: -4px 0; border-radius: 6px; }}
QComboBox {{ background: #26262D; color: #E6E1D8; border: none; padding: 6px 10px; border-radius: 4px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({ARROW}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: #1C1C21; color: #E6E1D8;
                              selection-background-color: #3A2A1A; selection-color: {ORANGE}; }}
QDockWidget {{ color: #8F8A80; }}
QDockWidget::title {{ background: #1C1C21; padding: 10px; text-align: left; }}
QListWidget#queue {{ background: #1C1C21; }}
QCheckBox {{ color: #8F8A80; padding: 6px 8px; }}
QMenu {{ background: #1C1C21; color: #E6E1D8; border: 1px solid #333; }}
QMenu::item {{ padding: 6px 22px 6px 14px; }}
QMenu::item:selected {{ background: #3A2A1A; color: {ORANGE}; }}
QMenu::item:disabled {{ color: #5E5A54; }}
QMenu::separator {{ height: 1px; background: #2A2A30; margin: 4px 8px; }}
QToolTip {{ background: #26262D; color: {TEXT}; border: 1px solid #3A3A42; padding: 4px 6px; }}
QDialog, QMessageBox, QInputDialog {{ background: {PANEL}; }}
QLineEdit {{ background: #26262D; color: {TEXT}; border: 1px solid #3A3A42; border-radius: 4px;
             padding: 6px; selection-background-color: #3A2A1A; selection-color: {ORANGE}; }}
QLineEdit:focus {{ border-color: {ORANGE}; }}
QLineEdit#search {{ background: #16161A; border-color: #2A2A30; border-radius: 15px; padding: 5px 8px; }}
QLineEdit#search:focus {{ border-color: {ORANGE}; }}
QSplitter::handle {{ background: #222228; width: 1px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #33333B; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 30px; }}
QScrollBar::handle:horizontal {{ min-width: 30px; }}
QScrollBar::handle:hover {{ background: #4A4038; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def format_duration(seconds):
    if not seconds:
        return ""
    h, rest = divmod(int(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
