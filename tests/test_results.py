import io
import re

import pytest
from openpyxl import load_workbook
from sqlalchemy import update

from app.models import Campaign, ShareLink, now
from app.services import mailer
from app.services.export import safe
from tests.helpers import add_group, answers, launch, paths


@pytest.fixture(autouse=True)
def mail(monkeypatch):
    monkeypatch.setattr(mailer.Outbox, "send", lambda self, message: True)


@pytest.fixture
def full(admin, visitor, db):
    """Sales 6 happy, Support 6 unhappy, Finance 3 (too few)."""
    def make(**changes):
        groups = [add_group(db, name, size) for name, size in (("Sales", 7), ("Support", 6), ("Finance", 4))]
        campaign = launch(admin, db, groups, **changes)
        option = campaign.questions[2].options[0].id
        for group, size, score, scale in (("Sales", 6, 9, 5), ("Support", 6, 3, 2), ("Finance", 3, 0, 1)):
            for path in paths(db, campaign, group)[:size]:
                form = answers(campaign, score, scale, option, f"=SECRET {group} manager")
                assert visitor.post(path, data=form).status_code == 200
        return campaign
    return make


def test_anonymous_results_wait_for_the_end(admin, full):
    campaign = full()
    assert admin.get(f"/campaigns/{campaign.id}/results").url.path == f"/campaigns/{campaign.id}"
    assert admin.get(f"/campaigns/{campaign.id}/results.json").status_code == 409
    assert "after the campaign closes" in admin.get(f"/campaigns/{campaign.id}/export.csv").text
    assert "Close the campaign before sharing" in admin.act(f"/campaigns/{campaign.id}/share").text


def test_anonymous_dashboard(admin, full):
    campaign = full()
    admin.act(f"/campaigns/{campaign.id}/close")
    assert admin.get("/results").url.path == f"/campaigns/{campaign.id}/results"
    url = f"/campaigns/{campaign.id}/results.json"
    page = admin.get(url).json()
    assert page["left_out"] == 3 and page["locked"] == ["Finance"]
    assert page["participation"]["answered"] == 15 and page["participation"]["invited"] == 17
    main = page["main"]
    assert main["value"] == 0 and main["n"] == 12 and main["mean"] == 6 and main["median"] == 6
    assert main["counts"][0]["count"] == 0, "Finance must not appear in the total"
    assert page["attention"]["status"] == "alert" and "Support" in page["attention"]["title"]
    assert page["heatmap"] == {"groups": ["Sales", "Support"], "rows": [{"question": "Workload is fair", "values": [5, 2]}]}
    assert page["drivers"] == [] and page["choices"][0]["options"][0]["count"] == 12
    assert len(page["comments"]) == 12 and not any("Finance" in c["text"] or c["who"] for c in page["comments"])
    sales = admin.get(url, params={"group": "0"}).json()
    assert sales["main"]["value"] == 100 and sales["main"]["margin"] is None
    assert sales["comments"] == [] and sales["comments_hidden"]
    for group in ("2", "Finance", "\x00other"):
        assert admin.get(url, params={"group": group}).status_code == 404


def test_named_dashboard_and_shared_view(admin, visitor, full, db):
    campaign = full(anonymous="0")
    url = f"/campaigns/{campaign.id}/results.json"
    page = admin.get(url).json()
    assert len(page["groups"]) == 3 and page["left_out"] == 0
    assert any("Finance 0, Finance" in c["who"] for c in page["comments"])
    admin.act(f"/campaigns/{campaign.id}/close")
    admin.act(f"/campaigns/{campaign.id}/share")
    link = re.search(r'data-copia="http://testserver(/s/[^"]+)"', admin.get(f"/campaigns/{campaign.id}/results").text)[1]
    assert visitor.get(link).status_code == 200
    shared = visitor.get(f"{link}/results.json").json()
    assert shared["left_out"] == 3 and not any(c["who"] or "Finance" in c["text"] for c in shared["comments"])
    db.execute(update(ShareLink).values(expires_at=now()))
    db.commit()
    assert visitor.get(link).status_code == 404 and visitor.get(f"{link}/results.json").status_code == 404


