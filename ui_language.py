"""Language selection and deferred text formatting for the desktop UI."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings, QTranslator
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QWidget


LANGUAGES = {
    "en": "English",
    "fr": "Français",
    "es": "Español",
    "pt_PT": "Português",
    "de": "Deutsch",
    "ru": "Русский",
    "zh_CN": "简体中文",
    "ko": "한국어",
    "pl": "Polski",
}


def with_cjk_fallback(app_root: Path, font: QFont) -> QFont:
    font_path = app_root / "languages" / "fonts" / "NotoSansCJK-Regular.ttc"
    if QFontDatabase.addApplicationFont(str(font_path)) >= 0:
        font.setFamilies([font.family(), "Noto Sans CJK SC", "Noto Sans CJK KR"])
    return font


@dataclass(frozen=True)
class Message:
    source: str
    values: dict


@dataclass(frozen=True)
class JoinedText:
    separator: str
    parts: tuple


def msg(source, **values):
    return Message(source, values)


def render(text):
    if isinstance(text, Message):
        template = QCoreApplication.translate("", text.source)
        return template.format_map({key: render(value) for key, value in text.values.items()})
    if isinstance(text, JoinedText):
        return text.separator.join(str(render(part)) for part in text.parts)
    return text


def localized(widget, text, setter="setText"):
    """Remember the current message so language changes can repaint existing widgets."""
    if not hasattr(widget, "_localized_text"):
        widget._localized_text = {}
    if isinstance(text, (Message, JoinedText)):
        widget._localized_text[setter] = text
    else:
        widget._localized_text.pop(setter, None)
    getattr(widget, setter)(render(text))


def retranslate_widgets(root):
    for widget in (root, *root.findChildren(QWidget)):
        for setter, message in getattr(widget, "_localized_text", {}).items():
            getattr(widget, setter)(render(message))


class UiLanguage:
    def __init__(self, app_root: Path):
        self.app = QCoreApplication.instance()
        self.directory = app_root / "languages"
        self.settings = QSettings(str(app_root / "settings.ini"), QSettings.Format.IniFormat)
        self.translator = None
        self.code = "en"
        self.select(self.settings.value("language", "en", type=str), save=False)

    def select(self, code, *, save=True):
        if code not in LANGUAGES:
            return False
        if code == self.code:
            return True
        translator = None
        if code != "en":
            translator = QTranslator()
            if not translator.load(str(self.directory / f"ensbase_{code}.qm")):
                return False
            if not self.app.installTranslator(translator):
                return False
        if self.translator is not None:
            self.app.removeTranslator(self.translator)
        self.translator = translator
        self.code = code
        if save:
            self.settings.setValue("language", code)
            self.settings.sync()
        return True
