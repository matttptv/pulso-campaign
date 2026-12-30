from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile

from app.core.db import get_db
from app.core.errors import Error
from app.models import LoginSession
from app.services import people
from app.services.text import number
from app.web.deps import back, editor, form_data, go, logged_in, render

router = APIRouter(prefix="/people")


@router.get("")
def page(request: Request, q: str = "", group: str = "", page: str = "1",
         session: LoginSession = Depends(logged_in), db: Session = Depends(get_db)):
    group_id, q = number(group), q.replace("\x00", "").strip()[:100]
    rows, total, current, pages = people.search(db, q, group_id, number(page))
    link = lambda n: "/people?" + urlencode({"q": q, "group": group_id or "", "page": n})  # noqa: E731
    return render(request, "people.html", people=rows, total=total, current=current, pages=pages, link=link, q=q,
                  group_id=group_id, groups=people.groups_with_totals(db), page="people")


@router.post("/save")
def save(request: Request, session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
         db: Session = Depends(get_db)):
    person_id = number(form.get("id", ""))
    if form.get("id") and not person_id:
        raise Error("Person not found.", 404)
    people.save_person(db, person_id, form.get("name"), form.get("email"), [number(g) for g in form.getlist("groups")])
    return go(back(request, "/people"), "Changes saved." if person_id else "Person added.")


@router.post("/delete")
def delete(request: Request, session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
           db: Session = Depends(get_db)):
    people.delete_person(db, number(form.get("id")))
    return go(back(request, "/people"), "Person deleted.")


@router.post("/import")
def import_csv(session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
               db: Session = Depends(get_db)):
    file = form.get("file")
    if not isinstance(file, UploadFile) or not file.filename:
        raise Error("Choose a CSV file.")
    created, updated = people.import_csv(db, file.file.read())
    return go("/people", "Import finished: {created} added, {updated} updated.", created=created, updated=updated)


@router.post("/groups/save")
def save_group(session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
               db: Session = Depends(get_db)):
    group_id = number(form.get("id", ""))
    if form.get("id") and not group_id:
        raise Error("Group not found.", 404)
    group = people.save_group(db, group_id, form.get("name"))
    return go(f"/people?group={group.id}", "Changes saved." if group_id else "Group created.")


@router.post("/groups/delete")
def delete_group(session: LoginSession = Depends(editor), form: FormData = Depends(form_data),
                 db: Session = Depends(get_db)):
    people.delete_group(db, number(form.get("id")))
    return go("/people", "Group deleted. Its people are still registered.")
