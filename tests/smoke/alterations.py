"""A garment brought back for an alteration: a new order linked to the old
one, which stays exactly as it was."""
from tests.common import query


def run(c, check, s):
    due, jpg = s.due, s.jpg
    print("\nalterations")
    old = str(query("""insert into orders (order_no, customer_id, garments, promised_date,
                                           total_amount, advance_paid, payment, status)
                       select next_order_no(), id, 'silk blouse', current_date - 20, 800, 800,
                              'settled', 'collected'
                       from customers order by created_at limit 1 returning id"""))
    old_no = query("select order_no from orders where id = $1::uuid", old)
    before = query("select row(o.*)::text from orders o where id = $1::uuid", old)

    r = c.get(f"/orders/{old}")
    check("a collected order offers 'Came back for alteration'",
          f'href="/orders/{old}/alteration"' in r.text)
    r = c.get(f"/orders/{old}/alteration")
    check("the form says the old order stays as it is",
          r.status_code == 200 and "stays as it is" in r.text and "Alteration: silk blouse" in r.text)

    tok = "6f1c1d1e-0000-4000-8000-0000000000a1"
    form = {"garments": "Alteration: take in the sides", "promised_date": due,
            "total_amount": "", "advance_paid": "0", "needs_cutting": "", "intake_token": tok}
    r1 = c.post(f"/orders/{old}/alteration", data=form,
                files=[("brought_back", ("back.jpg", jpg[1], jpg[2]))], follow_redirects=False)
    r2 = c.post(f"/orders/{old}/alteration", data=form, follow_redirects=False)
    new = r1.headers["location"].rsplit("/", 1)[1]
    check("saving twice makes one alteration", r1.headers["location"] == r2.headers["location"]
          and query("select count(*) from orders where alteration_of = $1::uuid", old) == 1)
    row = query("""select row(alteration_of::text, status::text, cut_at is not null,
                              total_amount is null, customer_id = (select customer_id from orders where id = $2::uuid))::text
                   from orders where id = $1::uuid""", new, old)
    check("linked to the old order, being made, for the same customer",
          row == f"({old},not_done,t,t,t)", row)
    check("nothing to cut: it goes straight to the tailors' queue",
          query("select is_cut and assigned_to is null and is_alteration from worker_queue where id = $1::uuid", new))
    check("the garment is kept as theirs, with its photo", query(
        """select count(*) from received_items r join received_item_photos p on p.item_id = r.id
           where r.order_id = $1::uuid and r.kind = $2 and r.to_return""", new, f"Brought back from {old_no}") == 1)
    check("History says where it came from", query(
        "select note from status_log where order_id = $1::uuid and source = 'alteration'", new) == old_no)
    check("the old order is exactly as it was",
          query("select row(o.*)::text from orders o where id = $1::uuid", old) == before)
    r = c.get(f"/orders/{new}")
    check("the new order links back", f'href="/orders/{old}"' in r.text and "Alteration of" in r.text
          and "Came back for alteration of " + old_no in r.text)
    r = c.get(f"/orders/{old}")
    check("and the old one lists it", f'href="/orders/{new}"' in r.text)
    check("the board tags it", 'tag alt">alteration' in c.get("/").text)

    form.update(intake_token="6f1c1d1e-0000-4000-8000-0000000000a2", needs_cutting="1",
                garments="Alteration: new sleeves")
    r = c.post(f"/orders/{old}/alteration", data=form, follow_redirects=False)
    cut_first = r.headers["location"].rsplit("/", 1)[1]
    check("'needs cutting' goes to the cutting master first",
          query("select cut_at is null from orders where id = $1::uuid", cut_first)
          and f"/cutting/orders/{cut_first}" in c.get("/cutting").text)
    r = c.get(f"/cutting/orders/{cut_first}")
    check("his page shows what it came back from, without money",
          f"/cutting/orders/{old}" in r.text and "₹" not in r.text)

    r = c.get(f"/orders/{new}/alteration", follow_redirects=False)
    check("an order still being made isn't 'brought back'",
          r.status_code == 303 and r.headers["location"] == f"/orders/{new}")
    query("delete from orders where id = any($1::uuid[])", [new, cut_first, old])
