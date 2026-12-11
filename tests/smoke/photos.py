"""Every photo reaches the board: several per field, slips one row each."""
from tests.common import query, query_all


def run(c, check, s):
    due, priya = s.due, s.priya
    print("\nevery photo reaches the board")
    jpg = ("x.jpg", b"\xff\xd8 not really a jpeg", "image/jpeg")
    r = c.post("/new", data={
        "customer_id": str(priya), "name": "Priya", "phone": "9876543210",
        "garments": "photos test", "promised_date": due, "fabric": "customer",
        "advance_paid": "0", "received_kinds": ["", "dupatta", ""],
    }, files=[("received_photos_0", ("blank-desc.jpg", jpg[1], jpg[2])),
              ("received_photos_1", ("dupatta.jpg", jpg[1], jpg[2])),
              ("received_photos_1", ("dupatta-border.jpg", jpg[1], jpg[2])),
              ("slip", ("page1.jpg", jpg[1], jpg[2])), ("slip", ("page2.jpg", jpg[1], jpg[2]))],
       follow_redirects=False)
    new_oid = r.headers["location"].split("?")[0].rsplit("/", 1)[-1]
    item_keys = lambda kind: [r["photo_key"] for r in query_all(  # noqa: E731
        """select p.photo_key from received_item_photos p join received_items r on r.id = p.item_id
           where r.order_id = $1::uuid and r.kind like $2 order by p.created_at""", new_oid, kind)]
    check("a photo with no description is kept, not dropped",
          item_keys("something%") == ["received/blank-desc.jpg"])
    check("several photos of one thing stay one thing, in the order taken",
          item_keys("dupatta") == ["received/dupatta.jpg", "received/dupatta-border.jpg"])
    check("an empty row with no photo is still skipped", query(
        "select count(*) from received_items where order_id = $1::uuid", new_oid) == 2)
    check("each photo of the slip is a slip with this order", query(
        "select count(*) from measurement_slips where order_id = $1::uuid and photo_key in "
        "('slips/page1.jpg', 'slips/page2.jpg')", new_oid) == 2)
    query("delete from measurement_slips where order_id = $1::uuid", new_oid)  # the checks below add their own

    r = c.post("/new", data={"measurement_source": "on_file", "customer_id": str(priya), "name": "Priya", "phone": "9876543210",
               "garments": "page loaded before the update", "promised_date": due, "fabric": "customer",
               "advance_paid": "0", "received_kinds": ["fabric", "lining"]},
               files=[("received_photos", ("old-a.jpg", jpg[1], jpg[2])),
                      ("received_photos", ("old-b.jpg", jpg[1], jpg[2]))], follow_redirects=False)
    old_oid = r.headers["location"].split("?")[0].rsplit("/", 1)[-1]
    check("a form from before the update still pairs one photo per row", [
        (x["kind"], x["photo_key"]) for x in query_all(
            """select r.kind, p.photo_key from received_items r join received_item_photos p on p.item_id = r.id
               where r.order_id = $1::uuid order by r.kind""", old_oid)]
        == [("fabric", "received/old-a.jpg"), ("lining", "received/old-b.jpg")])
    c.post(f"/orders/{old_oid}/delete", data={"confirm_no": query(
        "select order_no from orders where id = $1::uuid", old_oid)})
    query("insert into measurement_slips (customer_id, order_id, photo_key, taken_on) "
          "values ($1, $2::uuid, 'slips/older.jpg', current_date - 400)", priya, new_oid)
    j = c.get(f"/orders/{new_oid}/photos").json()["photos"]
    labels = [p["label"] for p in j]
    check("the viewer gets this order's slip and every photo of every item", len(j) == 4, labels)
    check("a thing's photos are numbered", "Dupatta (1 of 2)" in labels and "Dupatta (2 of 2)" in labels, labels)
    check("slip first", labels[0].startswith("Measurement slip"))
    check("another order's slip of the same person is NOT shown",
          not any("slips/test.jpg" in p["url"] for p in j), [p["url"] for p in j])
    check("each photo has a link", all(p["url"] for p in j))
    r = c.get("/")
    check("board button counts only this order's photos", "4 photos" in r.text)
    r = c.get(f"/orders/{new_oid}")
    check("order page shows its own slip, not the other order's",
          "slips/older.jpg" in r.text and "slips/test.jpg" not in r.text)
    other = query("select id from orders where garments = 'one more blouse'")
    r = c.get(f"/orders/{other}")
    check("and the other order shows only its own",
          "slips/test.jpg" in r.text and "slips/older.jpg" not in r.text)
    s.jpg = jpg
    s.item_keys = item_keys
    s.new_oid = new_oid
