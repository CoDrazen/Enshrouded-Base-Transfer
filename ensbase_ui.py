"""PySide6 desktop entry point for Enshrouded Base Transfer."""

import argparse
from itertools import count
import logging
from pathlib import Path
import re
import sys
from uuid import UUID

APP_ROOT = Path(__file__).resolve().parent
BASE_BUILDS_DIR = APP_ROOT / "Base Builds"
sys.path.insert(0, str(APP_ROOT))

try:
    from PySide6.QtCore import QRect, QRectF, QSize, QThread, Qt, QUrl
    from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
    from PySide6.QtWidgets import (
        QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
        QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTabWidget, QTableWidget,
        QTableWidgetItem, QVBoxLayout, QWidget,
    )
except ImportError as exc:
    raise SystemExit(f"PySide6 could not load. Install requirements-ui.txt in your Python environment.\n{exc}") from exc

from ensbase.base_package import (
    BasePackage, base_export_blocker, build_base_package, export_base, plan_base_import, read_transfer_package,
    replace_base_save,
)
from ensbase.container import DependencyUnavailable, DestinationChanged, SaveFormatError
from ensbase.voxel_package import altar_voxel_package, plan_placement
from ensbase.world import Altar, World, is_older_world_format, read_world


STYLES = """
QWidget { color: #f0eee7; background: #111719; }
QLabel { background: transparent; }
QLabel#title { font-size: 25px; font-weight: 700; }
QLabel#subtitle { color: #aab5b5; font-size: 13px; }
QLabel#panelTitle { font-size: 18px; font-weight: 700; }
QLabel#sectionTitle { font-size: 14px; font-weight: 600; }
QLabel#fieldCaption { color: #c7cfcb; font-size: 13px; font-weight: 600; }
QLabel#checkName { color: #b8c5c4; font-weight: 600; }
QLabel#muted { color: #aab5b5; }
QLabel#badge { padding: 5px 11px; border-radius: 11px; background: #283235; color: #d6e0dd; }
QLabel#badge[tone="ready"] { background: #213e33; color: #b3efd1; }
QLabel#badge[tone="blocked"] { background: #492c2c; color: #f7bbb2; }
QLabel#checks[tone="blocked"], QLabel#footerStatus[tone="blocked"] { color: #f7bbb2; }
QLabel#checkValue[tone="blocked"] { color: #f7bbb2; }
QLabel#footerStatus[tone="ready"] { color: #a9e6c7; }
QFrame#panel { background: #1a2225; border: 1px solid #303d41; border-radius: 14px; }
QFrame#line { min-height: 1px; max-height: 1px; background: #333e41; border: none; }
QCheckBox { background: transparent; }
QTabWidget::pane { border: none; top: 5px; }
QTabBar::tab {
    background: #222d30; color: #b8c5c4; padding: 8px 25px;
    border: 1px solid #39474b; border-radius: 7px; margin-right: 5px; font-weight: 600;
}
QTabBar::tab:hover { background: #303c40; }
QTabBar::tab:selected { color: #f0bc79; border-color: #8c6c48; background: #362d22; }
QWidget#checkRows, QWidget#exportOptions, QWidget#importExtrasDivider { background: transparent; }
QScrollArea { border: none; background: transparent; }
QLineEdit, QComboBox {
    background: #11191c; border: 1px solid #3c4a4e; border-radius: 7px;
    min-height: 35px; padding: 0 9px; selection-background-color: #ba864c;
}
QComboBox { padding-right: 26px; }
QComboBox::drop-down { width: 24px; border: none; }
QComboBox QAbstractItemView { background: #263136; border: 1px solid #46575d; }
QLineEdit:focus, QComboBox:focus { border: 1px solid #e7b473; }
QLineEdit:disabled, QComboBox:disabled { color: #9ca7a7; }
QPushButton {
    padding: 7px 13px; min-height: 22px; border: 1px solid #47565a; border-radius: 7px;
    background: #2b373b; color: #f0eee7; font-weight: 600;
}
QPushButton:hover { background: #344347; }
QPushButton:focus { border-color: #e7b473; }
QPushButton:disabled { color: #919d9e; background: #263033; border-color: #394549; }
QPushButton#primary { padding: 8px 20px; background: #f0bc79; color: #21190f; border-color: #f0bc79; }
QPushButton#primary:hover { background: #ffd097; }
QPushButton#primary:focus { border-color: #fff1d2; }
QPushButton#primary:disabled { background: #302e2a; color: #a19989; border-color: #474038; }
QTableWidget {
    background: #182023; alternate-background-color: #202a2d;
    border: 1px solid #354247; border-radius: 6px; outline: none;
}
QTableWidget::item { padding: 1px 8px; }
QHeaderView::section {
    color: #b9c6c5; background: #273235; border: none; border-bottom: 1px solid #394448;
    padding: 4px 8px; font-size: 12px; font-weight: 600;
}
QToolTip { color: #f0eee7; background: #253235; border: 1px solid #556367; }
"""

SAVE_FILTER = (
    "Enshrouded world saves (world*.ksd world*.ksd.backup-*);;"
    "Other save filenames (*.ksd *.ksd.backup-*);;All files (*)"
)
SOURCE_FILTER = "Enshrouded files (*.ksd *.ksd.backup-* *.ensbase);;All files (*)"
PACKAGE_SUFFIX = ".ensbase"
PACKAGE_FILTER = f"Enshrouded base packages (*{PACKAGE_SUFFIX})"


