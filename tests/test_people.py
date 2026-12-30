from sqlalchemy import func, select

from app.models import Group, Person


def group(browser, db, name):
    browser.act("/people/groups/save", {"name": name})
    return db.scalar(select(Group.id).where(Group.name == name))


def test_groups(admin, db):
    sales = group(admin, db, "Sales")
    assert "already a group" in admin.act("/people/groups/save", {"name": "sales"}).text
    assert "Changes saved" in admin.act("/people/groups/save", {"id": sales, "name": "Sales EU"}).text
    assert "Group not found" in admin.act("/people/groups/save", {"id": 999, "name": "X"}).text
    admin.act("/people/save", {"name": "Ana", "email": "ana@test.local", "groups": sales})
    assert "still registered" in admin.act("/people/groups/delete", {"id": sales}).text
    assert db.scalar(select(func.count()).select_from(Person)) == 1


def test_people(admin, db):
    sales, support = group(admin, db, "Sales"), group(admin, db, "Support")
    page = admin.act("/people/save", {"name": "<b>Ana</b>", "email": "ANA@test.local", "groups": [sales, support]}).text
    assert "&lt;b&gt;Ana&lt;/b&gt;" in page and "<b>Ana</b>" not in page
    person = db.scalar(select(Person))
    assert person.email == "ana@test.local" and len(person.groups) == 2
    assert "already registered" in admin.act("/people/save", {"name": "B", "email": "ana@test.local"}).text
    assert "not valid" in admin.act("/people/save", {"name": "B", "email": "nope"}).text
    assert "Fill in" in admin.act("/people/save", {"name": "  ", "email": "b@test.local"}).text
    assert "Person not found" in admin.act("/people/delete", {"id": "1 OR 1=1"}).text
    assert "Person deleted" in admin.act("/people/delete", {"id": person.id}).text


def test_search_and_pages(admin, db):
    admin.act("/people/import", files={"file": ("p.csv", "name,email,group\n" + "".join(
        f"Person {i},p{i}@test.local,Sales\n" for i in range(45)))})
    assert "Page 3 of 3" in admin.get("/people?page=99").text
    assert "Page 1 of 3" in admin.get("/people?page=abc&group=1").text
    assert "1 person" in admin.get("/people?q=p44@").text
    assert "Nobody matches" in admin.get("/people?q=%25").text
    assert "Nobody matches" in admin.get("/people?q=' OR 1=1 --").text


def test_import(admin, db):
    text = "Nome;E-mail;Grupo\nJoão;joao@test.local;Vendas\nMaria;maria@test.local;vendas\n;;\n"
    page = admin.act("/people/import", files={"file": ("p.csv", text.encode("cp1252"))}).text
    assert "2 added, 0 updated" in page and "João" in page
    assert db.scalar(select(func.count()).select_from(Group)) == 1
    again = "name,email\nJoão Silva,joao@test.local\nNew,new@test.local\n"
    assert "1 added, 1 updated" in admin.act("/people/import", files={"file": ("p.csv", again)}).text
    bad = "name,email\nOk,ok@test.local\nBad,not-an-email\n"
    assert "Line 3" in admin.act("/people/import", files={"file": ("p.csv", bad)}).text
    assert db.scalar(select(func.count()).select_from(Person)) == 3
    assert "needs the columns" in admin.act("/people/import", files={"file": ("p.csv", "a,b\n1,2")}).text
