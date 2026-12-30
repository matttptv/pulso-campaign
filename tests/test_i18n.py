import ast
import re
from pathlib import Path

from app.core.pt import PT

APP = Path(__file__).parent.parent / "app"
IN_TEMPLATE = re.compile(r"""\bt\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
CALLS = {"t": 0, "Error": 0, "Unavailable": 0, "go": 1, "clean": 1}


def texts() -> set[str]:
    """Every text shown to a person: t(...) in templates, plus messages raised or flashed in Python."""
    found = set()
    for file in (APP / "web" / "templates").glob("*.html"):
        found |= {ast.literal_eval(match) for match in IN_TEMPLATE.findall(file.read_text(encoding="utf-8"))}
    for file in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if isinstance(node.func, ast.Call) and getattr(node.func.func, "id", "") == "translator":
                    name = "t"
                if name in CALLS and len(node.args) > CALLS[name]:
                    found |= {n.value for n in ast.walk(node.args[CALLS[name]])
                              if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 1}
    return found - {"open", "theme"}


def test_everything_has_a_translation():
    assert sorted(texts() - PT.keys()) == []


def test_no_leftover_translations():
    assert sorted(PT.keys() - texts()) == []


def test_placeholders_match():
    fields = re.compile(r"\{(\w+)\}")
    assert [k for k, v in PT.items() if set(fields.findall(k)) != set(fields.findall(v))] == []