def windows_saved_games() -> Path:
    """Resolve the configured Windows Saved Games folder, including redirection."""
    import ctypes

    saved_games_id = UUID("4c5c32ff-bb9d-43b0-b5b4-2d72e54eaaa4")
    folder_id = (ctypes.c_ubyte * 16).from_buffer_copy(saved_games_id.bytes_le)
    folder_path = ctypes.c_wchar_p()
    try:
        result = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(folder_id), 0, None, ctypes.byref(folder_path))
        if result == 0 and folder_path.value:
            return Path(folder_path.value)
    finally:
        if folder_path:
            ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(folder_path, ctypes.c_void_p))
    return Path.home() / "Saved Games"


def world_start_directory(previous: Path | None) -> Path:
    if previous is not None and previous.parent.is_dir():
        return previous.parent
    home = Path.home()
    saved_games = []
    if sys.platform == "win32":
        saved_games.append(windows_saved_games())
    elif sys.platform.startswith("linux"):
        prefix = Path("steamapps/compatdata/1203620/pfx/drive_c/users/steamuser/Saved Games")
        saved_games.extend(home / steam / prefix for steam in (
            ".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/data/Steam",
        ))
    for root in saved_games:
        folder = root / "keen games" / "Enshrouded" / "default"
        try:
            if any(save.is_file() for save in folder.glob("world[0-9]*.ksd")):
                return folder
        except OSError:
            continue
    return home


def label(text="", role="", *, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if role:
        widget.setObjectName(role)
    return widget


def file_field(layout, title, action):
    layout.addWidget(label(title, "fieldCaption"))
    row = QHBoxLayout()
    row.setSpacing(7)
    field = QLineEdit()
    field.setReadOnly(True)
    field.setPlaceholderText("No file selected")
    field.setAccessibleName(title)
    row.addWidget(field, 1)
    button = QPushButton("Browse…")
    button.setAccessibleName(f"Browse for {title.lower()}")
    button.clicked.connect(action)
    row.addWidget(button)
    layout.addLayout(row)
    hint = label("", "muted", wrap=True)
    hint.hide()
    layout.addWidget(hint)
    return field, button, hint


def show_file(field, path):
    field.setText(path.name)
    field.setToolTip(str(path))


def show_world(field, hint, path, world):
    count = len(world.altars)
    name = world.name.strip()
    if name:
        field.setText(name)
    filename = f"{path.name} · " if name else ""
    hint.setText(f"{filename}{count} altar{'s' if count != 1 else ''}")
    hint.show()


def available_package_path(name: str) -> Path:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    stem = stem.encode("utf-8")[:160].decode("utf-8", errors="ignore").rstrip(" .") or "Base"
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]",
                    stem.partition(".")[0].rstrip(" "), flags=re.IGNORECASE):
        stem = f"_{stem}"
    for index in count(1):
        suffix = f" ({index})" if index > 1 else ""
        path = BASE_BUILDS_DIR / f"{stem}{suffix}{PACKAGE_SUFFIX}"
        if not path.exists() and not path.is_symlink():
            return path


def divider():
    widget = QFrame()
    widget.setObjectName("line")
    return widget


def tone(widget, value):
    widget.setProperty("tone", value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def flame_icon() -> QIcon:
    flame = QPainterPath()
    flame.moveTo(23, 7)
    flame.cubicTo(27, 16, 35, 20, 35, 28)
    flame.cubicTo(35, 35, 30, 39, 23, 39)
    flame.cubicTo(16, 39, 11, 34, 11, 28)
    flame.cubicTo(11, 23, 14, 18, 17, 17)
    flame.cubicTo(17, 22, 22, 23, 21, 17)
    flame.cubicTo(20, 14, 23, 11, 23, 7)
    icon = QIcon()
    for size in (16, 24, 32, 46, 48, 64, 96, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size / 46, size / 46)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#362d22"))
        painter.drawRoundedRect(QRectF(0, 0, 46, 46), 11, 11)
        painter.fillPath(flame, QColor("#f0bc79"))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class AltarPicker(QComboBox):
    def set_altars(self, altars):
        self.blockSignals(True)
        self.clear()
        if len(altars) != 1:
            self.addItem("Select a base" if altars else "No bases in this save")
        for altar in altars:
            name = altar.display_name or altar.section.name
            level = altar.level if altar.level is not None else "unknown"
            self.addItem(f"{name}  ·  Level {level}", altar)
        self.blockSignals(False)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#b8c6c2" if self.isEnabled() else "#788685"), 1.5))
        x, y = self.width() - 17, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)


