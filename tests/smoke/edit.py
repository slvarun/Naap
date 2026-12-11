"""Editing an order after it was taken: every field, and its History."""
from datetime import timedelta

from app.web import shop_today
from tests.common import query


def run(c, check, s):
    due, item_keys, new_oid, priya = s.due, s.item_keys, s.new_oid, s.priya
    print("\nediting an order after it was taken")
    r = c.get(f"/orders/{new_oid}")
    check("order page has an Edit order button", f"/orders/{new_oid}/edit" in r.text)
    r = c.get(f"/orders/{new_oid}/edit")
    check("edit page shows the current values",
          r.status_code == 200 and 'value="photos test"' in r.text and "dupatta" in r.text)
    item = {k: str(query(f"select id from received_items where order_id = $1::uuid and kind {q}", new_oid))
            for k, q in (("dupatta", "= 'dupatta'"), ("blank", "like 'something%'"))}
    same = {"customer_action": "keep", "garments": "photos test", "promised_date": due,
            "trial_date": "", "fabric": "customer", "with_whom": "", "total_amount": "",
            "advance_paid": "0", "payment": "unpaid",
            f"kind_{item['dupatta']}": "dupatta", f"kind_{item['blank']}": "something of theirs (not described)"}
    logs = lambda: query("select count(*) from status_log where order_id = $1::uuid and source = 'edit'", new_oid)  # noqa: E731

    r = c.post(f"/orders/{new_oid}/edit", data=same, follow_redirects=False)
    check("saving without changes changes nothing", r.headers["location"].endswith("edited=0") and logs() == 0)

    later = (shop_today() + timedelta(days=9)).isoformat()
    r = c.post(f"/orders/{new_oid}/edit", data={**same,
        "garments": "photos test, 2 blouses", "promised_date": later, "trial_date": due,
        "fabric": "both", "with_whom": "Razia", "total_amount": "1,500", "advance_paid": "500",
        "payment": "part_paid", f"kind_{item['blank']}": "pattu fabric",
        f"returned_{item['dupatta']}": "on", "received_kinds": ["lining"]},
        files=[("photo_" + item["dupatta"], ("new.jpg", b"\xff\xd8x", "image/jpeg")),
               ("slip", ("slip2.jpg", b"\xff\xd8x", "image/jpeg"))],
        follow_redirects=False)
    check("edit saved", r.status_code == 303 and "edited=" in r.headers["location"])
    row = lambda col: query(f"select {col} from orders where id = $1::uuid", new_oid)  # noqa: E731
    check("what's being made changed", row("garments") == "photos test, 2 blouses")
    check("ready by changed", str(row("promised_date")) == later)
    check("trial date set", str(row("trial_date")) == due)
    check("fabric, tailor changed", row("fabric") == "both" and row("with_whom") == "Razia")
    check("money changed (1,500 read as 1500)",
          row("total_amount") == 1500 and row("advance_paid") == 500 and row("payment") == "part_paid")
    check("item renamed", query("select kind from received_items where id = $1::uuid", item["blank"]) == "pattu fabric")
    check("a photo added to a thing, after the ones it had",
          item_keys("dupatta") == ["received/dupatta.jpg", "received/dupatta-border.jpg", "received/new.jpg"])
    check("item marked given back",
          query("select returned_at is not null from received_items where id = $1::uuid", item["dupatta"]))
    check("new item added", query(
        "select count(*) from received_items where order_id = $1::uuid and kind = 'lining'", new_oid) == 1)
    check("new slip on the customer's file", query(
        "select count(*) from measurement_slips where photo_key = 'slips/slip2.jpg' and customer_id = $1", priya) == 1)
    check("one History line for the whole save", logs() == 1)
    r = c.get(f"/orders/{new_oid}")
    check("History says what changed", "Edited:" in r.text and "ready by" in r.text and "₹1,500" in r.text
          and "added a photo of dupatta" in r.text)
    check("status untouched by an edit", 'class="otag s-not_done' in r.text)

    r = c.post(f"/orders/{new_oid}/edit", data={**same, "garments": "  "}, follow_redirects=False)
    check("empty 'what's being made' is refused",
          "problem=garments" in r.headers["location"] and row("garments") == "photos test, 2 blouses")

    border = str(query("select id from received_item_photos where photo_key = 'received/dupatta-border.jpg'"))
    c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_photo_{border}": "on",
           f"returned_{item['dupatta']}": "on"})
    check("one photo of a thing can be removed, the others stay",
          item_keys("dupatta") == ["received/dupatta.jpg", "received/new.jpg"])
    elsewhere = str(query("select id from received_item_photos where photo_key = 'received/test.jpg'"))
    c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_photo_{elsewhere}": "on",
           f"returned_{item['dupatta']}": "on"})
    check("a photo of another order's thing can't be removed from here",
          query("select count(*) from received_item_photos where id = $1::uuid", elsewhere) == 1)

    r = c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_{item['blank']}": "on",
               f"returned_{item['dupatta']}": "on"}, follow_redirects=False)
    check("item removed", query("select count(*) from received_items where id = $1::uuid", item["blank"]) == 0)
    old_slip = query("select id from measurement_slips where photo_key = 'slips/older.jpg'")
    c.post(f"/orders/{new_oid}/edit", data={**same, f"remove_slip_{old_slip}": "on",
           f"returned_{item['dupatta']}": "on"})
    check("a wrong slip can be removed", query(
        "select count(*) from measurement_slips where id = $1", old_slip) == 0)

    c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "fix",
           "fix_name": "Priya Sharma", "fix_phone": "+91 98765 43210", f"returned_{item['dupatta']}": "on"})
    check("customer's name fixed", query("select name from customers where id = $1", priya) == "Priya Sharma")
    r = c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "fix",
               "fix_name": "", "fix_phone": "9876543210"}, follow_redirects=False)
    check("a blank name is refused", "problem=customer" in r.headers["location"])

    lakshmi = query("select id from customers where name = 'Lakshmi'")
    c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "switch",
           "customer_id": str(lakshmi), f"returned_{item['dupatta']}": "on"})
    check("moved to another existing customer", row("customer_id") == lakshmi)
    c.post(f"/orders/{new_oid}/edit", data={**same, "customer_action": "switch", "customer_id": "",
           "name": "Rekha", "phone": "9123456780", f"returned_{item['dupatta']}": "on"})
    check("moved to a brand-new customer", query(
        "select c.name from orders o join customers c on c.id = o.customer_id where o.id = $1::uuid",
        new_oid) == "Rekha")
