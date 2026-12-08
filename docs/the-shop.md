# How the shop works, and what the app is for

Domain context for Naap. `CLAUDE.md` says what the code must do; this says why,
and what the day looks like that the code has to survive.

Three kinds of statement below, marked so you know which is which:

- **[given]** — the owner's son told us this directly. Treat as fact.
- **[assumed]** — a reasonable inference that has NOT been confirmed. Flag it
  rather than build deeply on it.
- **[unknown]** — genuinely open. Ask before designing around it.

---

## The business

**[given]** Banarasi Threads, Hyderabad. Previously sold handloom sarees, now a
stitching and tailoring business. 10–30 orders a week. Tailors employed
in-house. A cutting master who works at the shop and also takes work to his own
place. Roughly half of orders arrive with the customer's own fabric; the other
half she supplies.

**[given]** Four problems, all reported as live:
1. Customers constantly asking "is it ready?"
2. Not knowing what is with whom
3. Lost or wrong measurements
4. Missed delivery dates

All four are symptoms of one thing: there is no single up-to-date record of an
order. That is what this app is. Everything else is detail.

## What makes this different from generic order software

**Every garment is one of a kind.** There are no SKUs, no stock levels, no
reorder points. An order is a sentence in her words — "2 blouses, 1 lehenga
lining" — and that is the right level of structure. Do not try to normalise it
into line items with quantities.

**The shop holds the customer's property.** Their fabric, a reference garment
they brought to copy the fit from, a matching dupatta, falls, laces. A
reference garment is the worst thing in the shop to lose: fabric can be
rebought, a blouse that already fits perfectly cannot be replaced at any price,
and that dispute has no settlement. Hence a photograph of every item at intake
and a return check at collection.

**Measurements are the critical data and they are handwritten.** She writes on
paper, as she always has. The photograph of that slip is the record. This is
not a transitional step on the way to typed fields — it is the design. A
misread measurement is invisible until the garment does not fit, by which point
the cloth is cut.

**Payment runs on trust.** Regulars take the garment and settle later,
sometimes much later. "Collected" and "paid" are different events and the app
must never conflate them. Equally it must never chase anyone: these are
relationships that in some cases predate the business's current form.

**Work leaves the building.** The cutting master takes garments to his own
place. When a customer walks in and asks where their blouse is, "with Suresh"
and "at Suresh's house" are different answers, and only one of them is
reassuring. Hence the off-site flag and the panel on the owner's board.

**The year is not flat.** Wedding and festival seasons produce spikes where
every promise is tight and every system gets skipped. Anything that only works
on a calm Tuesday does not work.

## A day, as the app should support it

**Morning.** She opens the board. Overdue first, then due in the next two days.
This is the single screen that justifies the whole thing — a date about to be
missed is visible before it is missed, which is the only moment anything can be
done about it.

**A customer comes in.** Name, phone, what they want made, when they need it,
what they are leaving behind, an advance if taken. The measurement slip gets
written and photographed. If they brought a garment to copy, that is
photographed too and marked for return. Order number is short and speakable
because it will be read out over a phone.

**Work gets distributed.** The cutting master sees what needs cutting, the
measurement slip for each, and assigns garments to tailors. He may take work
away with him.

**Through the day, the question arrives.** "Is it ready?" — by phone, by
WhatsApp, at the counter. The answer must be on a screen, not at the back of
the shop.

**Something finishes.** It is marked done. The app composes a ready-for-
collection message with the balance. She reads it and sends it from her own
WhatsApp. The app never sends it.

**The customer collects.** Marked collected. Anything of theirs still in the
shop is surfaced before they walk out. The money may or may not change hands.

**Something comes back for alteration.** Status goes backwards. This is normal,
not an error, and the history records it rather than hiding it.

## Principles the code must obey

**Her reputation is the asset, not the software.** 410-review-grade reputations
take years and one bad automated message to dent. When in doubt, the app tells
her and she decides. Nothing customer-facing is ever automatic.

**Staleness is the failure mode, not bugs.** A tracker three days out of date is
worse than no tracker, because people stop trusting it and go back to the rack —
and now they do both. Every tap you add is a tap that gets skipped in season.
Before adding any field, ask who updates it on the worst day of the year.

**The paper slip is permanent, not transitional.** She keeps writing on paper.
That habit is the offline fallback and it should be protected, not designed
away.

**Never build anything that watches the workers.** The status history makes
productivity metrics trivial to compute. Do not. The moment tailors suspect
monitoring, their updates stop being honest, and honest updates are the entire
product.

**Fail loudly, never silently.** A tap that appears to work and does not is the
one unforgivable bug. If it cannot save, say so on the screen.

## What is deliberately absent

Billing and invoices. Payroll, wages, attendance. Her own fabric stock. GST.
Expense tracking. A customer-facing app or login. Finished-garment photos.
Analytics dashboards. Instagram or online orders. Productivity measurement.

Each is a reasonable thing for a business to want and a bad thing to have built
in the first month. If one is requested, it is a new conversation, not a
backlog item.

## Open questions — ask, do not assume

**[unknown] Who updates status, in practice?** The app now lets workers mark
their own work finished, the cutting master mark anything, and the owner do
everything. Whether the tailors will actually tap it, or whether she will end
up doing it all from what they tell her, is not yet known. If it turns out she
does it all, the worker logins are dead weight and should be removed rather
than maintained.

**[unknown] Does the reference garment stay until the order is finished, or go
back the same day?** If it goes back same-day, the photograph matters more than
the return check, because the photo becomes the only record of what was being
copied.

**[unknown] Is there real data in the live database yet?** Assume there may be.
Never run tests against it; never write a migration that is not idempotent.

**[unknown] The baseline.** How many orders went out late in the month before
this app existed. This number can only be captured before she starts using it,
and without it there is no way to ever show that any of this worked. It is the
single most time-sensitive item in the project.

**[assumed] Everyone has a smartphone they will use on the shop floor.** Stated
that workers and the cutting master can reach personal phones between tasks.
Not confirmed that they will, in season, with fabric in their hands.

**[assumed] One shop, one owner, no second branch.** Nothing is multi-tenant
yet. When this is sold to a second boutique that changes, and Postgres
row-level security is the intended route — but do not build for it now.

## Where this is going

**[given]** The second customer is the point. This is being built for his
mother's shop first because it needs no sales call, but the intent is to sell it
to other boutiques and tailoring units in Hyderabad, introduced through her
network rather than cold outreach.

That means two things for how it is built. The case study matters: before/after
late-delivery numbers, a photograph of the register next to the screen, one
sentence from her in her own words. And the cost per client must stay near zero,
which is why the stack is what it is.

It does not mean building multi-tenancy, settings screens, or configurability
now. One shop, working properly, is worth more than a flexible system nobody
uses.