class ExtrasSwitch(QCheckBox):
    TRACK_WIDTH = 40
    TRACK_HEIGHT = 18
    LABEL_START = 52
    TEXT_FLAGS = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap

    def __init__(self, text):
        super().__init__(text)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def sizeHint(self):
        metrics = self.fontMetrics()
        return QSize(self.LABEL_START + metrics.horizontalAdvance(self.text()) + 2,
                     max(self.TRACK_HEIGHT + 6, metrics.height() + 8))

    def minimumSizeHint(self):
        return QSize(self.LABEL_START, self.sizeHint().height())

    def heightForWidth(self, width):
        label_rect = QRect(0, 0, max(1, width - self.LABEL_START - 2), 0)
        text_height = self.fontMetrics().boundingRect(label_rect, self.TEXT_FLAGS, self.text()).height()
        return max(self.TRACK_HEIGHT + 6, text_height + 8)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMinimumHeight(self.heightForWidth(event.size().width()))

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        checked = self.isChecked()
        enabled = self.isEnabled()
        track = QRectF(2, (self.height() - self.TRACK_HEIGHT) / 2, self.TRACK_WIDTH, self.TRACK_HEIGHT)
        radius = self.TRACK_HEIGHT / 2
        if not enabled:
            background, outline, ink = "#2a3031", "#697773", "#b8c3c0"
        elif checked:
            background, outline, ink = "#9aefae", "#b7f9c6", "#153a24"
        else:
            background, outline, ink = "#49282f", "#a56d78", "#f6c8ce"
        if enabled and self.hasFocus():
            painter.setPen(QPen(QColor("#f0bc79"), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track.adjusted(-1, -2, 1, 2), radius + 2, radius + 2)
        painter.setPen(QPen(QColor(outline), 1))
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(track, radius, radius)

        inset = 4
        diameter = self.TRACK_HEIGHT - 2 * inset
        thumb_x = track.right() - diameter - inset if checked else track.left() + inset
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ink))
        painter.drawEllipse(QRectF(thumb_x, track.center().y() - diameter / 2, diameter, diameter))

        switch_font = QFont(self.font())
        switch_font.setPixelSize(11)
        switch_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(switch_font)
        painter.setPen(QColor(ink))
        thumb_area = diameter + inset + 2
        state_label = track.adjusted(2, 0, -thumb_area, 0) if checked else track.adjusted(thumb_area, 0, -2, 0)
        painter.drawText(state_label, Qt.AlignmentFlag.AlignCenter, "On" if checked else "Off")

        painter.setFont(self.font())
        painter.setPen(QColor("#f0eee7" if enabled else "#9ca7a7"))
        text_rect = self.rect().adjusted(self.LABEL_START, 0, -2, 0)
        painter.drawText(text_rect, self.TEXT_FLAGS, self.text())


class Task(QThread):
    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.operation()
        except (OSError, SaveFormatError, DependencyUnavailable) as exc:
            self.error = str(exc)
        except Exception:
            logging.exception("Unexpected base transfer error")
            self.error = "An unexpected error stopped the operation. See the terminal for details."


