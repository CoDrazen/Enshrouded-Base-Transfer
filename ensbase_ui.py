"""PySide6 desktop entry point for Enshrouded Base Transfer."""

import argparse
from itertools import count
import logging
import os
from pathlib import Path
import re
import sys
from uuid import UUID

APP_ROOT = Path(__file__).resolve().parent
BASE_BUILDS_DIR = APP_ROOT / "Base Builds"
sys.path.insert(0, str(APP_ROOT))

try:
    from PySide6.QtCore import QRect, QRectF, QSize, QThread, QTimer, Qt, QUrl, Signal
    from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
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
import portable_update
from ui_language import (
    LANGUAGES, JoinedText, Message, UiLanguage, localized, msg, render, retranslate_widgets, with_cjk_fallback,
)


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
QLabel#collectionWarning { color: #f0bc80; }
QLabel#footerStatus[tone="ready"] { color: #a9e6c7; }
QFrame#panel { background: #1a2225; border: 1px solid #303d41; border-radius: 14px; }
QFrame#updateBar { background: #29271e; border: 1px solid #625542; border-radius: 8px; }
QFrame#updateBar QPushButton { padding: 3px 10px; min-height: 20px; }
QLabel#updateStatus { color: #f3d3a6; }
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

PACKAGE_SUFFIX = ".ensbase"
SOURCE_FILES = ((msg("Enshrouded files"), "*.ksd *.ksd.backup-* *.ensbase"), (msg("All files"), "*"))
WORLD_FILES = ((msg("Enshrouded world saves"), "world*.ksd world*.ksd.backup-*"),
               (msg("Other save filenames"), "*.ksd *.ksd.backup-*"), (msg("All files"), "*"))
PACKAGE_FILES = ((msg("Enshrouded base packages"), f"*{PACKAGE_SUFFIX}"),)


def file_filters(filters):
    return ";;".join(f"{render(caption)} ({patterns})" for caption, patterns in filters)


def altar_count(count):
    return msg("{count} altar", count=count) if count == 1 else msg("{count} altars", count=count)


def stack_count(count):
    return msg("{count} stack", count=count) if count == 1 else msg("{count} stacks", count=count)


def chest_stacks(count):
    return (msg("{count} chest stack", count=count) if count == 1
            else msg("{count} chest stacks", count=count))


def workstation_stacks(count):
    return (msg("{count} workstation stack", count=count) if count == 1
            else msg("{count} workstation stacks", count=count))


def crop_count(count):
    return (msg("{count} planted crop", count=count) if count == 1
            else msg("{count} planted crops", count=count))


class PackageAlreadyExists(FileExistsError):
    pass


PROBLEM_MESSAGES = {message.source: message for message in (
    msg("This save has no supported world object data for base export."),
    msg("This world save format is unsupported for base export."),
    msg("This save uses multiple world object sections, which base export does not support."),
    msg("Older world save format. Load and save a copy in Enshrouded 1.0, "
        "then select the upgraded save to export its base."),
    msg("Select a complete base package created with export-base."),
    msg("A voxel-only package lacks the altar entity and placed objects. Use export-base."),
    msg("Cannot verify destination altar knowledge for this import"),
    msg("An incoming altar name or sign conflicts with text in the destination world."),
    msg("This package contains an animal outside the supported livestock and fish records."),
    msg("Could not find clear floor space near the imported altar for the Quest Pieces chests."),
    msg("The quest pieces would need more than two chests."),
    msg("Destination has an overlapping claim or duplicate altar GUID"),
    msg("The destination changed since preview. Select it again to refresh."),
    msg("The destination changed while the import was being prepared."),
    msg("Not an SV2C save"), msg("Save is shorter than the SV2C header"),
    msg("Legacy KSC1 saves are not supported by this parser"),
    msg("Unsupported base package version"), msg("Unsupported voxel package version"),
)}

PROBLEM_PATTERNS = (
    (r"Could not verify the altar limit at Flame level (?P<level>\d+)\.",
     msg("Could not verify the altar limit at Flame level {level}.")),
    (r"Altar limit exceeded\. This would use (?P<used>\d+) of (?P<limit>\d+) altar slots at Flame level (?P<level>\d+)\.",
     msg("Altar limit exceeded. This would use {used} of {limit} altar slots at Flame level {level}.")),
    (r"Could not verify the water dispenser limit at Flame level (?P<level>\d+)\.",
     msg("Could not verify the water dispenser limit at Flame level {level}.")),
    (r"Water dispenser limit exceeded\. This would use (?P<used>\d+) of (?P<limit>\d+) dispensers at Flame level (?P<level>\d+)\.",
     msg("Water dispenser limit exceeded. This would use {used} of {limit} dispensers at Flame level {level}.")),
    (r"Animal limit exceeded\. This would use (?P<used>\d+) of (?P<limit>\d+) animal slots\.",
     msg("Animal limit exceeded. This would use {used} of {limit} animal slots.")),
    (r"Could not fit (?P<added>\d+) more factories within the world limit of (?P<limit>\d+)\. "
     r"The save has (?P<used>\d+) matching factory records\.",
     msg("Workstation limit exceeded. This world has {used} and allows {limit}. The base would add {added}.")),
    (r"Could not verify the water dispenser count\. (?P<detail>.+)",
     msg("Could not verify the water dispenser count. {detail}")),
    (r"Could not verify the animal count\. (?P<detail>.+)",
     msg("Could not verify the animal count. {detail}")),
    (r"The destination changed during import\. Backup saved as (?P<file>.+)\.",
     msg("The destination changed during import. Backup saved as {file}.")),
    (r"Another import is using this save, or an interrupted import left (?P<file>.+)\.",
     msg("Another import is using this save, or an interrupted import left {file}.")),
    (r"Invalid transfer package: (?P<detail>.+)", msg("Invalid transfer package: {detail}")),
)


