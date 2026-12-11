"""Notes and photos on an order."""
from tests.common import query, query_all


def run(c, check, s):
    jpg, new_oid = s.jpg, s.new_oid
    print("\nnotes and photos on an order")
    notes = lambda: query("select count(*) from order_notes where order_id = $1::uuid", new_oid)  # noqa: E731
    r = c.post(f"/orders/{new_oid}/notes", data={"body": "Lining arrived"}, follow_redirects=False)
    check("a note is added", r.headers["location"] == f"/orders/{new_oid}?added=note#notes" and notes() == 1)
    r = c.post(f"/orders/{new_oid}/notes", data={"body": "neck pattern she wants"},
               files=[("photo", ("pattern.jpg", jpg[1], jpg[2]))], follow_redirects=False)
    note_keys = lambda body: [r["photo_key"] for r in query_all(  # noqa: E731
        """select p.photo_key from order_note_photos p join order_notes n on n.id = p.note_id
           where n.order_id = $1::uuid and n.body is not distinct from $2 order by p.created_at""", new_oid, body)]
    check("a note with a photo", note_keys("neck pattern she wants") == ["notes/pattern.jpg"])
    c.post(f"/orders/{new_oid}/notes", data={"body": ""}, files=[
        ("photo", ("only.jpg", jpg[1], jpg[2])), ("photo", ("only2.jpg", jpg[1], jpg[2]))])
    check("photos alone are a note, several in one", note_keys(None) == ["notes/only.jpg", "notes/only2.jpg"])
    r = c.post(f"/orders/{new_oid}/notes", data={"body": "   "}, follow_redirects=False)
    check("an empty note is refused", "problem=empty" in r.headers["location"] and notes() == 3)
    r = c.post(f"/orders/{new_oid}/notes", data={"body": "new", "is_slip": "1"}, follow_redirects=False)
    check("a slip without its photo is refused", "problem=slip" in r.headers["location"] and notes() == 3)
    r = c.post(f"/orders/{new_oid}/notes", data={"body": "re-measured", "is_slip": "1"},
               files=[("photo", ("remeasure.jpg", jpg[1], jpg[2])), ("photo", ("remeasure2.jpg", jpg[1], jpg[2]))],
               follow_redirects=False)
    check("photos filed as a measurement slip go with this order, one slip each", query(
        "select count(*) from measurement_slips where order_id = $1::uuid and note = 're-measured'"
        " and photo_key in ('slips/remeasure.jpg', 'slips/remeasure2.jpg')", new_oid) == 2
        and "#measurements" in r.headers["location"])
    check("and the notes say who added it", query(
        "select count(*) from order_notes where order_id = $1::uuid"
        " and body = 'Added a measurement slip (2 photos): re-measured'", new_oid) == 1)
    r = c.get(f"/orders/{new_oid}")
    check("notes show on the order page, oldest first",
          r.text.index("Lining arrived") < r.text.index("neck pattern she wants")
          and "notes/pattern.jpg" in r.text and "slips/remeasure.jpg" in r.text)
    check("the owner is told the cutting master sees notes", "cutting master sees these notes" in r.text)
    j = c.get(f"/orders/{new_oid}/photos").json()["photos"]
    check("the board's photo viewer has the note photos",
          any(p["url"].endswith("notes/pattern.jpg") and "neck pattern" in p["label"] for p in j)
          and any(p["url"].endswith("notes/only.jpg") for p in j)
          and any(p["url"].endswith("notes/only2.jpg") for p in j))