class SaveFormatNote(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("muted")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMinimumHeight(max(0, self.heightForWidth(event.size().width())))


class ExportView(QWidget):
    def __init__(self):
        super().__init__()
        self._task = None
        self._world_path: Path | None = None
        self._world: World | None = None
        self._output: Path | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 7, 0, 0)
        layout.setSpacing(16)
        panels = QHBoxLayout()
        panels.setSpacing(17)
        inputs = QFrame()
        inputs.setObjectName("panel")
        inputs.setFixedWidth(327)
        inputs_layout = QVBoxLayout(inputs)
        inputs_layout.setContentsMargins(19, 18, 19, 21)
        inputs_layout.setSpacing(12)
        inputs_layout.addWidget(label("Select a base", "panelTitle"))
        self.world_field, self.world_button, self.world_hint = file_field(
            inputs_layout, "World save", self._choose_world)
        inputs_layout.addWidget(label("Base", "fieldCaption"))
        self.altar_picker = AltarPicker()
        self.altar_picker.setAccessibleName("Base to export")
        self.altar_picker.addItem("Choose a world save first")
        self.altar_picker.currentIndexChanged.connect(self._selection_changed)
        inputs_layout.addWidget(self.altar_picker)
        panels.addWidget(inputs, 0, Qt.AlignmentFlag.AlignTop)

        options = QFrame()
        options.setObjectName("panel")
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(22, 17, 22, 19)
        options_layout.setSpacing(13)
        self.save_format_heading = label("Older world save format", "panelTitle")
        self.save_format_heading.hide()
        options_layout.addWidget(self.save_format_heading)
        self.save_format_note = SaveFormatNote()
        self.save_format_note.hide()
        options_layout.addWidget(self.save_format_note)

        self.export_options = QWidget()
        self.export_options.setObjectName("exportOptions")
        extras_layout = QVBoxLayout(self.export_options)
        extras_layout.setContentsMargins(0, 0, 0, 0)
        extras_layout.setSpacing(13)
        extras_layout.addWidget(label("Export options", "panelTitle"))
        extras_layout.addWidget(label("Base packages are for Enshrouded 1.0 world saves.", "muted", wrap=True))
        extras_layout.addWidget(divider())
        self.export_chest_contents = ExtrasSwitch("Include chest contents")
        extras_layout.addWidget(self.export_chest_contents)
        self.export_workstation_contents = ExtrasSwitch("Include workstation contents")
        self.export_workstation_contents.setToolTip("Transfers stored items. Crafting queues are cleared.")
        extras_layout.addWidget(self.export_workstation_contents)
        self.export_animals = ExtrasSwitch("Include livestock and released fish")
        self.export_animals.setToolTip("Includes farm animals and fish released into ponds inside the build area.")
        extras_layout.addWidget(self.export_animals)
        self.export_crops = ExtrasSwitch("Include planted crops")
        extras_layout.addWidget(self.export_crops)
        options_layout.addWidget(self.export_options)
        right_column = QVBoxLayout()
        right_column.addWidget(options)
        right_column.addStretch()
        panels.addLayout(right_column, 1)
        layout.addLayout(panels, 1)
        layout.addWidget(divider())
        self.status = label("Packages are saved in Base Builds by default.", "footerStatus", wrap=True)

        actions = QHBoxLayout()
        actions.addWidget(self.status, 1)
        self.folder_button = QPushButton("Open export folder")
        self.folder_button.clicked.connect(self._open_output_folder)
        self.folder_button.hide()
        actions.addWidget(self.folder_button)
        self.export_button = QPushButton("Export base…")
        self.export_button.setObjectName("primary")
        self.export_button.setMinimumWidth(175)
        self.export_button.clicked.connect(self._save_package)
        actions.addWidget(self.export_button)
        layout.addLayout(actions)
        self._update_inputs()

    def _choose_world(self):
        start = world_start_directory(self._world_path)
        filename, _ = QFileDialog.getOpenFileName(self, "Select world to export from", str(start), SAVE_FILTER)
        if not filename:
            return
        path = Path(filename)
        self._world_path = path
        self._world = None
        show_file(self.world_field, path)
        self.world_hint.hide()
        self.save_format_heading.hide()
        self.save_format_note.hide()
        self.export_options.show()
        self.altar_picker.set_altars(())
        self.altar_picker.setItemText(0, "Reading world…")
        self._run("Reading world save…", lambda: read_world(path), self._show_world)

    def _show_world(self, world):
        self._world = world
        show_world(self.world_field, self.world_hint, self._world_path, world)
        older_world = is_older_world_format(world)
        if older_world:
            note = (
                "1. To keep the old version of this world, make a backup copy of the entire save folder first.\n\n"
                "2. Open this world in Enshrouded 1.0 and enter it with your character. "
                "Return to the main menu to save it in the 1.0 format.\n\n"
                "3. Come back here, click Browse, and select the updated world save. Then choose the base to export."
            )
        else:
            note = base_export_blocker(world)
        self.save_format_heading.setVisible(older_world)
        self.save_format_note.setText(note or "")
        self.save_format_note.setVisible(bool(note))
        self.export_options.setVisible(not older_world)
        self.altar_picker.set_altars(world.altars)
        self._selection_changed()

    def _selection_changed(self):
        self.export_chest_contents.setChecked(False)
        self.export_workstation_contents.setChecked(False)
        self.export_animals.setChecked(False)
        self.export_crops.setChecked(False)
        self._message("Packages are saved in Base Builds by default.")
        self._update_inputs()

    def _save_package(self):
        world = self._world
        altar = self.altar_picker.currentData()
        if self._task is not None or world is None or altar is None:
            return
        try:
            BASE_BUILDS_DIR.mkdir(exist_ok=True)
            suggested = available_package_path(altar.display_name or altar.section.name)
        except OSError as exc:
            self._message(f"Could not open Base Builds. {exc}", "blocked")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save base package", str(suggested), PACKAGE_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != PACKAGE_SUFFIX:
            path = path.with_name(path.name + PACKAGE_SUFFIX)
        include_contents = self.export_chest_contents.isChecked()
        include_workstation_contents = self.export_workstation_contents.isChecked()
        include_animals = self.export_animals.isChecked()
        include_crops = self.export_crops.isChecked()

        def write():
            try:
                package = export_base(world, str(altar.identity), path, include_chest_contents=include_contents,
                                      include_animals=include_animals, include_crops=include_crops,
                                      include_workstation_contents=include_workstation_contents)
            except FileExistsError as exc:
                raise SaveFormatError(f"{path.name} already exists. Choose a different filename.") from exc
            return path, package

        self._run("Exporting base…", write, self._show_saved_package)

    def _show_saved_package(self, result):
        path, package = result
        self._output = path
        extras = []
        if self.export_chest_contents.isChecked():
            extras.append(f"{package.chest_stack_count} chest stacks" if package.chest_stack_count
                          else "no chest items found")
        if self.export_workstation_contents.isChecked():
            extras.append(f"{package.workstation_stack_count} workstation stacks" if package.workstation_stack_count
                          else "no workstation items found")
        if self.export_animals.isChecked():
            extras.append(f"{package.animal_count} livestock and fish" if package.animal_count
                          else "no livestock or released fish found")
        if self.export_crops.isChecked():
            extras.append(f"{package.crop_count} planted crops" if package.crop_count else "no planted crops found")
        summary = f" · {' · '.join(extras)}" if extras else "."
        self._message(f"Saved {path.name}{summary}", "ready")
        self.status.setToolTip(str(path))
        self.folder_button.show()

    def _open_output_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._output.parent)))

    def _run(self, message, operation, success):
        self._message(message)
        task = Task(operation, self)
        self._task = task
        self._update_inputs()

        def finish():
            self._task = None
            if task.error:
                if self._world is None:
                    self.altar_picker.setItemText(0, "Choose a world save")
                self._message(task.error, "blocked")
            else:
                success(task.result)
            self._update_inputs()
            task.deleteLater()

        task.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.start()

    def _message(self, text, color="neutral"):
        self.status.setText(text)
        self.status.setToolTip("")
        tone(self.status, color)

    def _update_inputs(self):
        idle = self._task is None
        self.world_button.setEnabled(idle)
        self.altar_picker.setEnabled(idle and bool(self._world and len(self._world.altars) > 1))
        ready = (idle and self._world is not None and self.altar_picker.currentData() is not None and
                 base_export_blocker(self._world) is None)
        self.export_chest_contents.setEnabled(ready)
        self.export_workstation_contents.setEnabled(ready)
        self.export_animals.setEnabled(ready)
        self.export_crops.setEnabled(ready)
        self.export_button.setEnabled(ready)


class TransferWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Enshrouded Base Transfer")
        icon = flame_icon()
        QApplication.setWindowIcon(icon)
        self.setWindowIcon(icon)
        self.resize(1090, 700)
        self.setMinimumSize(840, 600)
        self._task = None
        self._source_world: World | None = None
        self._source_package: BasePackage | None = None
        self._destination: World | None = None
        self._destination_path: Path | None = None
        self._package: BasePackage | None = None
        self._plan = None
        self._output: Path | None = None
        self._build()
        self._refresh_preview()

    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(27, 19, 27, 15)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setSpacing(13)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(QSize(46, 46), self.devicePixelRatioF()))
        header.addWidget(logo)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(label("Enshrouded Base Transfer", "title"))
        heading.addWidget(label("Export bases and import them into world saves", "subtitle"))
        header.addLayout(heading, 1)
        layout.addLayout(header)
        layout.addSpacing(12)
        layout.addWidget(divider())
        layout.addSpacing(12)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.tabs, 1)
        import_view = QWidget()
        self.tabs.addTab(import_view, "Import")
        self.export_view = ExportView()
        self.tabs.addTab(self.export_view, "Export")
        layout = QVBoxLayout(import_view)
        layout.setContentsMargins(0, 7, 0, 0)
        layout.setSpacing(11)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        columns = QHBoxLayout(content)
        columns.setContentsMargins(0, 0, 6, 0)
        columns.setSpacing(17)
        columns.addWidget(self._build_inputs(), 0, Qt.AlignmentFlag.AlignTop)
        columns.addWidget(self._build_preview(), 1, Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        layout.addWidget(divider())
        footer = QHBoxLayout()
        self.footer_status = label("", "footerStatus", wrap=True)
        footer.addWidget(self.footer_status, 1)
        self.folder_button = QPushButton("Open save folder")
        self.folder_button.setVisible(False)
        self.folder_button.clicked.connect(self._open_output_folder)
        footer.addWidget(self.folder_button)
        self.import_button = QPushButton("Import base…")
        self.import_button.setObjectName("primary")
        self.import_button.setMinimumWidth(175)
        self.import_button.clicked.connect(self._confirm_import)
        footer.addWidget(self.import_button)
        layout.addLayout(footer)

    def _build_inputs(self):
        frame = QFrame()
        frame.setObjectName("panel")
        frame.setFixedWidth(327)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(19, 14, 19, 14)
        layout.setSpacing(6)
        layout.addWidget(label("Select files", "panelTitle"))

        self.source_field, self.source_button, self.source_hint = file_field(
            layout, "Source save or base package", self._choose_source)
        self.altar_label = label("Flame altar", "fieldCaption")
        self.altar_label.hide()
        layout.addWidget(self.altar_label)
        self.altar_picker = AltarPicker()
        self.altar_picker.setAccessibleName("Flame altar")
        self.altar_picker.currentIndexChanged.connect(self._refresh_preview)
        self.altar_picker.hide()
        layout.addWidget(self.altar_picker)
        layout.addSpacing(layout.spacing())
        layout.addWidget(divider())
        layout.addSpacing(layout.spacing())
        self.destination_field, self.destination_button, self.destination_hint = file_field(
            layout, "Destination world save", self._choose_destination)
        self.import_extras_divider = QWidget()
        self.import_extras_divider.setObjectName("importExtrasDivider")
        extras_divider_layout = QVBoxLayout(self.import_extras_divider)
        extras_divider_layout.setContentsMargins(0, layout.spacing(), 0, layout.spacing())
        extras_divider_layout.addWidget(divider())
        self.import_extras_divider.hide()
        layout.addWidget(self.import_extras_divider)
        self.import_chest_contents = ExtrasSwitch("Bring chest contents")
        self.import_chest_contents.hide()
        self.import_chest_contents.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_chest_contents)
        self.import_workstation_contents = ExtrasSwitch("Bring workstation contents")
        self.import_workstation_contents.setToolTip("Transfers stored items. Crafting queues are cleared.")
        self.import_workstation_contents.hide()
        self.import_workstation_contents.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_workstation_contents)
        self.import_animals = ExtrasSwitch("Bring livestock and released fish")
        self.import_animals.hide()
        self.import_animals.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_animals)
        self.import_crops = ExtrasSwitch("Bring planted crops")
        self.import_crops.hide()
        self.import_crops.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_crops)
        return frame

    def _build_preview(self):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(22, 17, 22, 19)
        layout.setSpacing(11)
        heading = QHBoxLayout()
        heading.addWidget(label("Import preview", "panelTitle"), 1)
        self.badge = label("", "badge")
        heading.addWidget(self.badge)
        layout.addLayout(heading)
        layout.addWidget(divider())

        self.claim_details = label("", "sectionTitle", wrap=True)
        layout.addWidget(self.claim_details)
        self.coordinate_line = label("", "muted")
        self.coordinate_line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.coordinate_line)
        layout.addSpacing(1)

        layout.addWidget(divider())
        layout.addWidget(label("Destination checks", "sectionTitle"))
        self.check_rows = QWidget()
        self.check_rows.setObjectName("checkRows")
        rows = QGridLayout(self.check_rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setHorizontalSpacing(16)
        rows.setVerticalSpacing(5)
        rows.setColumnStretch(1, 1)
        self.check_captions = {}
        self.check_values = {}
        for row, name in enumerate(("Placement", "Altar slots", "Altar levels", "Water dispensers",
                                    "Factories", "Animals and fish")):
            caption = label(name, "checkName")
            rows.addWidget(caption, row, 0, Qt.AlignmentFlag.AlignTop)
            value = label("", "checkValue", wrap=True)
            value.setAccessibleName(name)
            rows.addWidget(value, row, 1)
            self.check_captions[name] = caption
            self.check_values[name] = value
        self.check_values["Altar levels"].setToolTip("An altar's level determines its protected build area.")
        layout.addWidget(self.check_rows)
        self.checks = label("", "checks", wrap=True)
        layout.addWidget(self.checks)
        self.storage = label("", "muted", wrap=True)
        self.storage.hide()
        layout.addWidget(self.storage)
        layout.addWidget(divider())

        layout.addWidget(label("Expected altar knowledge on load", "sectionTitle"))
        self.knowledge_hint = label("", "muted", wrap=True)
        layout.addWidget(self.knowledge_hint)
        self.knowledge_table = QTableWidget(0, 2)
        self.knowledge_table.setAccessibleName("Expected altar knowledge entries")
        self.knowledge_table.setHorizontalHeaderLabels(["Entry", "Knowledge ID"])
        self.knowledge_table.verticalHeader().hide()
        self.knowledge_table.verticalHeader().setDefaultSectionSize(30)
        columns = self.knowledge_table.horizontalHeader()
        columns.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        columns.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.knowledge_table.setColumnWidth(1, 128)
        self.knowledge_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.knowledge_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.knowledge_table.setShowGrid(False)
        self.knowledge_table.setAlternatingRowColors(True)
        self.knowledge_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.knowledge_table)
        return frame

    def _choose_source(self):
        try:
            BASE_BUILDS_DIR.mkdir(exist_ok=True)
            start = BASE_BUILDS_DIR
        except OSError:
            start = Path.home()
        filename, _ = QFileDialog.getOpenFileName(self, "Select source", str(start), SOURCE_FILTER)
        if filename:
            self.load_source(Path(filename))

    def _choose_destination(self):
        start = world_start_directory(self._destination_path)
        filename, _ = QFileDialog.getOpenFileName(self, "Select destination save", str(start), SAVE_FILTER)
        if filename:
            self.load_destination(Path(filename))

    def load_source(self, path: Path, *, destination: Path | None = None):
        if self._task is not None:
            return
        self._source_world = self._source_package = None
        options = (self.import_chest_contents, self.import_workstation_contents, self.import_animals,
                   self.import_crops)
        self.import_extras_divider.hide()
        for option in options:
            option.blockSignals(True)
            option.setChecked(False)
            option.blockSignals(False)
            option.hide()
        show_file(self.source_field, path)
        self.source_hint.hide()
        self.altar_label.hide()
        self.altar_picker.hide()
        self.altar_picker.blockSignals(True)
        self.altar_picker.clear()
        self.altar_picker.blockSignals(False)
        self._refresh_preview()

        def read_source():
            if path.suffix.lower() == PACKAGE_SUFFIX:
                package = read_transfer_package(path)
                if not isinstance(package, BasePackage):
                    raise SaveFormatError("Select a complete base package created with export-base.")
                return package
            return read_world(path)

        def loaded(source):
            if isinstance(source, BasePackage):
                self._source_package = source
                altars = (source.altar,)
                if source.chest_stack_count:
                    self.import_chest_contents.setText(f"Bring chest contents ({source.chest_stack_count} stacks)")
                    self.import_chest_contents.show()
                if source.workstation_stack_count:
                    self.import_workstation_contents.setText(
                        f"Bring workstation contents ({source.workstation_stack_count} stacks)")
                    self.import_workstation_contents.show()
                if source.animal_count:
                    self.import_animals.setText(f"Bring livestock and fish ({source.animal_count})")
                    self.import_animals.show()
                if source.crop_count:
                    self.import_crops.setText(f"Bring planted crops ({source.crop_count})")
                    self.import_crops.show()
                self.import_extras_divider.setVisible(any(not option.isHidden() for option in options))
            else:
                self._source_world = source
                altars = source.altars
                count = len(altars)
                self.source_hint.setText(f"{source.name} · {count} altar{'s' if count != 1 else ''}")
                self.source_hint.show()
            self.altar_picker.set_altars(altars)
            choose_altar = len(altars) > 1
            self.altar_label.setVisible(choose_altar)
            self.altar_picker.setVisible(choose_altar)
            self._refresh_preview()
            if destination is not None:
                self.load_destination(destination)

        self._run("Reading source…", read_source, loaded, self.source_hint)

    def load_destination(self, path: Path):
        if self._task is not None:
            return
        self._destination = None
        self._destination_path = path
        show_file(self.destination_field, path)
        self.destination_hint.hide()
        self._refresh_preview()

        def loaded(world):
            self._destination = world
            show_world(self.destination_field, self.destination_hint, path, world)
            self._refresh_preview()

        self._run("Reading destination…", lambda: read_world(path), loaded, self.destination_hint)

    def _refresh_preview(self):
        self._package = self._plan = None
        self._output = None
        self.folder_button.hide()
        self.storage.hide()
        self.check_rows.hide()
        self.checks.show()
        self._show_knowledge(None)
        altar: Altar | None = self.altar_picker.currentData()
        source = self._source_world
        source_package = self._source_package
        include_contents = self.import_chest_contents.isChecked()
        include_workstation_contents = self.import_workstation_contents.isChecked()
        include_animals = self.import_animals.isChecked()
        include_crops = self.import_crops.isChecked()
        destination = self._destination
        if altar:
            dimensions = " × ".join(f"{edge:g}" for edge in altar.dimensions_metres)
            self.claim_details.setText(f"{altar.display_name or altar.section.name}  ·  "
                                       f"Altar level {altar.level or 'unknown'}  ·  {dimensions} m")
            xyz = ", ".join(f"{value:g}" for value in altar.centre_metres)
            self.coordinate_line.setText(f"Placement coordinates (X, Y, Z)  ·  {xyz} m")
            self.coordinate_line.setToolTip(f"Voxel bounds {altar.minimum_voxels} to {altar.maximum_voxels}")
            self.coordinate_line.show()
        else:
            self.claim_details.setText("Select an altar to see the base size and location.")
            self.coordinate_line.hide()
        self._update_inputs()
        if altar is None or destination is None:
            self._status("Select files", "neutral")
            self.checks.setText("Select a source altar and a destination save to check for conflicts.")
            tone(self.checks, "neutral")
            self._message("Choose a base and the world where you want to add it.")
            return

        def prepare():
            if source_package is not None:
                package = source_package
            else:
                try:
                    package = build_base_package(source, str(altar.identity))
                except (SaveFormatError, DependencyUnavailable) as exc:
                    plan = plan_placement(altar_voxel_package(source.container.identity, altar), destination)
                    plan["blockers"].append(str(exc))
                    return None, plan
            return package, plan_base_import(package, destination, include_chest_contents=include_contents,
                                             include_animals=include_animals, include_crops=include_crops,
                                             include_workstation_contents=include_workstation_contents)

        self._status("Checking saves", "neutral")
        self.checks.setText("Checking where the base fits and whether an altar slot is free…")
        tone(self.checks, "neutral")
        self._run("Preparing preview…", prepare, self._show_plan, self.checks)

    def _show_plan(self, preview):
        self._package, self._plan = preview
        plan = self._plan
        locations = []
        for conflict in plan["conflicts"]:
            name = conflict["display_name"] or conflict["section"]
            reasons = conflict["reasons"]
            if "duplicate_altar_guid" in reasons and "overlapping_claim" in reasons:
                locations.append(f"{name} already occupies this location.")
            elif "duplicate_altar_guid" in reasons:
                locations.append(f"{name} already exists in this world.")
            else:
                locations.append(f"Would overlap {name}.")
        placement = self.check_values["Placement"]
        placement.setText("\n".join(locations) if locations else "No bases overlap this location.")
        tone(placement, "blocked" if locations else "neutral")

        count = plan["destination_altar_count"]
        incoming = plan["package"]["altar_level"]
        highest = plan["destination_highest_identified_altar_level"]
        if highest is not None:
            current = f"Highest in this world is level {highest}"
        else:
            current = "Highest in this world unknown" if count else "No altars in this world yet"
        self.check_values["Altar levels"].setText(f"This base is level {incoming} · {current}")
        for name, key in (("Altar slots", "altar_slots"), ("Water dispensers", "water_dispensers"),
                          ("Factories", "factories"), ("Animals and fish", "animals")):
            check = plan.get(key)
            value = self.check_values[name]
            self.check_captions[name].setVisible(bool(check))
            value.setVisible(bool(check))
            if check:
                in_use, added, limit = check["in_use"], check["incoming"], check["limit"]
                usage = "found" if name == "Factories" else "in use"
                capacity = f"{limit} allowed in this world" if limit is not None else "Limit unverified"
                value.setText(f"{in_use} {usage} + {added} to import · {capacity}")
                tone(value, "blocked" if limit is None or in_use + added > limit else "neutral")
        self.check_rows.show()
        self.checks.setText("\n".join(plan["blockers"]))
        self.checks.setVisible(bool(plan["blockers"]))
        ready = plan["can_import"]
        tone(self.checks, "blocked")
        self._status("Ready to import" if ready else "Import blocked", "ready" if ready else "blocked")
        self._show_knowledge(plan["predicted_altar_knowledge_additions"])
        count = plan["package"].get("object_count", 0)
        object_note = f"{count} placed object{'s' if count != 1 else ''}"
        chest_stacks = plan["package"].get("chest_stack_count", 0)
        if chest_stacks:
            object_note += f" · {chest_stacks} chest stacks"
        elif plan["package"].get("contains_storage"):
            object_note += " · Chests transfer empty"
        if workstation_stacks := plan["package"].get("workstation_stack_count"):
            object_note += f" · {workstation_stacks} workstation stacks"
        animals = plan["package"].get("animal_count", 0)
        if animals:
            object_note += f" · {animals} livestock and fish"
        crops = plan["package"].get("crop_count", 0)
        if crops:
            object_note += f" · {crops} planted crops"
        if moved := plan.get("quest_display_contents_moved"):
            displays = ", ".join(moved["displays"])
            object_note += (f"\nQuest pieces from these displays move into chests to preserve quest progress. "
                            f"{displays}.")
        self.storage.setText(object_note)
        self.storage.setVisible(self._package is not None)
        self._message("Makes a backup of this world save, then updates it." if ready else
                      "Resolve the checks above or choose another save.")
        self._update_inputs()

    def _show_knowledge(self, entries):
        table = self.knowledge_table
        table.setRowCount(len(entries or ()))
        if entries:
            for row, entry in enumerate(entries):
                table.setItem(row, 0, QTableWidgetItem(entry["label"]))
                table.setItem(row, 1, QTableWidgetItem(str(entry["id"])))
            table.setFixedHeight(table.horizontalHeader().sizeHint().height() + 30 * len(entries) + 3)
            self.knowledge_hint.hide()
            table.show()
        else:
            table.hide()
            if entries == []:
                text = "No new altar entries are expected."
            elif self._plan is not None:
                text = "The forecast is unavailable for these saves."
            else:
                text = "Expected entries appear after the destination check."
            self.knowledge_hint.setText(text)
            self.knowledge_hint.show()

    def _confirm_import(self):
        if not self._plan or not self._plan["can_import"] or self._destination_path is None:
            return
        package = self._package
        base_name = package.altar.display_name or "the selected base"
        box = QMessageBox(self)
        box.setWindowTitle("Import base")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Import {base_name} into {self._destination.name}?")
        box.setInformativeText("Close Enshrouded or the server before continuing. The app will "
                               "save a backup of this world file in the same folder, then update it.\n\n"
                               f"{self._destination_path}")
        confirm = box.addButton("Import base", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton() is confirm:
            self.replace_selected_save()

    def replace_selected_save(self):
        if self._task is not None or not self._plan or not self._plan["can_import"]:
            return
        package = self._package
        path = self._destination_path
        fingerprint = self._destination.container.fingerprint
        include_contents = self.import_chest_contents.isChecked()
        include_workstation_contents = self.import_workstation_contents.isChecked()
        include_animals = self.import_animals.isChecked()
        include_crops = self.import_crops.isChecked()

        def write():
            try:
                return replace_base_save(package, path, expected_fingerprint=fingerprint,
                                         include_chest_contents=include_contents, include_animals=include_animals,
                                         include_crops=include_crops,
                                         include_workstation_contents=include_workstation_contents)
            except DestinationChanged as exc:
                return exc

        def saved(result):
            if isinstance(result, DestinationChanged):
                self._destination = None
                self.destination_hint.setText("Changed since preview")
                self._refresh_preview()
                self._status("Refresh destination", "blocked")
                self._message(str(result), "blocked")
                return
            self._output = Path(result["output"])
            backup = Path(result["backup"])
            count = result["destination_altar_count"]
            self.destination_hint.setText(f"{self._output.name} · {count} altars")
            self.folder_button.show()
            self._destination = self._plan = self._package = None
            self._status("World updated", "ready")
            self._message(f"Updated {self._output.name}. Backup saved as {backup.name}.", "ready")
            self.footer_status.setToolTip(str(backup))
            self._update_inputs()

        self._run("Backing up and updating the world save…", write, saved)

    def _open_output_folder(self):
        if self._output:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._output.resolve().parent)))

    def _run(self, message, operation, success, error_label=None):
        self._message(message)
        task = Task(operation, self)
        self._task = task
        self._update_inputs()

        def finish():
            self._task = None
            self._update_inputs()
            if task.error:
                if error_label is not None:
                    error_label.setText(task.error)
                    error_label.show()
                if error_label is self.checks:
                    self._status("Import blocked", "blocked")
                    tone(self.checks, "blocked")
                self._message(task.error, "blocked")
            else:
                success(task.result)
            task.deleteLater()

        task.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.start()

    def _update_inputs(self):
        idle = self._task is None
        self.source_button.setEnabled(idle)
        self.destination_button.setEnabled(idle)
        self.import_chest_contents.setEnabled(idle)
        self.import_workstation_contents.setEnabled(idle)
        self.import_animals.setEnabled(idle)
        self.import_crops.setEnabled(idle)
        self.altar_picker.setEnabled(idle and self._source_world is not None and self.altar_picker.count() > 1)
        self.import_button.setEnabled(idle and bool(self._plan and self._plan["can_import"]))

    def _status(self, text, color):
        self.badge.setText(text)
        tone(self.badge, color)

    def _message(self, text, color="neutral"):
        self.footer_status.setText(text)
        self.footer_status.setToolTip("")
        tone(self.footer_status, color)

    def closeEvent(self, event):
        if self._task is not None or self.export_view._task is not None:
            event.ignore()
            return
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description="Open the Enshrouded Base Transfer desktop app")
    parser.add_argument("--source", type=Path, help="preselect a source save or base package")
    parser.add_argument("--destination", type=Path, help="preselect a destination save")
    args = parser.parse_args()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EnshroudedBaseTransfer.Desktop")
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Enshrouded Base Transfer")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI" if sys.platform == "win32" else "DejaVu Sans", 10))
    app.setStyleSheet(STYLES)
    window = TransferWindow()
    window.show()
    if args.source is not None:
        window.load_source(args.source, destination=args.destination)
    elif args.destination is not None:
        window.load_destination(args.destination)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
