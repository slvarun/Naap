"""Saving the same new order twice makes one order."""
import re
import app.storage as storage
from tests.common import query


def run(c, check, s):
    due, jpg = s.due, s.jpg
    print("\nsaving the same new order twice")
    before_o, before_c = query("select count(*) from orders"), query("select count(*) from customers")
    tok = "6f1c1d1e-0000-4000-8000-000000000001"
    form = {"name": "Double Tap", "phone": "9333333333", "garments": "tapped twice",
            "promised_date": due, "fabric": "customer", "advance_paid": "0",
            "intake_token": tok, "received_kinds": ["fabric"], "measurement_source": "on_file"}
    removed = []
    async def note_delete(keys):
        removed.extend(keys)
        return True
    real_del, storage.delete = storage.delete, note_delete
    try:
        r1 = c.post("/new", data=form, files=[("received_photos_0", ("tap1.jpg", jpg[1], jpg[2]))],
                    follow_redirects=False)
        r2 = c.post("/new", data=form, files=[("received_photos_0", ("tap2.jpg", jpg[1], jpg[2]))],
                    follow_redirects=False)
    finally:
        storage.delete = real_del
    check("second save goes to the same order", r1.headers["location"] == r2.headers["location"],
          (r1.headers["location"], r2.headers["location"]))
    check("only one order made", query("select count(*) from orders") == before_o + 1)
    check("only one customer made", query("select count(*) from customers") == before_c + 1)
    check("only the first tap's photo is kept", query(
        """select count(*) from received_item_photos p join received_items r on r.id = p.item_id
           where r.kind = 'fabric' and p.photo_key = 'received/tap1.jpg'""") == 1
        and query("select count(*) from received_item_photos where photo_key = 'received/tap2.jpg'") == 0)
    check("the form carries a fresh token each time",
          c.get("/new").text.count('name="intake_token"') == 1
          and re.search(r'name="intake_token" value="([0-9a-f-]{36})"', c.get("/new").text).group(1)
          != re.search(r'name="intake_token" value="([0-9a-f-]{36})"', c.get("/new").text).group(1))
