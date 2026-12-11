"""Deleting an order: what goes with it, and what stays."""
import app.storage as storage
from tests.common import query, query_all


def run(c, check, s):
    due, new_oid = s.due, s.new_oid
    print("\ndeleting an order")
    deleted = []
    async def fake_delete(keys):
        deleted.extend(keys)
        return True
    real_delete, storage.delete = storage.delete, fake_delete
    try:
        r = c.post("/new", data={"measurement_source": "on_file", "name": "Twice", "phone": "9111111111", "garments": "entered twice",
                   "promised_date": due, "fabric": "customer", "advance_paid": "0"},
                   follow_redirects=False)
        dup = r.headers["location"].split("?")[0].rsplit("/", 1)[-1]
        dup_no = query("select order_no from orders where id = $1::uuid", dup)
        check("edit page links to delete", f"/orders/{dup}/delete" in c.get(f"/orders/{dup}/edit").text)
        r = c.get(f"/orders/{dup}/delete")
        check("nothing at stake: no typing asked", r.status_code == 200 and "confirm_no" not in r.text)
        r = c.post(f"/orders/{dup}/delete", follow_redirects=False)
        check("deleted, back to the board", r.headers["location"] == f"/?deleted={dup_no}")
        check("the order is gone", query("select count(*) from orders where id = $1::uuid", dup) == 0)
        check("the customer stays", query("select count(*) from customers where name = 'Twice'") == 1)
        check("board says so", f"{dup_no} was deleted" in c.get(r.headers["location"]).text)

        r = c.get(f"/orders/{new_oid}/delete")
        check("their things still here: typing the number is asked",
              "confirm_no" in r.text and "still with you" in r.text)
        r = c.post(f"/orders/{new_oid}/delete", data={"confirm_no": "B-999"}, follow_redirects=False)
        check("wrong number deletes nothing", "wrong=1" in r.headers["location"] and query(
            "select count(*) from orders where id = $1::uuid", new_oid) == 1)
        r = c.post(f"/orders/{new_oid}/delete", follow_redirects=False)
        check("no number deletes nothing", query("select count(*) from orders where id = $1::uuid", new_oid) == 1)
        no = query("select order_no from orders where id = $1::uuid", new_oid)
        keys = {r["photo_key"] for r in query_all(
            """select p.photo_key from received_item_photos p join received_items r on r.id = p.item_id
               where r.order_id = $1::uuid""", new_oid)}
        r = c.post(f"/orders/{new_oid}/delete", data={"confirm_no": no.lower().replace("-", " - ")},
                   follow_redirects=False)
        check("right number (any case, spaces) deletes", query(
            "select count(*) from orders where id = $1::uuid", new_oid) == 0)
        check("its History and things go with it", query(
            "select count(*) from status_log where order_id = $1::uuid", new_oid) == 0 and query(
            "select count(*) from received_items where order_id = $1::uuid", new_oid) == 0)
        check("their photos are removed from storage", keys <= set(deleted), deleted)
        check("note photos too, and the notes go with the order",
              {"notes/pattern.jpg", "notes/only.jpg", "notes/only2.jpg"} <= set(deleted)
              and query("select count(*) from order_notes where order_id = $1::uuid", new_oid) == 0)
        check("measurement slips stay with the customer", query(
            "select count(*) from measurement_slips where photo_key = 'slips/slip2.jpg'") == 1)
    finally:
        storage.delete = real_delete
