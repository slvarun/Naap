"""Reading the Edit order form: every field checked, every photo uploaded,
before anything in the database is touched."""
from dataclasses import dataclass, field

from ... import db, photos
from ...helpers import as_date, money, normalise_phone
from ..intake import UNLABELLED

FABRIC = {"customer": "Customer's", "shop": "Ours", "both": "Both"}
PAYMENT = {"unpaid": "Unpaid", "part_paid": "Part paid", "settled": "Settled"}
SOURCES = ("customer", "sample_garment", "on_file")


class Problem(Exception):
    """The form cannot be saved; .args[0] names the field, for ?problem=."""


@dataclass
class Edit:
    form: object  # the submitted form, for the per-item and per-slip boxes
    garments: str
    promised: object
    trial: object
    fabric: str
    payment: str
    total: object
    paid: object
    with_whom: str
    action: str  # keep | fix | switch: what to do about the customer
    switch_to: object = None  # an existing customer to move the order to
    # photos, uploaded already: {item id: [keys]}, [(kind, [keys])], [keys]
    added: dict = field(default_factory=dict)
    new_items: list = field(default_factory=list)
    slip_keys: list = field(default_factory=list)

    def text(self, k: str) -> str:
        v = self.form.get(k)
        return v.strip() if isinstance(v, str) else ""

    def ticked(self, k: str) -> bool:
        return bool(self.form.get(k))


async def read(form, o) -> Edit:
    """Check every field; raise Problem naming the first that is wrong."""
    def text(k: str) -> str:
        v = form.get(k)
        return v.strip() if isinstance(v, str) else ""

    garments = text("garments")
    if not garments:
        raise Problem("garments")
    try:
        promised = as_date(text("promised_date"))
        trial = as_date(text("trial_date")) if text("trial_date") else None
    except ValueError:
        raise Problem("date") from None

    e = Edit(
        form=form, garments=garments, promised=promised, trial=trial,
        fabric=text("fabric") if text("fabric") in FABRIC else o["fabric"],
        payment=text("payment") if text("payment") in PAYMENT else o["payment"],
        total=money(text("total_amount")) if text("total_amount") else None,
        paid=money(text("advance_paid")),
        with_whom=text("with_whom"),
        action=text("customer_action") or "keep",
    )
    if e.action == "fix" and not (text("fix_name") and normalise_phone(text("fix_phone"))):
        raise Problem("customer")
    if e.action == "switch":
        cid = text("customer_id")
        if cid:
            try:
                e.switch_to = await db.fetchrow("select id, name from customers where id = $1::uuid", cid)
            except Exception:
                e.switch_to = None
        if not e.switch_to and not (text("name") and normalise_phone(text("phone"))):
            raise Problem("customer")
    return e


async def upload(e: Edit, items) -> None:
    """Photos first: if storage fails, nothing in the database has changed."""
    form = e.form
    e.added = {r["id"]: await photos.upload_all("received", photos.files(form, f"photo_{r['id']}"))
               for r in items}
    kinds = [k for k in form.getlist("received_kinds") if isinstance(k, str)]
    legacy = photos.files(form, "received_photos")  # a page loaded before 006: one per row
    for i in range(max(len(kinds), len(legacy))):
        kind = kinds[i].strip() if i < len(kinds) else ""
        keys = await photos.upload_all(
            "received", photos.files(form, f"received_photos_{i}") or legacy[i:i + 1])
        if kind or keys:
            e.new_items.append((kind or UNLABELLED, keys))
    e.slip_keys = await photos.upload_all("slips", photos.files(form, "slip"))
