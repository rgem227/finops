from __future__ import annotations


COLORS = {
    "bg": "#f4f6f8",
    "panel": "#ffffff",
    "text": "#18212f",
    "muted": "#697586",
    "border": "#dfe5ec",
    "primary": "#1769e0",
    "primary_hover": "#0f57c4",
    "sidebar": "#142033",
    "sidebar_text": "#dbe5f3",
    "success": "#18794e",
    "warning": "#b26a00",
    "danger": "#c43c4a",
}


QSS = """
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #18212f;
}
QMainWindow, QDialog { background: #f4f6f8; }
QFrame#primaryHeader {
    background: #ffffff;
    border-bottom: 1px solid #eef1f5;
}
QLabel#brandTitle {
    color: #152238;
    font-size: 17px;
    font-weight: 700;
}
QLabel#brandSub {
    color: #8a96a8;
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 1px;
}
QPushButton#primaryNav {
    min-height: 54px;
    padding: 0 15px;
    border: 0;
    border-bottom: 3px solid transparent;
    border-radius: 0;
    background: transparent;
    color: #526075;
    font-size: 14px;
    font-weight: 500;
}
QPushButton#primaryNav:hover {
    color: #1769e0;
    background: #f6f9fd;
}
QPushButton#primaryNav:checked {
    color: #1769e0;
    background: #f5f9ff;
    border-bottom: 3px solid #1769e0;
    font-weight: 700;
}
QFrame#moduleBar {
    background: #ffffff;
    border-bottom: 1px solid #e2e7ee;
}
QLabel#moduleTitle {
    color: #1f2b3d;
    font-size: 13px;
    font-weight: 700;
}
QTabBar#moduleTabs::tab {
    height: 36px;
    padding: 0 12px;
    margin-right: 4px;
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    color: #66758a;
}
QTabBar#moduleTabs::tab:hover { color: #1769e0; }
QTabBar#moduleTabs::tab:selected {
    color: #1769e0;
    background: transparent;
    border-bottom: 2px solid #1769e0;
    font-weight: 700;
}
QLabel#contextPill {
    background: #f0f4f8;
    color: #43536a;
    border: 1px solid #e0e7ef;
    border-radius: 11px;
    padding: 4px 9px;
}
QLineEdit#contextInput, QDateEdit#contextInput, QDateTimeEdit#contextInput {
    min-height: 28px;
    max-height: 28px;
}
QWidget#pageRoot { background: #f4f6f8; }
QScrollArea#dashboardScroll {
    border: none;
    background: #f4f6f8;
}
QScrollArea#dashboardScroll > QWidget > QWidget {
    background: #f4f6f8;
}
QLabel#pageTitle { font-size: 23px; font-weight: 700; }
QLabel#pageSubtitle, QLabel#muted { color: #697586; }
QLabel#sectionTitle { font-size: 14px; font-weight: 700; color: #18212f; }
QLabel#guideStepNumber {
    background: #1769e0;
    color: #ffffff;
    border-radius: 7px;
    font-size: 16px;
    font-weight: 700;
}
QLabel#guideStepTitle {
    font-size: 17px;
    font-weight: 700;
    color: #18212f;
}
QLabel#guideScreenshot {
    background: #ffffff;
    border: 1px solid #dfe5ec;
    border-radius: 7px;
    padding: 8px;
}
QFrame#card {
    background: #ffffff;
    border: 1px solid #dfe5ec;
    border-radius: 8px;
}
QFrame#kpiCard {
    background: #ffffff;
    border: 1px solid #dfe5ec;
    border-radius: 8px;
}
QLabel#kpiTitle { color: #697586; font-size: 12px; }
QLabel#kpiValue { font-size: 22px; font-weight: 700; color: #18212f; }
QLabel#kpiHint { color: #697586; font-size: 11px; }
QLabel#kpiValue[level="good"] { color: #18794e; }
QLabel#kpiValue[level="warning"] { color: #b26a00; }
QLabel#kpiValue[level="danger"] { color: #c43c4a; }
QLabel#warningBanner {
    padding: 8px 12px;
    border-radius: 6px;
    background: #edf4ff;
    color: #315786;
}
QLabel#warningBanner[level="warning"] {
    background: #fff5df;
    color: #9a5b00;
    font-weight: 600;
}
QPushButton {
    min-height: 30px;
    padding: 0 12px;
    border: 1px solid #cfd8e3;
    border-radius: 5px;
    background: #ffffff;
}
QPushButton:hover { border-color: #1769e0; color: #1769e0; }
QPushButton[primary="true"] {
    background: #1769e0;
    color: #ffffff;
    border-color: #1769e0;
    font-weight: 600;
}
QPushButton[primary="true"]:hover { background: #0f57c4; color: #ffffff; }
QPushButton[danger="true"] { color: #c43c4a; border-color: #e5b4bb; }
QPushButton:disabled { color: #9aa5b5; background: #f0f2f5; border-color: #e2e6eb; }
QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QDateTimeEdit {
    min-height: 29px;
    border: 1px solid #cfd8e3;
    border-radius: 4px;
    background: #ffffff;
    padding: 0 7px;
    selection-background-color: #b9d3ff;
}
QTextEdit { padding: 5px 7px; }
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QDateTimeEdit:focus {
    border-color: #1769e0;
}
QTableWidget {
    background: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #dfe5ec;
    border-radius: 6px;
    gridline-color: #edf0f4;
    selection-background-color: #dceaff;
    selection-color: #18212f;
}
QFrame#tableSummaryBar {
    background: #f8fafc;
    border-top: 1px solid #dfe5ec;
}
QLabel#tableSummaryCount {
    color: #516074;
    font-weight: 600;
}
QLabel#tableSummaryValue {
    color: #18212f;
    font-weight: 600;
}
QLabel#tablePageLabel {
    color: #697586;
}
QPushButton#tablePageButton {
    min-height: 24px;
    max-height: 24px;
    padding: 0 9px;
    border-color: #d6dee8;
    background: #ffffff;
}
QPushButton#tablePageButton:disabled {
    min-height: 24px;
    max-height: 24px;
}
QHeaderView::section {
    background: #f1f4f8;
    border: 0;
    border-right: 1px solid #e0e5eb;
    border-bottom: 1px solid #dfe5ec;
    padding: 7px 8px;
    font-weight: 600;
    color: #516074;
}
QTabWidget::pane { border: 1px solid #dfe5ec; background: #ffffff; }
QTabWidget QTabBar::tab {
    padding: 8px 15px;
    background: #eef2f6;
    border: 1px solid #dfe5ec;
    border-bottom: 0;
    margin-right: 2px;
}
QTabWidget QTabBar::tab:selected { background: #ffffff; color: #1769e0; font-weight: 600; }
QStatusBar { background: #ffffff; border-top: 1px solid #dfe5ec; }
QGroupBox {
    border: 1px solid #dfe5ec;
    border-radius: 7px;
    margin-top: 12px;
    padding-top: 12px;
    background: #ffffff;
    font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; }
QSplitter::handle { background: #e6ebf1; width: 1px; }
QScrollBar:vertical {
    background: #f2f4f7;
    width: 12px;
    margin: 1px 1px 1px 1px;
    border-radius: 6px;
}
QScrollBar:horizontal {
    background: #f2f4f7;
    height: 12px;
    margin: 1px 1px 1px 1px;
    border-radius: 6px;
}
QScrollBar::handle:vertical {
    background: #aab7c8;
    min-height: 32px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #aab7c8;
    min-width: 36px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::handle:hover { background: #7f92aa; }
QScrollBar::handle:pressed { background: #5e738f; }
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
    border: 0;
    background: transparent;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
"""

