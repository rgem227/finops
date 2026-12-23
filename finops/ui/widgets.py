from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QDate, QDateTime, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..money import ValidationError, cents_text


def button(text, primary=False, danger=False):
    b = QPushButton(text)
    b.setProperty("primary", primary)
    b.setProperty("danger", danger)
    return b


def show_error(parent, exc):
    QMessageBox.warning(parent, "操作未完成", str(exc))


def confirm(parent, title, text):
    return (
        QMessageBox.question(
            parent,
            title,
            text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        == QMessageBox.Yes
    )


def connect_debounced_search(edit, callback, delay=250):
    """检索输入停顿后再刷新，避免上万条数据时每个字符都同步重查。"""
    timer = QTimer(edit)
    timer.setSingleShot(True)
    timer.setInterval(int(delay))
    timer.timeout.connect(callback)
    edit.textChanged.connect(lambda _text: timer.start())
    edit._search_debounce_timer = timer
    return timer


class CalendarDateEdit(QDateEdit):
    """带日历弹窗的日期框；空值显示“未选择”，按 Delete 可清空。"""

    def __init__(self, value="", parent=None):
        super().__init__(parent)
        self._empty = False
        self._suppress_empty_change = True
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM-dd")
        self.setMinimumDate(QDate(1900, 1, 1))
        self.setMaximumDate(QDate(2199, 12, 31))
        self.setToolTip("点击右侧按钮打开日历；按 Delete 可清空")
        self.set_date(value)
        self._suppress_empty_change = False
        self.dateChanged.connect(self._on_date_changed)

    def _on_date_changed(self, _date):
        if self._suppress_empty_change:
            return
        self._empty = False
        self.update()

    def textFromDate(self, date):
        if getattr(self, "_empty", False):
            return ""
        return super().textFromDate(date)

    def set_date(self, value):
        text = str(value or "").strip()
        self._suppress_empty_change = True
        if not text:
            self._empty = True
            self.setDate(QDate.currentDate())
            self.lineEdit().setText("")
            self._suppress_empty_change = False
            return
        if isinstance(value, QDateTime):
            parsed = value.date()
        elif isinstance(value, QDate):
            parsed = value
        else:
            parsed = QDate.fromString(text[:10], "yyyy-MM-dd")
        if not parsed.isValid():
            self._empty = True
            self.setDate(QDate.currentDate())
            self.lineEdit().setText("")
        else:
            self._empty = False
            self.setDate(parsed)
            self.lineEdit().setText(
                parsed.toString(self.displayFormat())
            )
        self._suppress_empty_change = False

    def date_text(self):
        if self._empty:
            return ""
        return self.date().toString("yyyy-MM-dd")

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.set_date("")
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        event.ignore()


class CalendarPeriodEdit(QDateEdit):
    """会计期间选择器：显示 YYYY-MM，弹窗仍由日期日历选择月份。"""

    def __init__(self, value="", parent=None):
        super().__init__(parent)
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM")
        self.setMinimumDate(QDate(2000, 1, 1))
        self.setMaximumDate(QDate(2199, 12, 31))
        self.setToolTip("点击右侧按钮选择会计月份")
        self.set_period(value)

    def set_period(self, value):
        text = str(value or "").strip()
        if isinstance(value, QDate):
            parsed = QDate(value.year(), value.month(), 1)
        elif len(text) >= 7:
            parsed = QDate.fromString(text[:7] + "-01", "yyyy-MM-dd")
        else:
            parsed = QDate.currentDate()
        if not parsed.isValid():
            parsed = QDate.currentDate()
        self.setDate(QDate(parsed.year(), parsed.month(), 1))

    def period_text(self):
        return self.date().toString("yyyy-MM")

    def wheelEvent(self, event):
        event.ignore()


class CalendarDateTimeEdit(QDateTimeEdit):
    def __init__(self, value="", parent=None):
        super().__init__(parent)
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.setMinimumDate(QDate(2000, 1, 1))
        self.setMaximumDate(QDate(2199, 12, 31))
        self.setToolTip("点击日历选择日期，并可直接编辑小时和分钟")
        self.set_datetime(value)

    def set_datetime(self, value):
        text = str(value or "").strip()
        parsed = QDateTime.fromString(text, "yyyy-MM-dd HH:mm")
        if not parsed.isValid():
            parsed = QDateTime.currentDateTime()
        self.setDateTime(parsed)

    def datetime_text(self):
        return self.dateTime().toString("yyyy-MM-dd HH:mm")

    def wheelEvent(self, event):
        event.ignore()


class PageHeader(QWidget):
    def __init__(self, title, subtitle="", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        texts = QVBoxLayout()
        t = QLabel(title)
        t.setObjectName("pageTitle")
        s = QLabel(subtitle)
        s.setObjectName("pageSubtitle")
        s.setWordWrap(True)
        texts.addWidget(t)
        texts.addWidget(s)
        layout.addLayout(texts, 1)
        self.actions = QHBoxLayout()
        layout.addLayout(self.actions)

    def add_action(self, btn):
        self.actions.addWidget(btn)
        return btn


class KpiCard(QFrame):
    clicked = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("kpiCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(3)
        self.title = QLabel(title)
        self.title.setObjectName("kpiTitle")
        self.value = QLabel("—")
        self.value.setObjectName("kpiValue")
        self.hint = QLabel("")
        self.hint.setObjectName("kpiHint")
        for label in (self.title, self.value, self.hint):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.hint)
        self._clickable = False

    def set_value(self, value, hint="", level="default"):
        self.value.setText(str(value))
        self.hint.setText(hint)
        self.value.setProperty("level", level)
        self.value.style().unpolish(self.value)
        self.value.style().polish(self.value)

    def set_clickable(self, clickable=True, tooltip=""):
        self._clickable = bool(clickable)
        self.setCursor(
            Qt.PointingHandCursor if self._clickable else Qt.ArrowCursor
        )
        self.setToolTip(tooltip if self._clickable else "")

    def mouseReleaseEvent(self, event):
        if (
            self._clickable
            and event.button() == Qt.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class GroupedBarChart(QFrame):
    """无第三方绘图依赖的分组柱状图，适合桌面端经营趋势展示。"""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumHeight(220)
        self.title = title
        self.categories = []
        self.series = []

    def set_data(self, categories, series):
        self.categories = [str(item) for item in categories]
        self.series = [
            {
                "name": str(item.get("name") or ""),
                "color": str(item.get("color") or "#1769e0"),
                "values": [
                    int(value or 0)
                    for value in (item.get("values") or [])
                ],
            }
            for item in series
        ]
        self.update()

    @staticmethod
    def _axis_text(value, use_wan):
        if use_wan:
            return "%.1f万" % (value / 1_000_000.0)
        return "%d元" % round(value / 100.0)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        width, height = self.width(), self.height()
        text_color = QColor("#526071")
        painter.setPen(text_color)
        title_font = painter.font()
        title_font.setBold(True)
        title_font.setPointSize(10)
        painter.setFont(title_font)
        painter.drawText(16, 25, self.title)
        if not self.categories or not self.series:
            painter.setPen(QColor("#98a2b3"))
            painter.drawText(16, 51, "暂无数据")
            return

        legend_x = max(16, width - 30)
        legend_font = painter.font()
        legend_font.setBold(False)
        legend_font.setPointSize(8)
        painter.setFont(legend_font)
        legend_items = []
        for item in reversed(self.series):
            text_width = painter.fontMetrics().horizontalAdvance(item["name"])
            legend_x -= text_width
            legend_items.append((legend_x, item["name"], item["color"]))
            legend_x -= 30
        for x, name, color in legend_items:
            painter.fillRect(x - 17, 17, 10, 10, QColor(color))
            painter.setPen(text_color)
            painter.drawText(x, 26, name)

        plot_left, plot_top = 58, 42
        plot_right, plot_bottom = width - 16, height - 32
        plot_width = max(1, plot_right - plot_left)
        plot_height = max(1, plot_bottom - plot_top)
        max_value = max(
            [
                max(0, int(value or 0))
                for item in self.series
                for value in item["values"]
            ]
            or [0]
        )
        if max_value <= 0:
            painter.setPen(QColor("#98a2b3"))
            painter.drawText(16, 51, "暂无数据")
            return
        axis_max = max_value * 1.12
        use_wan = axis_max >= 1_000_000
        grid_pen = QPen(QColor("#e7ecf2"))
        grid_pen.setWidth(1)
        for step in range(5):
            ratio = step / 4.0
            y = plot_bottom - ratio * plot_height
            painter.setPen(grid_pen)
            painter.drawLine(plot_left, int(y), plot_right, int(y))
            painter.setPen(QColor("#7b8794"))
            label = self._axis_text(axis_max * ratio, use_wan)
            painter.drawText(4, int(y) + 4, label)

        category_width = plot_width / float(len(self.categories))
        series_count = max(1, len(self.series))
        group_width = category_width * 0.68
        gap = 2
        bar_width = max(
            1.0, (group_width - gap * (series_count - 1)) / series_count
        )
        for index, category in enumerate(self.categories):
            center = plot_left + category_width * (index + 0.5)
            group_left = center - group_width / 2.0
            for s_index, item in enumerate(self.series):
                value = max(
                    0,
                    int(
                        item["values"][index]
                        if index < len(item["values"])
                        else 0
                    ),
                )
                bar_height = value / axis_max * plot_height
                x = group_left + s_index * (bar_width + gap)
                painter.fillRect(
                    int(x),
                    int(plot_bottom - bar_height),
                    max(1, int(bar_width)),
                    max(0, int(bar_height)),
                    QColor(item["color"]),
                )
            painter.setPen(text_color)
            painter.drawText(
                int(center - 18),
                height - 10,
                category,
            )


class SortableTableItem(QTableWidgetItem):
    """显示文本与排序值分离，金额、比例和日期不会按字符串误排。"""

    def __init__(self, text, sort_key=None):
        super().__init__(text)
        self._sort_key = sort_key

    def __lt__(self, other):
        if not isinstance(other, SortableTableItem):
            return super().__lt__(other)
        left, right = self._sort_key, other._sort_key
        if left is None:
            return right is not None
        if right is None:
            return False
        try:
            return left < right
        except TypeError:
            return str(left).casefold() < str(right).casefold()


class DataTable(QTableWidget):
    rowActivated = Signal(dict)

    def __init__(self, columns, parent=None, summary_keys=None, page_size=500):
        """columns: [(key,title,kind,width?)]，kind: text/money/int/percent/status。"""
        super().__init__(parent)
        self.columns = columns
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels([c[1] for c in columns])
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setInvertedAppearance(False)
        self.verticalScrollBar().setInvertedControls(False)
        self.horizontalScrollBar().setInvertedAppearance(False)
        self.horizontalScrollBar().setInvertedControls(False)
        self.verticalScrollBar().setSingleStep(24)
        self.horizontalScrollBar().setSingleStep(32)
        self.horizontalScrollBar().rangeChanged.connect(
            self._schedule_summary_position
        )
        self.verticalScrollBar().rangeChanged.connect(
            self._schedule_summary_position
        )
        self.setIconSize(QSize(14, 14))
        self._attachment_icon = QIcon(
            str(Path(__file__).resolve().parent / "icons" / "paperclip.svg")
        )
        self._tag_styles = {}
        money_keys = [c[0] for c in columns if c[2] == "money"]
        self._summary_keys = (
            list(money_keys) if summary_keys is None else list(summary_keys)
        )
        self._page_size = max(50, int(page_size))
        self._current_page = 0
        self._sort_column = -1
        self._sort_order = Qt.AscendingOrder
        self._summary_height = 32
        self._summary_bar = QFrame(self)
        self._summary_bar.setObjectName("tableSummaryBar")
        self._summary_layout = QHBoxLayout(self._summary_bar)
        self._summary_layout.setContentsMargins(10, 0, 10, 0)
        self._summary_layout.setSpacing(18)
        self._summary_bar.setVisible(True)
        self.setViewportMargins(0, 0, 0, self._summary_height)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().setSectionsClickable(True)
        self.horizontalHeader().sectionClicked.connect(self._header_clicked)
        self.setSortingEnabled(False)
        for idx, col in enumerate(columns):
            if len(col) > 3 and col[3]:
                self.setColumnWidth(idx, int(col[3]))
        self._all_rows = []
        self._rows = []
        self.doubleClicked.connect(self._activate)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_summary_bar()
        self._schedule_summary_position()

    def _schedule_summary_position(self, *args):
        QTimer.singleShot(0, self._position_summary_bar)

    def _position_summary_bar(self):
        if not self._summary_height:
            return
        viewport_geo = self.viewport().geometry()
        hbar = self.horizontalScrollBar()
        if hbar.isVisible():
            # 横向滚动条位于内部容器中，必须按它相对表格的位置向上让开。
            bottom = hbar.mapTo(self, QPoint(0, 0)).y()
        else:
            bottom = self.contentsRect().bottom() + 1
        y = max(viewport_geo.top(), bottom - self._summary_height)
        self._summary_bar.setGeometry(
            viewport_geo.x(),
            y,
            viewport_geo.width(),
            self._summary_height,
        )

    def _update_summary(self):
        while self._summary_layout.count():
            item = self._summary_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(None)
                widget.deleteLater()
        total_rows = len(self._all_rows)
        pages = max(1, (total_rows + self._page_size - 1) // self._page_size)
        self._current_page = min(self._current_page, pages - 1)
        count_label = QLabel("当前筛选 %d 条" % total_rows)
        count_label.setObjectName("tableSummaryCount")
        self._summary_layout.addWidget(count_label)
        titles = {c[0]: c[1] for c in self.columns}
        for key in self._summary_keys:
            total = sum(int(r.get(key) or 0) for r in self._all_rows)
            label = QLabel(
                "%s  %s" % (titles.get(key, key), cents_text(total))
            )
            label.setObjectName("tableSummaryValue")
            self._summary_layout.addWidget(label)
        self._summary_layout.addStretch(1)
        page_label = QLabel(
            "第 %d / %d 页 · 每页 %d 条"
            % (self._current_page + 1, pages, self._page_size)
        )
        page_label.setObjectName("tablePageLabel")
        self._summary_layout.addWidget(page_label)
        previous = QPushButton("上一页")
        previous.setObjectName("tablePageButton")
        previous.setEnabled(self._current_page > 0)
        previous.clicked.connect(self.previous_page)
        self._summary_layout.addWidget(previous)
        following = QPushButton("下一页")
        following.setObjectName("tablePageButton")
        following.setEnabled(self._current_page + 1 < pages)
        following.clicked.connect(self.next_page)
        self._summary_layout.addWidget(following)

    def set_tag_style(self, key, styles):
        """styles: {显示文字: (前景色, 背景色)}。"""
        self._tag_styles[key] = dict(styles)

    def set_rows(self, rows):
        self._all_rows = [dict(r) for r in rows]
        self._rows = self._all_rows
        self._current_page = 0
        if self._sort_column >= 0:
            self._sort_all_rows()
        self._render_page()
        self._update_summary()
        self._position_summary_bar()

    @staticmethod
    def _sort_value(value, kind):
        if kind in ("money", "int", "attachment"):
            try:
                return int(value or 0)
            except (TypeError, ValueError):
                return 0
        if kind == "percent":
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
        return str(value or "").casefold()

    def _sort_all_rows(self):
        key = self.columns[self._sort_column][0]
        kind = self.columns[self._sort_column][2]
        nonempty = []
        empty = []
        for data in self._all_rows:
            value = self._sort_value(data.get(key), kind)
            (empty if value is None else nonempty).append((value, data))
        nonempty.sort(
            key=lambda pair: pair[0],
            reverse=self._sort_order == Qt.DescendingOrder,
        )
        self._all_rows = [pair[1] for pair in nonempty] + [
            pair[1] for pair in empty
        ]
        self._rows = self._all_rows

    def _header_clicked(self, column):
        if column < 0 or column >= len(self.columns):
            return
        if self._sort_column == column:
            self._sort_order = (
                Qt.DescendingOrder
                if self._sort_order == Qt.AscendingOrder
                else Qt.AscendingOrder
            )
        else:
            self._sort_column = column
            self._sort_order = Qt.AscendingOrder
        self.horizontalHeader().setSortIndicator(
            column, self._sort_order
        )
        self._sort_all_rows()
        self._current_page = 0
        self._render_page()
        self._update_summary()

    def sort_by_column(self, column, order=None):
        if order is None:
            self._header_clicked(column)
            return
        if column < 0 or column >= len(self.columns):
            return
        self._sort_column = column
        self._sort_order = order
        self.horizontalHeader().setSortIndicator(column, order)
        self._sort_all_rows()
        self._current_page = 0
        self._render_page()
        self._update_summary()

    def previous_page(self):
        if self._current_page > 0:
            self._current_page -= 1
            self._render_page()
            self._update_summary()

    def next_page(self):
        pages = max(
            1,
            (len(self._all_rows) + self._page_size - 1) // self._page_size,
        )
        if self._current_page + 1 < pages:
            self._current_page += 1
            self._render_page()
            self._update_summary()

    def _render_page(self):
        start = self._current_page * self._page_size
        page_rows = self._all_rows[start:start + self._page_size]
        self.setRowCount(len(page_rows))
        for r_idx, data in enumerate(page_rows):
            for c_idx, col in enumerate(self.columns):
                key, _, kind = col[:3]
                value = data.get(key)
                if kind == "money":
                    text = cents_text(value)
                    align = Qt.AlignRight | Qt.AlignVCenter
                elif kind == "percent":
                    try:
                        text = "%.1f%%" % (float(value or 0) * 100)
                    except Exception:
                        text = str(value or "")
                    align = Qt.AlignRight | Qt.AlignVCenter
                elif kind == "int":
                    text = "" if value is None else str(int(value))
                    align = Qt.AlignRight | Qt.AlignVCenter
                elif kind == "attachment":
                    text = str(int(value)) if value else ""
                    align = Qt.AlignCenter
                elif kind == "tag":
                    text = "" if value is None else str(value)
                    align = Qt.AlignCenter
                else:
                    text = "" if value is None else str(value)
                    align = Qt.AlignLeft | Qt.AlignVCenter
                sort_key = self._sort_value(value, kind)
                item = SortableTableItem(text, sort_key)
                item.setTextAlignment(align)
                if kind == "attachment" and int(value or 0) > 0:
                    item.setIcon(self._attachment_icon)
                    item.setToolTip("已上传 %d 个附件" % int(value))
                if kind == "tag":
                    style = self._tag_styles.get(key, {}).get(text)
                    if style:
                        fg, bg = style
                        item.setForeground(QColor(fg))
                        item.setBackground(QColor(bg))
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                if c_idx == 0:
                    item.setData(Qt.UserRole, data)
                self.setItem(r_idx, c_idx, item)
        self.resizeRowsToContents()
        self.setColumnWidth(0, max(self.columnWidth(0), 110))

    def selected_row(self):
        row = self.currentRow()
        if not (0 <= row < self.rowCount()):
            return None
        item = self.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def select_by_id(self, record_id):
        for index, data in enumerate(self._all_rows):
            if data.get("id") != record_id:
                continue
            self._current_page = index // self._page_size
            self._render_page()
            self._update_summary()
            local_row = index - self._current_page * self._page_size
            self.selectRow(local_row)
            self.scrollToItem(self.item(local_row, 0))
            return True
        return False

    def _activate(self, index):
        item = self.item(index.row(), 0)
        if item:
            data = item.data(Qt.UserRole)
            if isinstance(data, dict):
                self.rowActivated.emit(data)

    def wheelEvent(self, event):
        """固定滚动方向，避免仅出现横向滚动条时滚轮误把表格带反。"""
        pixels = event.pixelDelta()
        angle = event.angleDelta()
        hbar = self.horizontalScrollBar()
        vbar = self.verticalScrollBar()
        if not pixels.isNull():
            if pixels.x():
                hbar.setValue(hbar.value() - pixels.x())
            if pixels.y() and vbar.maximum() > 0:
                vbar.setValue(vbar.value() - pixels.y())
            event.accept()
            return
        if angle.x():
            hbar.setValue(hbar.value() + int(angle.x() / 120.0 * 72))
        if angle.y():
            steps = int(angle.y() / 120.0 * 72)
            if event.modifiers() & Qt.ShiftModifier:
                hbar.setValue(hbar.value() - steps)
            elif vbar.maximum() > 0:
                vbar.setValue(vbar.value() - steps)
        event.accept()


class FormDialog(QDialog):
    def __init__(self, title, width=620, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.root = QVBoxLayout(self)
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignRight)
        self.form.setHorizontalSpacing(16)
        self.form.setVerticalSpacing(10)
        self.root.addLayout(self.form)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        self.buttons.button(QDialogButtonBox.Save).setText("保存")
        self.buttons.button(QDialogButtonBox.Cancel).setText("取消")
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        self.root.addWidget(self.buttons)
        self._widgets = {}

    def add_line(self, key, label, value="", placeholder=""):
        w = QLineEdit(str(value or ""))
        w.setPlaceholderText(placeholder)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_date(self, key, label, value=""):
        w = CalendarDateEdit(value)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_period(self, key, label, value=""):
        w = CalendarPeriodEdit(value)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_datetime(self, key, label, value=""):
        w = CalendarDateTimeEdit(value)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_text(self, key, label, value="", height=80):
        w = QPlainTextEdit(str(value or ""))
        w.setFixedHeight(height)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_combo(self, key, label, items, value=None):
        w = QComboBox()
        for label_, val in items:
            w.addItem(label_, val)
        idx = w.findData(value)
        if idx >= 0:
            w.setCurrentIndex(idx)
        self.form.addRow(label, w)
        self._widgets[key] = w
        return w

    def add_check(self, key, label, checked=False):
        w = QCheckBox(label)
        w.setChecked(bool(checked))
        self.form.addRow("", w)
        self._widgets[key] = w
        return w

    def _accept(self):
        try:
            self.validate()
            super().accept()
        except ValidationError as exc:
            show_error(self, exc)

    def save_with(self, action):
        """只有业务保存成功才关闭；保存失败后保留全部已填写内容。"""
        while self.exec() == QDialog.Accepted:
            try:
                action(self)
                return True
            except Exception as exc:
                show_error(self, exc)
                # 某些平台在 accept() 后会隐藏窗口，下一次 exec 前重新显示。
                self.show()
        return False

    def validate(self):
        pass

    def value(self, key):
        w = self._widgets[key]
        if isinstance(w, CalendarDateEdit):
            return w.date_text()
        if isinstance(w, CalendarPeriodEdit):
            return w.period_text()
        if isinstance(w, CalendarDateTimeEdit):
            return w.datetime_text()
        if isinstance(w, QLineEdit):
            return w.text().strip()
        if isinstance(w, QPlainTextEdit):
            return w.toPlainText().strip()
        if isinstance(w, QComboBox):
            return w.currentData()
        if isinstance(w, QCheckBox):
            return w.isChecked()
        return None

    def set_value(self, key, value):
        w = self._widgets[key]
        if isinstance(w, CalendarDateEdit):
            w.set_date(value)
        elif isinstance(w, CalendarPeriodEdit):
            w.set_period(value)
        elif isinstance(w, CalendarDateTimeEdit):
            w.set_datetime(value)
        elif isinstance(w, QLineEdit):
            w.setText(str(value or ""))
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText(str(value or ""))
        elif isinstance(w, QComboBox):
            idx = w.findData(value)
            if idx >= 0:
                w.setCurrentIndex(idx)
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(value))

    def values(self):
        return {k: self.value(k) for k in self._widgets}


class MessagePage(QWidget):
    def __init__(self, title, text, parent=None):
        super().__init__(parent)
        self.setObjectName("pageRoot")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.addWidget(PageHeader(title, ""))
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("muted")
        cl.addWidget(label)
        cl.addStretch(1)
        layout.addWidget(card, 1)

    def refresh(self, *args):
        pass

