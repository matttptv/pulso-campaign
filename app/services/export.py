import csv
import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.analytics import privacy
from app.core.i18n import Translate
from app.models import Campaign
from app.services import results

Rows = list[list[object]]


def safe(value: object) -> object:
    """Stops a spreadsheet from running text that looks like a formula."""
    if isinstance(value, str):
        value = "".join(c for c in value if c >= " " or c in "\n\t")
        return f"'{value}" if value.lstrip()[:1] in ("=", "+", "-", "@") or value[:1] == "\t" else value
    return value


def tables(db: Session, campaign: Campaign, t: Translate) -> dict[str, Rows]:
    """The sheets to export. They come from the same released data as the dashboard."""
    page = results.build(db, campaign, "", t)
    released = privacy.release(results.load(db, campaign), campaign.anonymous)
    people, main = page["participation"], page.get("main")
    summary: Rows = [[t("Campaign"), campaign.title], [t("Invited"), people["invited"]],
                     [t("Answers"), people["answered"]]]
    if page["left_out"]:
        summary.append([t("Left out to protect anonymity"), page["left_out"]])
    if main:
        if main["kind"] == "nps":
            summary.append([t("Net promoter score"), main["value"]])
            if main["margin"]:
                summary.append([t("Net promoter score, 95% interval"), "{} … {}".format(*main["margin"])])
        summary += [[t("Average score"), main["mean"]], [t("Median"), main["median"]],
                    [t("Standard deviation"), main["spread"]]]
        if main["mean_margin"]:
            summary.append([t("Average score, 95% interval"), "{} … {}".format(*main["mean_margin"])])
    sheets = {t("Summary"): summary, t("Questions"): _questions(released, t)}
    if page.get("comments"):
        bands = {"low": t("Low score"), "middle": t("Middle score"), "high": t("High score"), None: ""}
        sheets[t("Comments")] = [[t("Comment"), t("Theme"), t("Score"), t("Person")]] + [
            [c["text"], t(c["theme"]), bands[c["band"]], c["who"]] for c in page["comments"]]
    if not campaign.anonymous:
        sheets[t("Answers")] = _answers(db, campaign, t)
    return sheets


def _questions(released: privacy.Released, t: Translate) -> Rows:
    rows: Rows = [[t("Question"), t("Group"), t("Option"), t("Answers"), t("Average")]]
    table = released.data.table
    everyone = [("", table)] + [(name, table[table["group"] == name]) for name in released.groups]
    for item in released.data.items:
        if item.kind == "text":
            continue
        for name, part in everyone:
            label = t("Everyone") if not name else t("Other groups") if name == privacy.OTHER else name
            values = part[item.id].dropna()
            if item.kind == "choice":
                rows += [[item.text, label, text, int((values == key).sum()), ""] for key, text in item.options.items()]
            elif len(values):
                rows.append([item.text, label, "", len(values), round(float(values.mean()), 2)])
    return rows


def _answers(db: Session, campaign: Campaign, t: Translate) -> Rows:
    data = results.load(db, campaign)
    written = {(row.response, row.question): row.text for row in data.comments.itertuples()}
    rows: Rows = [[t("Person"), t("Group"), *[item.text for item in data.items]]]
    for response, values in data.table.iterrows():
        line = [values["person"] or t("Deleted person"), values["group"]]
        for item in data.items:
            if item.kind == "text":
                line.append(written.get((response, item.id), ""))
            else:
                value = values[item.id]
                line.append("" if pd.isna(value) else item.options.get(int(value), int(value)))
        rows.append(line)
    return rows


def as_excel(sheets: dict[str, Rows]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append([safe(value) for value in row])
        for cell in sheet["A"] if name == next(iter(sheets)) else sheet[1]:
            cell.font = Font(bold=True)
        for number, column in enumerate(sheet.columns, start=1):
            widest = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[get_column_letter(number)].width = min(60, widest + 3)
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def as_csv(rows: Rows) -> bytes:
    output = io.StringIO(newline="")
    csv.writer(output).writerows([safe(value) for value in row] for row in rows)
    return output.getvalue().encode("utf-8-sig")
