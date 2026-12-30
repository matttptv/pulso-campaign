from collections.abc import Callable
from datetime import date

from app.core.pt import PT

LANGUAGES = {"en": "English", "pt": "Português"}
MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "pt": ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"],
}
Translate = Callable[..., str]


def translator(language: str) -> Translate:
    """The English text is the key. Values fill the {placeholders}."""

    def translate(text: str, **values: object) -> str:
        if language == "pt":
            values = {name: PT.get(value, value) if name == "field" else value for name, value in values.items()}
        template = PT.get(text, text) if language == "pt" else text
        return template.format(**values) if values else template

    translate.language = language
    return translate


def show_date(value: date | None, language: str, year: bool = True) -> str:
    if value is None:
        return ""
    text = f"{value.day} {MONTHS[language][value.month - 1]}"
    return f"{text} {value.year}" if year else text