def problem_text(error):
    if isinstance(error, Message):
        return error
    if isinstance(error, PackageAlreadyExists):
        return msg("{file} already exists. Choose a different filename.", file=str(error))
    detail = str(error)
    if detail in PROBLEM_MESSAGES:
        return PROBLEM_MESSAGES[detail]
    for pattern, message in PROBLEM_PATTERNS:
        if match := re.fullmatch(pattern, detail):
            return Message(message.source, match.groupdict())
    return msg("Could not complete the operation. Details: {detail}", detail=detail)


KNOWLEDGE_LABELS = {
    689544339: msg("First altar placed"),
    795779426: msg("First altar journal entry"),
    1386438607: msg("Altar level 1 or higher"),
    2296634838: msg("Two or more altars"),
    1431313596: msg("Altar level 2 or higher"),
    1398506791: msg("Flame upgrade journal hint"),
    2379528167: msg("Altar level 3 or higher"),
    2448438508: msg("Altar level 4"),
}
DISPLAY_NAMES = {message.source: message for message in (
    msg("Alchemist wall hanging"), msg("Drak relief"), msg("Pikemead statue"),
    msg("Orrery display pillar"),
)}
COLLECTION_NAMES = {**DISPLAY_NAMES, "Orrery": msg("Orrery")}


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
    widget = QLabel()
    localized(widget, text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if role:
        widget.setObjectName(role)
    return widget


def button(text):
    widget = QPushButton()
    localized(widget, text)
    return widget


def file_field(layout, title, action):
    layout.addWidget(label(title, "fieldCaption", wrap=True))
    row = QHBoxLayout()
    row.setSpacing(7)
    field = QLineEdit()
    field.setReadOnly(True)
    localized(field, msg("No file selected"), "setPlaceholderText")
    localized(field, title, "setAccessibleName")
    row.addWidget(field, 1)
    browse = button(msg("Browse…"))
    localized(browse, msg("Browse for {file}", file=title), "setAccessibleName")
    browse.clicked.connect(action)
    row.addWidget(browse)
    layout.addLayout(row)
    hint = label("", "muted", wrap=True)
    hint.hide()
    layout.addWidget(hint)
    return field, browse, hint


def show_file(field, path):
    field.setText(path.name)
    field.setToolTip(str(path))


def show_world(field, hint, path, world):
    count = len(world.altars)
    name = world.name.strip()
    if name:
        field.setText(name)
    filename = f"{path.name} · " if name else ""
    localized(hint, JoinedText("", (filename, altar_count(count))))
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


class Picker(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#b8c6c2" if self.isEnabled() else "#788685"), 1.5))
        x, y = self.width() - 17, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)


class AltarPicker(Picker):
    def __init__(self):
        super().__init__()
        self.item_labels = []

    def set_item_label(self, text):
        self.set_altars(())
        self.item_labels[0] = text
        self.retranslate_items()

    def set_altars(self, altars):
        self.blockSignals(True)
        self.clear()
        self.item_labels.clear()
        if len(altars) != 1:
            self.item_labels.append(msg("Select a base") if altars else msg("No bases in this save"))
            self.addItem(render(self.item_labels[-1]))
        for altar in altars:
            name = altar.display_name or altar.section.name
            level = altar.level if altar.level is not None else msg("unknown")
            self.item_labels.append(msg("{name}  ·  Level {level}", name=name, level=level))
            self.addItem(render(self.item_labels[-1]), altar)
        self.blockSignals(False)

    def retranslate_items(self):
        self.blockSignals(True)
        for index, text in enumerate(self.item_labels):
            self.setItemText(index, render(text))
        self.blockSignals(False)


class ExtrasSwitch(QCheckBox):
    MIN_TRACK_WIDTH = 40
    TRACK_HEIGHT = 18
    LABEL_GAP = 12
    TEXT_FLAGS = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap

    def __init__(self, text):
        super().__init__()
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        localized(self, text)

    def setText(self, text):
        super().setText(text)
        if self.isVisible():
            self.setMinimumHeight(self.heightForWidth(self.width()))

    def _switch_font(self):
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def _track_width(self):
        metrics = QFontMetrics(self._switch_font())
        state_width = max(metrics.horizontalAdvance(render(msg("On"))), metrics.horizontalAdvance(render(msg("Off"))))
        return max(self.MIN_TRACK_WIDTH, state_width + self.TRACK_HEIGHT + 2)

    def sizeHint(self):
        metrics = self.fontMetrics()
        return QSize(self._track_width() + self.LABEL_GAP + metrics.horizontalAdvance(self.text()) + 2,
                     max(self.TRACK_HEIGHT + 6, metrics.height() + 8))

    def minimumSizeHint(self):
        return QSize(self._track_width() + self.LABEL_GAP, self.sizeHint().height())

    def heightForWidth(self, width):
        label_width = width - self._track_width() - self.LABEL_GAP - 2
        label_rect = QRect(0, 0, max(1, label_width), 0)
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
        track_width = self._track_width()
        track = QRectF(2, (self.height() - self.TRACK_HEIGHT) / 2, track_width, self.TRACK_HEIGHT)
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

        painter.setFont(self._switch_font())
        painter.setPen(QColor(ink))
        thumb_area = diameter + inset + 2
        state_label = track.adjusted(2, 0, -thumb_area, 0) if checked else track.adjusted(thumb_area, 0, -2, 0)
        painter.drawText(state_label, Qt.AlignmentFlag.AlignCenter,
                         render(msg("On") if checked else msg("Off")))

        painter.setFont(self.font())
        painter.setPen(QColor("#f0eee7" if enabled else "#9ca7a7"))
        text_rect = self.rect().adjusted(track_width + self.LABEL_GAP, 0, -2, 0)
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
            self.error = exc
        except Exception:
            logging.exception("Unexpected base transfer error")
            self.error = msg("An unexpected error stopped the operation. See the terminal for details.")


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
        inputs_layout.addWidget(label(msg("Select a base"), "panelTitle"))
        self.world_field, self.world_button, self.world_hint = file_field(
            inputs_layout, msg("World save"), self._choose_world)
        inputs_layout.addWidget(label(msg("Base"), "fieldCaption"))
        self.altar_picker = AltarPicker()
        localized(self.altar_picker, msg("Base to export"), "setAccessibleName")
        self.altar_picker.set_item_label(msg("Choose a world save first"))
        self.altar_picker.currentIndexChanged.connect(self._selection_changed)
        inputs_layout.addWidget(self.altar_picker)
        panels.addWidget(inputs, 0, Qt.AlignmentFlag.AlignTop)

        options = QFrame()
        options.setObjectName("panel")
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(22, 17, 22, 19)
        options_layout.setSpacing(13)
        self.save_format_heading = label(msg("Older world save format"), "panelTitle")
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
        extras_layout.addWidget(label(msg("Export options"), "panelTitle"))
        extras_layout.addWidget(label(msg("Base packages are for Enshrouded 1.0 world saves."), "muted", wrap=True))
        extras_layout.addWidget(divider())
        self.export_chest_contents = ExtrasSwitch(msg("Include chest contents"))
        extras_layout.addWidget(self.export_chest_contents)
        self.export_workstation_contents = ExtrasSwitch(msg("Include workstation contents"))
        localized(self.export_workstation_contents, msg("Transfers stored items. Crafting queues are cleared."), "setToolTip")
        extras_layout.addWidget(self.export_workstation_contents)
        self.export_animals = ExtrasSwitch(msg("Include livestock and released fish"))
        localized(self.export_animals, msg("Includes farm animals and fish released into ponds inside the build area."), "setToolTip")
        extras_layout.addWidget(self.export_animals)
        self.export_crops = ExtrasSwitch(msg("Include planted crops"))
        extras_layout.addWidget(self.export_crops)
        options_layout.addWidget(self.export_options)
        right_column = QVBoxLayout()
        right_column.addWidget(options)
        right_column.addStretch()
        panels.addLayout(right_column, 1)
        layout.addLayout(panels, 1)
        layout.addWidget(divider())
        self.status = label(msg("Packages are saved in Base Builds by default."), "footerStatus", wrap=True)

        actions = QHBoxLayout()
        actions.addWidget(self.status, 1)
        self.folder_button = button(msg("Open export folder"))
        self.folder_button.clicked.connect(self._open_output_folder)
        self.folder_button.hide()
        actions.addWidget(self.folder_button)
        self.export_button = button(msg("Export base…"))
        self.export_button.setObjectName("primary")
        self.export_button.setMinimumWidth(175)
        self.export_button.clicked.connect(self._save_package)
        actions.addWidget(self.export_button)
        layout.addLayout(actions)
        self._update_inputs()

    def _choose_world(self):
        start = world_start_directory(self._world_path)
        filename, _ = QFileDialog.getOpenFileName(self, render(msg("Select world to export from")),
                                                 str(start), file_filters(WORLD_FILES))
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
        self.altar_picker.set_item_label(msg("Reading world…"))
        self._run(msg("Reading world save…"), lambda: read_world(path), self._show_world)

    def _show_world(self, world):
        self._world = world
        show_world(self.world_field, self.world_hint, self._world_path, world)
        older_world = is_older_world_format(world)
        if older_world:
            note = msg(
                "1. To keep the old version of this world, make a backup copy of the entire save folder first.\n\n"
                "2. Open this world in Enshrouded 1.0 and enter it with your character. "
                "Return to the main menu to save it in the 1.0 format.\n\n"
                "3. Come back here, click Browse, and select the updated world save. Then choose the base to export."
            )
        else:
            blocker = base_export_blocker(world)
            note = problem_text(blocker) if blocker else ""
        self.save_format_heading.setVisible(older_world)
        localized(self.save_format_note, note)
        self.save_format_note.setVisible(bool(note))
        self.export_options.setVisible(not older_world)
        self.altar_picker.set_altars(world.altars)
        self._selection_changed()

    def _selection_changed(self):
        self.export_chest_contents.setChecked(False)
        self.export_workstation_contents.setChecked(False)
        self.export_animals.setChecked(False)
        self.export_crops.setChecked(False)
        self._message(msg("Packages are saved in Base Builds by default."))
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
            self._message(msg("Could not open Base Builds. {detail}", detail=str(exc)), "blocked")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, render(msg("Save base package")), str(suggested), file_filters(PACKAGE_FILES),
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
                raise PackageAlreadyExists(path.name) from exc
            return path, package

        self._run(msg("Exporting base…"), write, self._show_saved_package)

    def _show_saved_package(self, result):
        path, package = result
        self._output = path
        extras = []
        if self.export_chest_contents.isChecked():
            extras.append(chest_stacks(package.chest_stack_count) if package.chest_stack_count
                          else msg("no chest items found"))
        if self.export_workstation_contents.isChecked():
            extras.append(workstation_stacks(package.workstation_stack_count) if package.workstation_stack_count
                          else msg("no workstation items found"))
        if self.export_animals.isChecked():
            extras.append(msg("{count} livestock and fish", count=package.animal_count) if package.animal_count
                          else msg("no livestock or released fish found"))
        if self.export_crops.isChecked():
            extras.append(crop_count(package.crop_count) if package.crop_count else msg("no planted crops found"))
        summary = (JoinedText(" · ", (msg("Saved {file}", file=path.name), *extras)) if extras
                   else msg("Saved {file}.", file=path.name))
        self._message(summary, "ready")
        localized(self.status, str(path), "setToolTip")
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
                    self.altar_picker.set_item_label(msg("Choose a world save"))
                self._message(problem_text(task.error), "blocked")
            else:
                success(task.result)
            self._update_inputs()
            task.deleteLater()

        task.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.start()

    def _message(self, text, color="neutral"):
        localized(self.status, text)
        localized(self.status, "", "setToolTip")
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
    update_progress = Signal(int)
    update_unpacking = Signal()

    def __init__(self, language=None):
        super().__init__()
        self.language = language if language is not None else UiLanguage(APP_ROOT)
        self.setWindowTitle("Enshrouded Base Transfer")
        icon = flame_icon()
        QApplication.setWindowIcon(icon)
        self.setWindowIcon(icon)
        self.resize(1090, 700)
        self.setMinimumSize(840, 600)
        self._task = None
        self._update_task = None
        self._update_release = None
        self._update_stage = None
        self._installer = None
        self._installed_version = portable_update.installed_version(APP_ROOT)
        self._source_world: World | None = None
        self._source_package: BasePackage | None = None
        self._destination: World | None = None
        self._destination_path: Path | None = None
        self._package: BasePackage | None = None
        self._plan = None
        self._output: Path | None = None
        self._build()
        self._refresh_preview()
        self.update_progress.connect(self._show_update_progress)
        self.update_unpacking.connect(self._show_update_unpacking)
        result = portable_update.update_result(APP_ROOT)
        if result:
            self._show_update_result(result)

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
        heading.addWidget(label(msg("Export bases and import them into world saves"), "subtitle", wrap=True))
        header.addLayout(heading, 1)
        self.check_updates_button = button(msg("Check for updates"))
        self.check_updates_button.clicked.connect(self._check_updates)
        header.addWidget(self.check_updates_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.language_picker = Picker()
        self.language_picker.setMinimumWidth(116)
        localized(self.language_picker, msg("Interface language"), "setAccessibleName")
        localized(self.language_picker, msg("Interface language"), "setToolTip")
        for code, name in LANGUAGES.items():
            self.language_picker.addItem(name, code)
        self.language_picker.setCurrentIndex(self.language_picker.findData(self.language.code))
        self.language_picker.currentIndexChanged.connect(self._change_language)
        header.addWidget(self.language_picker, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)
        layout.addSpacing(12)
        layout.addWidget(divider())
        layout.addSpacing(12)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.tabs, 1)
        import_view = QWidget()
        self.tabs.addTab(import_view, render(msg("Import")))
        self.export_view = ExportView()
        self.tabs.addTab(self.export_view, render(msg("Export")))
        self._build_update_bar(layout)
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
        self.folder_button = button(msg("Open save folder"))
        self.folder_button.setVisible(False)
        self.folder_button.clicked.connect(self._open_output_folder)
        footer.addWidget(self.folder_button)
        self.import_button = button(msg("Import base…"))
        self.import_button.setObjectName("primary")
        self.import_button.setMinimumWidth(175)
        self.import_button.clicked.connect(self._confirm_import)
        footer.addWidget(self.import_button)
        layout.addLayout(footer)

    def _build_update_bar(self, layout):
        self.update_bar = QWidget()
        wrap = QVBoxLayout(self.update_bar)
        wrap.setContentsMargins(0, 7, 0, 0)
        frame = QFrame()
        frame.setObjectName("updateBar")
        wrap.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(11, 6, 8, 6)
        row.setSpacing(8)
        self.update_label = label("", "updateStatus", wrap=True)
        row.addWidget(self.update_label, 1)
        self.release_button = button(msg("View release on GitHub"))
        self.release_button.clicked.connect(self._open_release)
        row.addWidget(self.release_button)
        self.install_button = button(msg("Update now"))
        self.install_button.clicked.connect(self._install_update)
        row.addWidget(self.install_button)
        self.update_bar.hide()
        layout.addWidget(self.update_bar)

    def _update_message(self, message, *, details="", offer=False):
        localized(self.update_label, message)
        self.update_label.setToolTip(details)
        self.release_button.setVisible(offer)
        can_install = offer and self._update_release.digest and portable_update.is_portable(APP_ROOT)
        self.install_button.setVisible(bool(can_install))
        self.install_button.setEnabled(self._update_task is None)
        if self.update_bar.isHidden():
            self.update_bar.show()
            if self.isVisible() and not self.isMaximized() and not self.isFullScreen():
                room = self.screen().availableGeometry().bottom() - self.frameGeometry().bottom()
                self.resize(self.width(), self.height() + max(0, min(room, self.update_bar.sizeHint().height())))

    def _run_update_task(self, operation, success, error_message):
        task = Task(operation, self)
        self._update_task = task
        self.check_updates_button.setEnabled(False)
        self.install_button.setEnabled(False)

        def finish():
            self._update_task = None
            self.check_updates_button.setEnabled(True)
            self.install_button.setEnabled(True)
            if task.error:
                self._update_message(error_message, details=str(task.error), offer=self._update_release is not None)
            else:
                success(task.result)
            task.deleteLater()

        task.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.start()

    def _check_updates(self):
        if self._update_task is not None or self._update_stage is not None:
            return
        self._update_release = None
        self._update_message(msg("Checking for updates…"))

        def checked(release):
            self._update_release = release
            if release is None:
                self._update_message(msg("You’re up to date ({version}).", version=self._installed_version))
            else:
                self._update_message(msg("{version} is available. Installed version {installed}.",
                                         version=release.version, installed=self._installed_version), offer=True)

        self._run_update_task(lambda: portable_update.check_for_update(self._installed_version), checked,
                              msg("Could not check GitHub for updates."))

    def _open_release(self):
        if self._update_release is not None:
            QDesktopServices.openUrl(QUrl(self._update_release.page))

    def _install_update(self):
        if self._update_task is not None or self._update_release is None:
            return
        if self._update_stage is not None:
            self._restart_for_update()
            return
        release = self._update_release
        self._show_update_progress(0)

        def prepare():
            portable_update.clear_finished_update(APP_ROOT)
            return portable_update.prepare_update(APP_ROOT, release, self.update_progress.emit,
                                                  self.update_unpacking.emit)

        def prepared(stage):
            self._update_stage = stage
            self.check_updates_button.setEnabled(False)
            self._restart_for_update()

        self._run_update_task(prepare, prepared, msg("Could not prepare the update. Try again or download it on GitHub."))

    def _show_update_progress(self, percent):
        self._update_message(msg("Downloading update… {percent}%", percent=percent), offer=True)

    def _show_update_unpacking(self):
        self._update_message(msg("Preparing the update…"), offer=True)

    def _restart_for_update(self):
        if self._task is not None or self.export_view._task is not None:
            self._update_message(msg("Update ready. Finish your transfer, then choose Update now."), offer=True)
            return
        try:
            self.language.settings.sync()
            self._installer = portable_update.launch_installer(self._update_stage, sys.argv[1:])
        except OSError as exc:
            self._update_message(msg("Could not start the installer."), details=str(exc), offer=True)
            return
        QApplication.quit()

    def _show_update_result(self, result):
        status = result.get("status")
        if status == "updated":
            message = msg("Updated to {version}.", version=self._installed_version)
        elif status == "rolled_back":
            message = msg("The update failed. The previous version was restored.")
        else:
            message = msg("The update could not be restored. Recovery files are in .ebt-update.")
        self._update_message(message, details=result.get("details", ""))
        if status in ("updated", "rolled_back"):
            QTimer.singleShot(1500, self._clean_update_files)

    def _clean_update_files(self):
        if self._update_task is not None or self._update_stage is not None:
            return
        task = Task(lambda: portable_update.clear_finished_update(APP_ROOT), self)
        self._update_task = task
        self.check_updates_button.setEnabled(False)

        def finish():
            self._update_task = None
            self.check_updates_button.setEnabled(True)
            task.deleteLater()

        task.finished.connect(finish, Qt.ConnectionType.QueuedConnection)
        task.start()

    def _change_language(self, index):
        if not self.language.select(self.language_picker.itemData(index)):
            self.language_picker.blockSignals(True)
            self.language_picker.setCurrentIndex(self.language_picker.findData(self.language.code))
            self.language_picker.blockSignals(False)
            self._message(msg("Could not load the selected language."), "blocked")
            return
        retranslate_widgets(self)
        self.tabs.setTabText(0, render(msg("Import")))
        self.tabs.setTabText(1, render(msg("Export")))
        self.altar_picker.retranslate_items()
        self.export_view.altar_picker.retranslate_items()
        self._fit_check_captions()
        self._knowledge_headers()
        if self._plan is not None:
            self._show_knowledge(self._plan["predicted_altar_knowledge_additions"])
        for switch in self.findChildren(ExtrasSwitch):
            switch.update()

    def _build_inputs(self):
        frame = QFrame()
        frame.setObjectName("panel")
        frame.setFixedWidth(327)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(19, 14, 19, 14)
        layout.setSpacing(6)
        layout.addWidget(label(msg("Select files"), "panelTitle"))

        self.source_field, self.source_button, self.source_hint = file_field(
            layout, msg("Source save or base package"), self._choose_source)
        self.altar_label = label(msg("Flame altar"), "fieldCaption")
        self.altar_label.hide()
        layout.addWidget(self.altar_label)
        self.altar_picker = AltarPicker()
        localized(self.altar_picker, msg("Flame altar"), "setAccessibleName")
        self.altar_picker.currentIndexChanged.connect(self._refresh_preview)
        self.altar_picker.hide()
        layout.addWidget(self.altar_picker)
        layout.addSpacing(layout.spacing())
        layout.addWidget(divider())
        layout.addSpacing(layout.spacing())
        self.destination_field, self.destination_button, self.destination_hint = file_field(
            layout, msg("Destination world save"), self._choose_destination)
        self.import_extras_divider = QWidget()
        self.import_extras_divider.setObjectName("importExtrasDivider")
        extras_divider_layout = QVBoxLayout(self.import_extras_divider)
        extras_divider_layout.setContentsMargins(0, layout.spacing(), 0, layout.spacing())
        extras_divider_layout.addWidget(divider())
        self.import_extras_divider.hide()
        layout.addWidget(self.import_extras_divider)
        self.import_chest_contents = ExtrasSwitch(msg("Bring chest contents"))
        self.import_chest_contents.hide()
        self.import_chest_contents.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_chest_contents)
        self.import_workstation_contents = ExtrasSwitch(msg("Bring workstation contents"))
        localized(self.import_workstation_contents, msg("Transfers stored items. Crafting queues are cleared."), "setToolTip")
        self.import_workstation_contents.hide()
        self.import_workstation_contents.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_workstation_contents)
        self.import_animals = ExtrasSwitch(msg("Bring livestock and released fish"))
        self.import_animals.hide()
        self.import_animals.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_animals)
        self.import_crops = ExtrasSwitch(msg("Bring planted crops"))
        self.import_crops.hide()
        self.import_crops.toggled.connect(self._refresh_preview)
        layout.addWidget(self.import_crops)
        self.keep_quest_items_on_display = ExtrasSwitch(msg("Keep quest items on display"))
        localized(self.keep_quest_items_on_display, msg("Turn on Bring chest contents to use this option."), "setToolTip")
        self.keep_quest_items_on_display.hide()
        self.keep_quest_items_on_display.toggled.connect(self._refresh_preview)
        layout.addWidget(self.keep_quest_items_on_display)
        return frame

    def _build_preview(self):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(22, 17, 22, 19)
        layout.setSpacing(11)
        heading = QHBoxLayout()
        heading.addWidget(label(msg("Import preview"), "panelTitle", wrap=True), 1)
        self.badge = label("", "badge")
        heading.addWidget(self.badge)
        layout.addLayout(heading)
        layout.addWidget(divider())

        self.claim_details = label("", "sectionTitle", wrap=True)
        layout.addWidget(self.claim_details)
        self.coordinate_line = label("", "muted", wrap=True)
        self.coordinate_line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.coordinate_line)
        layout.addSpacing(1)

        layout.addWidget(divider())
        layout.addWidget(label(msg("Destination checks"), "sectionTitle"))
        self.check_rows = QWidget()
        self.check_rows.setObjectName("checkRows")
        rows = QGridLayout(self.check_rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setHorizontalSpacing(16)
        rows.setVerticalSpacing(5)
        rows.setColumnStretch(1, 1)
        self.check_captions = {}
        self.check_values = {}
        captions = {
            "Placement": msg("Placement"), "Altar slots": msg("Altar slots"),
            "Altar levels": msg("Altar levels"), "Water dispensers": msg("Water dispensers"),
            "Factories": msg("Factories"), "Animals and fish": msg("Animals and fish"),
        }
        for row, (name, heading) in enumerate(captions.items()):
            caption = label(heading, "checkName", wrap=True)
            rows.addWidget(caption, row, 0, Qt.AlignmentFlag.AlignTop)
            value = label("", "checkValue", wrap=True)
            localized(value, heading, "setAccessibleName")
            rows.addWidget(value, row, 1)
            self.check_captions[name] = caption
            self.check_values[name] = value
        self._fit_check_captions()
        localized(self.check_values["Altar levels"], msg("An altar's level determines its protected build area."), "setToolTip")
        layout.addWidget(self.check_rows)
        self.checks = label("", "checks", wrap=True)
        layout.addWidget(self.checks)
        self.storage = label("", "muted", wrap=True)
        self.storage.hide()
        layout.addWidget(self.storage)
        self.collection_warning = label("", "collectionWarning", wrap=True)
        self.collection_warning.hide()
        layout.addWidget(self.collection_warning)
        layout.addWidget(divider())

        layout.addWidget(label(msg("Expected altar knowledge on load"), "sectionTitle", wrap=True))
        self.knowledge_hint = label("", "muted", wrap=True)
        layout.addWidget(self.knowledge_hint)
        self.knowledge_table = QTableWidget(0, 2)
        localized(self.knowledge_table, msg("Expected altar knowledge entries"), "setAccessibleName")
        self._knowledge_headers()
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
        columns.sectionResized.connect(self._fit_knowledge_table)
        layout.addWidget(self.knowledge_table)
        return frame

    def _knowledge_headers(self):
        self.knowledge_table.setHorizontalHeaderLabels([render(msg("Entry")), render(msg("Knowledge ID"))])

    def _fit_check_captions(self):
        for caption in self.check_captions.values():
            caption.ensurePolished()
        width = min(145, max(caption.fontMetrics().horizontalAdvance(caption.text())
                             for caption in self.check_captions.values()))
        self.check_rows.layout().setColumnMinimumWidth(0, width)

    def _fit_knowledge_table(self):
        table = self.knowledge_table
        if table.rowCount():
            table.resizeRowsToContents()
            table.setFixedHeight(table.horizontalHeader().sizeHint().height() + table.verticalHeader().length() + 3)

    def _choose_source(self):
        try:
            BASE_BUILDS_DIR.mkdir(exist_ok=True)
            start = BASE_BUILDS_DIR
        except OSError:
            start = Path.home()
        filename, _ = QFileDialog.getOpenFileName(self, render(msg("Select source")), str(start),
                                                 file_filters(SOURCE_FILES))
        if filename:
            self.load_source(Path(filename))

    def _choose_destination(self):
        start = world_start_directory(self._destination_path)
        filename, _ = QFileDialog.getOpenFileName(self, render(msg("Select destination save")),
                                                 str(start), file_filters(WORLD_FILES))
        if filename:
            self.load_destination(Path(filename))

    def load_source(self, path: Path, *, destination: Path | None = None):
        if self._task is not None:
            return
        self._source_world = self._source_package = None
        options = (self.import_chest_contents, self.import_workstation_contents, self.import_animals,
                   self.import_crops, self.keep_quest_items_on_display)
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
        self.altar_picker.set_altars(())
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
                    localized(self.import_chest_contents, msg(
                        "Bring chest contents ({count})", count=stack_count(source.chest_stack_count)))
                    self.import_chest_contents.show()
                    self.keep_quest_items_on_display.setVisible(source.has_quest_display_contents)
                if source.workstation_stack_count:
                    localized(self.import_workstation_contents, msg(
                        "Bring workstation contents ({count})", count=stack_count(source.workstation_stack_count)))
                    self.import_workstation_contents.show()
                if source.animal_count:
                    localized(self.import_animals, msg("Bring livestock and fish ({count})", count=source.animal_count))
                    self.import_animals.show()
                if source.crop_count:
                    localized(self.import_crops, msg("Bring planted crops ({count})", count=source.crop_count))
                    self.import_crops.show()
                self.import_extras_divider.setVisible(any(not option.isHidden() for option in options))
            else:
                self._source_world = source
                altars = source.altars
                count = len(altars)
                localized(self.source_hint, JoinedText(" · ", (source.name, altar_count(count))))
                self.source_hint.show()
            self.altar_picker.set_altars(altars)
            choose_altar = len(altars) > 1
            self.altar_label.setVisible(choose_altar)
            self.altar_picker.setVisible(choose_altar)
            self._refresh_preview()
            if destination is not None:
                self.load_destination(destination)

        self._run(msg("Reading source…"), read_source, loaded, self.source_hint)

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

        self._run(msg("Reading destination…"), lambda: read_world(path), loaded, self.destination_hint)

    def _refresh_preview(self):
        self._package = self._plan = None
        self._output = None
        self.folder_button.hide()
        self.storage.hide()
        self.collection_warning.hide()
        self.check_rows.hide()
        self.checks.show()
        self._show_knowledge(None)
        altar: Altar | None = self.altar_picker.currentData()
        source = self._source_world
        source_package = self._source_package
        include_contents = self.import_chest_contents.isChecked()
        if not include_contents and self.keep_quest_items_on_display.isChecked():
            self.keep_quest_items_on_display.blockSignals(True)
            self.keep_quest_items_on_display.setChecked(False)
            self.keep_quest_items_on_display.blockSignals(False)
        keep_on_display = include_contents and self.keep_quest_items_on_display.isChecked()
        include_workstation_contents = self.import_workstation_contents.isChecked()
        include_animals = self.import_animals.isChecked()
        include_crops = self.import_crops.isChecked()
        destination = self._destination
        if altar:
            dimensions = " × ".join(f"{edge:g}" for edge in altar.dimensions_metres)
            localized(self.claim_details, msg(
                "{name}  ·  Altar level {level}  ·  {dimensions} m", name=altar.display_name or altar.section.name,
                level=altar.level or msg("unknown"), dimensions=dimensions))
            xyz = ", ".join(f"{value:g}" for value in altar.centre_metres)
            localized(self.coordinate_line, msg("Placement coordinates (X, Y, Z)  ·  {xyz} m", xyz=xyz))
            localized(self.coordinate_line, msg("Voxel bounds {minimum} to {maximum}",
                      minimum=altar.minimum_voxels, maximum=altar.maximum_voxels), "setToolTip")
            self.coordinate_line.show()
        else:
            localized(self.claim_details, msg("Select an altar to see the base size and location."))
            self.coordinate_line.hide()
        self._update_inputs()
        if altar is None or destination is None:
            self._status(msg("Select files"), "neutral")
            localized(self.checks, msg("Select a source altar and a destination save to check for conflicts."))
            tone(self.checks, "neutral")
            self._message(msg("Choose a base and the world where you want to add it."))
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
                                             include_workstation_contents=include_workstation_contents,
                                             keep_quest_items_on_display=keep_on_display)

        self._status(msg("Checking saves"), "neutral")
        localized(self.checks, msg("Checking where the base fits and whether an altar slot is free…"))
        tone(self.checks, "neutral")
        self._run(msg("Preparing preview…"), prepare, self._show_plan, self.checks)

    def _show_plan(self, preview):
        self._package, self._plan = preview
        plan = self._plan
        locations = []
        for conflict in plan["conflicts"]:
            name = conflict["display_name"] or conflict["section"]
            reasons = conflict["reasons"]
            if "duplicate_altar_guid" in reasons and "overlapping_claim" in reasons:
                locations.append(msg("{name} already occupies this location.", name=name))
            elif "duplicate_altar_guid" in reasons:
                locations.append(msg("{name} already exists in this world.", name=name))
            else:
                locations.append(msg("Would overlap {name}.", name=name))
        placement = self.check_values["Placement"]
        localized(placement, JoinedText("\n", tuple(locations)) if locations
                  else msg("No bases overlap this location."))
        tone(placement, "blocked" if locations else "neutral")

        count = plan["destination_altar_count"]
        incoming = plan["package"]["altar_level"]
        highest = plan["destination_highest_identified_altar_level"]
        if highest is not None:
            current = msg("Highest in this world is level {level}", level=highest)
        else:
            current = msg("Highest in this world unknown") if count else msg("No altars in this world yet")
        localized(self.check_values["Altar levels"], msg("This base is level {level} · {current}",
                                                       level=incoming, current=current))
        for name, key in (("Altar slots", "altar_slots"), ("Water dispensers", "water_dispensers"),
                          ("Factories", "factories"), ("Animals and fish", "animals")):
            check = plan.get(key)
            value = self.check_values[name]
            self.check_captions[name].setVisible(bool(check))
            value.setVisible(bool(check))
            if check:
                in_use, added, limit = check["in_use"], check["incoming"], check["limit"]
                capacity = (msg("{limit} allowed in this world", limit=limit) if limit is not None
                            else msg("Limit unverified"))
                usage = msg("{count} found", count=in_use) if name == "Factories" else msg("{count} in use", count=in_use)
                localized(value, msg("{usage} + {added} to import · {capacity}",
                                     usage=usage, added=added, capacity=capacity))
                tone(value, "blocked" if limit is None or in_use + added > limit else "neutral")
        self.check_rows.show()
        localized(self.checks, JoinedText("\n", tuple(problem_text(problem) for problem in plan["blockers"])))
        self.checks.setVisible(bool(plan["blockers"]))
        ready = plan["can_import"]
        tone(self.checks, "blocked")
        self._status(msg("Ready to import") if ready else msg("Import blocked"), "ready" if ready else "blocked")
        self._show_knowledge(plan["predicted_altar_knowledge_additions"])
        count = plan["package"].get("object_count", 0)
        extras = [msg("{count} placed object", count=count) if count == 1 else msg("{count} placed objects", count=count)]
        if count := plan["package"].get("chest_stack_count"):
            extras.append(chest_stacks(count))
        elif plan["package"].get("contains_storage"):
            extras.append(msg("Chests transfer empty"))
        if count := plan["package"].get("workstation_stack_count"):
            extras.append(workstation_stacks(count))
        animals = plan["package"].get("animal_count", 0)
        if animals:
            extras.append(msg("{count} livestock and fish", count=animals))
        crops = plan["package"].get("crop_count", 0)
        if crops:
            extras.append(crop_count(crops))
        object_note = JoinedText(" · ", tuple(extras))
        if moved := plan.get("quest_display_contents_moved"):
            displays = JoinedText(", ", tuple(DISPLAY_NAMES.get(name, name) for name in moved["displays"]))
            object_note = JoinedText("\n", (object_note, msg(
                "Quest Pieces chests needed near the altar · {count}\n"
                "Items from these displays go in the chests to preserve quest progress. {displays}.",
                count=moved["chest_count"], displays=displays)))
        localized(self.storage, object_note)
        self.storage.setVisible(self._package is not None)
        collections = plan.get("quest_collections_may_complete")
        if collections:
            names = tuple(entry["label"] for entry in collections)
            localized(self.collection_warning, msg(
                "The game may complete these collections on load. {collections}.",
                collections=JoinedText(", ", tuple(COLLECTION_NAMES.get(name, name) for name in names))))
        self.collection_warning.setVisible(bool(collections))
        self._message(msg("Makes a backup of this world save, then updates it.") if ready else
                      msg("Resolve the checks above or choose another save."))
        self._update_inputs()

    def _show_knowledge(self, entries):
        table = self.knowledge_table
        table.setRowCount(len(entries or ()))
        if entries:
            for row, entry in enumerate(entries):
                name = KNOWLEDGE_LABELS.get(entry["id"], entry["label"])
                table.setItem(row, 0, QTableWidgetItem(render(name)))
                table.setItem(row, 1, QTableWidgetItem(str(entry["id"])))
            self._fit_knowledge_table()
            self.knowledge_hint.hide()
            table.show()
        else:
            table.hide()
            if entries == []:
                text = msg("No new altar entries are expected.")
            elif self._plan is not None:
                text = msg("The forecast is unavailable for these saves.")
            else:
                text = msg("Expected entries appear after the destination check.")
            localized(self.knowledge_hint, text)
            self.knowledge_hint.show()

    def _confirm_import(self):
        if not self._plan or not self._plan["can_import"] or self._destination_path is None:
            return
        package = self._package
        base_name = package.altar.display_name or msg("the selected base")
        box = QMessageBox(self)
        box.setWindowTitle(render(msg("Import base")))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(render(msg("Import {base} into {world}?", base=base_name, world=self._destination.name)))
        details = render(msg("Close Enshrouded or the server before continuing. The app will "
                             "save a backup of this world file in the same folder, then update it."
                             "\n\n{path}", path=str(self._destination_path)))
        if self._plan.get("quest_collections_may_complete"):
            details += "\n\n" + self.collection_warning.text()
        box.setInformativeText(details)
        confirm = box.addButton(render(msg("Import base")), QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        cancel.setText(render(msg("Cancel")))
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
        keep_on_display = include_contents and self.keep_quest_items_on_display.isChecked()
        include_workstation_contents = self.import_workstation_contents.isChecked()
        include_animals = self.import_animals.isChecked()
        include_crops = self.import_crops.isChecked()

        def write():
            try:
                return replace_base_save(package, path, expected_fingerprint=fingerprint,
                                         include_chest_contents=include_contents, include_animals=include_animals,
                                         include_crops=include_crops,
                                         include_workstation_contents=include_workstation_contents,
                                         keep_quest_items_on_display=keep_on_display)
            except DestinationChanged as exc:
                return exc

        def saved(result):
            if isinstance(result, DestinationChanged):
                self._destination = None
                localized(self.destination_hint, msg("Changed since preview"))
                self._refresh_preview()
                self._status(msg("Refresh destination"), "blocked")
                self._message(problem_text(result), "blocked")
                return
            self._output = Path(result["output"])
            backup = Path(result["backup"])
            count = result["destination_altar_count"]
            localized(self.destination_hint, JoinedText(" · ", (self._output.name, altar_count(count))))
            self.folder_button.show()
            self._destination = self._plan = self._package = None
            self._status(msg("World updated"), "ready")
            self._message(msg("Updated {file}. Backup saved as {backup}.",
                              file=self._output.name, backup=backup.name), "ready")
            self.footer_status.setToolTip(str(backup))
            self._update_inputs()

        self._run(msg("Backing up and updating the world save…"), write, saved)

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
                error_text = problem_text(task.error)
                if error_label is not None:
                    localized(error_label, error_text)
                    error_label.show()
                if error_label is self.checks:
                    self._status(msg("Import blocked"), "blocked")
                    tone(self.checks, "blocked")
                self._message(error_text, "blocked")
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
        self.keep_quest_items_on_display.setEnabled(idle and self.import_chest_contents.isChecked())
        self.import_workstation_contents.setEnabled(idle)
        self.import_animals.setEnabled(idle)
        self.import_crops.setEnabled(idle)
        self.altar_picker.setEnabled(idle and self._source_world is not None and self.altar_picker.count() > 1)
        self.import_button.setEnabled(idle and bool(self._plan and self._plan["can_import"]))

    def _status(self, text, color):
        localized(self.badge, text)
        tone(self.badge, color)

    def _message(self, text, color="neutral"):
        localized(self.footer_status, text)
        self.footer_status.setToolTip("")
        tone(self.footer_status, color)

    def closeEvent(self, event):
        if self._task is not None or self.export_view._task is not None or self._update_task is not None:
            event.ignore()
            return
        if self._update_stage is not None and self._installer is None:
            portable_update.discard_prepared_update(self._update_stage)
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
    font = QFont("Segoe UI" if sys.platform == "win32" else "DejaVu Sans", 10)
    app.setFont(with_cjk_fallback(APP_ROOT, font))
    app.setStyleSheet(STYLES)
    window = TransferWindow()
    window.show()
    if args.source is not None:
        window.load_source(args.source, destination=args.destination)
    elif args.destination is not None:
        window.load_destination(args.destination)
    if os.environ.pop("ENSBASE_UPDATE_RESTART", "") == "1":
        ready = APP_ROOT / portable_update.STAGE_NAME / "ready"

        def report_install():
            result = portable_update.update_result(APP_ROOT)
            if result is not None:
                window._show_update_result(result)
            else:
                QTimer.singleShot(100, report_install)

        def ready_to_run():
            ready.touch()
            report_install()

        QTimer.singleShot(0, ready_to_run)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
