"""The board counts each order's photos; it never fetches them."""
from tests.common import query


def run(c, check, s):
    oid, priya = s.oid, s.priya
    print("\nphotos on the board")
    r = c.get(f"/orders/{oid}/photos")
    check("photos endpoint answers for an order without any",
          r.status_code == 200 and r.json()["photos"] == [])
    r = c.get("/")
    check("no photo button when there are no photos", 'class="pics"' not in r.text)
    # Keys only: the board counts photos, it never fetches them.
    query("""insert into received_item_photos (item_id, photo_key)
             select id, 'received/test.jpg' from received_items
             where order_id = (select id from orders where garments = 'one more blouse')""")
    query("""insert into measurement_slips (customer_id, order_id, photo_key)
             select $1, id, 'slips/test.jpg' from orders where garments = 'one more blouse'""", priya)
    r = c.get("/")
    check("board counts the slip and their things", "2 photos" in r.text)
    check("photo button points at that order's photos", "/photos" in r.text)