def test_cancelled_link(admin, visitor, full):
    campaign = full()
    admin.act(f"/campaigns/{campaign.id}/close")
    page = admin.act(f"/campaigns/{campaign.id}/share").text
    link = re.search(r'data-copia="http://testserver(/s/[^"]+)"', page)[1]
    cancel = re.search(r'action="(/campaigns/\d+/share/[^"]+/cancel)"', page)[1]
    admin.act(cancel)
    assert visitor.get(link).status_code == 404


def test_exports(admin, full, db):
    campaign = full()
    admin.act(f"/campaigns/{campaign.id}/close")
    book = load_workbook(io.BytesIO(admin.get(f"/campaigns/{campaign.id}/export.xlsx").content))
    assert book.sheetnames == ["Summary", "Questions", "Comments"]
    text = str([[cell for row in sheet.iter_rows(values_only=True) for cell in row] for sheet in book])
    assert "Finance" not in text and "Sales 0" not in text and "'=SECRET Sales" in text
    csv = admin.get(f"/campaigns/{campaign.id}/export.csv").content.decode("utf-8-sig")
    assert "Finance" not in csv and "Workload is fair,Support,,6,2.0" in csv


def test_named_export_has_each_answer(admin, full):
    campaign = full(anonymous="0")
    csv = admin.get(f"/campaigns/{campaign.id}/export.csv").content.decode("utf-8-sig")
    assert "Finance 0,Finance,0,1,Office,'=SECRET Finance manager" in csv
    assert safe("-1+cmd") == "'-1+cmd" and safe(-1) == -1


def test_over_time_and_scale_only(admin, visitor, full, db):
    first = full()
    admin.act(f"/campaigns/{first.id}/close")
    copy = admin.act(f"/campaigns/{first.id}/duplicate").url.path.split("/")[2]
    admin.act(f"/campaigns/{copy}/send")
    second = db.get(Campaign, int(copy))
    for path in paths(db, second)[:13]:
        visitor.post(path, data=answers(second, 10, 5))
    admin.act(f"/campaigns/{copy}/close")
    values = [p["value"] for p in admin.get(f"/campaigns/{copy}/results.json").json()["main"]["over_time"]]
    assert values == [0, 100]


def test_scale_and_text_only_campaigns(admin, visitor, db):
    import json
    group = add_group(db, "Sales", 12)
    scale = [{"kind": "scale", "text": t, "required": False, "options": []} for t in "AB"]
    campaign = launch(admin, db, [group], questions=json.dumps(scale))
    for path in paths(db, campaign):
        visitor.post(path, data=answers(campaign, 4, 5))
    admin.act(f"/campaigns/{campaign.id}/close")
    page = admin.get(f"/campaigns/{campaign.id}/results.json").json()
    assert page["main"]["kind"] == "mean" and page["main"]["value"] == 4.5 and page["attention"]["status"] == "single"
    text = [{"kind": "text", "text": "Say it", "required": False, "options": []}]
    campaign = launch(admin, db, [group], questions=json.dumps(text))
    for path in paths(db, campaign):
        visitor.post(path, data=answers(campaign, "ok"))
    admin.act(f"/campaigns/{campaign.id}/close")
    page = admin.get(f"/campaigns/{campaign.id}/results.json").json()
    assert "main" not in page and len(page["comments"]) == 12


def test_no_answers_at_all(admin, db):
    campaign = launch(admin, db, [add_group(db, "Sales", 5)])
    admin.act(f"/campaigns/{campaign.id}/close")
    page = admin.get(f"/campaigns/{campaign.id}/results.json").json()
    assert page["enough"] is False and "main" not in page
    assert admin.get(f"/campaigns/{campaign.id}/export.xlsx").status_code == 200
