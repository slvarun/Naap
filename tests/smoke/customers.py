"""Customers: the list, a shared phone, suggestions, ordering for one picked."""
from tests.common import query


def run(c, check, s):
    due = s.due
    print("\ncustomers")
    r = c.get("/customers", params={"q": "9876"})
    check("found by partial phone", "Priya" in r.text)
    r = c.get("/customers", params={"q": "priya"})
    check("found by name, case-insensitive", "Priya" in r.text)

    print("\nshared phone number")
    r = c.post("/new", data={"measurement_source": "on_file", 
        "name": "Lakshmi", "phone": "9876543210", "garments": "kurta",
        "promised_date": due, "fabric": "shop", "advance_paid": "0",
        "received_kinds": [],
    }, follow_redirects=False)
    check("second person on the same number allowed", r.status_code == 303)
    r = c.get("/customers", params={"q": "9876543210"})
    check("both people returned for that number",
          "Priya" in r.text and "Lakshmi" in r.text)

    print("\ncustomer suggestions on the new-order form")
    def suggest(**kw):
        r = c.get("/customers/suggest", params=kw)
        return r.status_code, [x["name"] for x in r.json()["customers"]]
    check("too little typed suggests nobody", suggest(phone="98") == (200, []))
    check("first digits of the number find her", "Priya" in suggest(phone="98765")[1])
    check("+91 and spaces are ignored", "Priya" in suggest(phone="+91 98765 43")[1])
    check("a full shared number lists everyone on it",
          {"Priya", "Lakshmi"} <= set(suggest(phone="9876543210", name="zzz")[1]))
    check("half a number is narrowed by the name",
          suggest(phone="98765", name="laks")[1] == ["Lakshmi"])
    check("name alone works too", "Priya" in suggest(name="pri")[1])
    check("a typed % is not a wildcard", suggest(name="%%")[1] == [])
    j = c.get("/customers/suggest", params={"phone": "98765"}).json()["customers"][0]
    check("each suggestion says how many orders", "orders" in j and "id" in j)

    print("\nordering for a customer picked from the suggestions")
    priya = query("select id from customers where name = 'Priya'")
    before = query("select count(*) from customers")
    r = c.post("/new", data={"measurement_source": "on_file", 
        "customer_id": str(priya), "customer_label": "{}", "name": "Priya",
        "phone": "9876543210", "garments": "one more blouse", "promised_date": due,
        "fabric": "customer", "advance_paid": "0", "received_kinds": ["fabric"],
    }, follow_redirects=False)
    check("picked customer: order saved", r.status_code == 303)
    check("picked customer: no duplicate customer made",
          query("select count(*) from customers") == before)
    check("the order is theirs", query(
        "select count(*) from orders where customer_id = $1", priya) == 2)
    r = c.post("/new", data={"measurement_source": "on_file", 
        "customer_id": "not-a-real-id", "name": "Kavya", "phone": "9000000001",
        "garments": "blouse", "promised_date": due, "fabric": "customer", "advance_paid": "0",
    }, follow_redirects=False)
    check("an unknown customer id makes a new customer instead of failing",
          r.status_code == 303 and query("select count(*) from customers where name='Kavya'") == 1)
    s.priya = priya
