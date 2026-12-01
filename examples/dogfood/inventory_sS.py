"""(s, S) inventory (dogfood model 5).

Problem statement (written before the model):
    Time unit = day. Customers arrive Poisson at 5 per day; each wants 1, 2, or 3 units
    (equally likely). One stocking point, continuous review, (s, S) = (35, 80): whenever the
    inventory position (on hand + on order - backordered) drops to s or below, order up to S.
    Supplier lead time uniform(2, 4) days; several orders may be outstanding.
    Unmet demand is backordered and filled first come first served when stock arrives; a
    customer is never partially filled (they wait for their whole quantity).
    Costs: holding 1 per unit per day, 50 per order placed, backorder 10 per unit per day waited.
    Starting stock 80.
    Questions: average on-hand stock, orders per day, fill rate (share of customers served from
    stock immediately), mean backorder wait, cost per day.

    uv run vz run examples/dogfood/inventory_sS.py --until 730 --warmup 60 --reps 20

EXPECTED (back of envelope, before running):
    Demand 5 * 2 = 10 units/day. Lead time demand mean 30; variance = 5*3*E[X^2] + 10^2*var(L)
    = 5*3*4.67 + 100/3 = 103, sd about 10.
    Order quantity about S - s + undershoot = 45 + 1, so about 10/46 = 0.22 orders per day.
    Mean on hand about s - 30 + 46/2 = 28 units.
    Stockout per cycle when lead time demand > 35: z = 0.5, about 0.31 of cycles; expected
    shortage per cycle about 10 * 0.198 = 2 units of 46, so a unit fill rate around 0.95 and
    a customer fill rate a bit lower (backorders queue new customers behind them).
    Cost per day about 28 holding + 11 ordering + a few backorder = 40 to 45.

Reading the output: vars on_hand and backordered give the stock levels (time averages), the
lead_time block's entries per day are orders per day, and served vs served_late the fill rate.
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Custom, Delay, Sink, Source, Wait

S_LOW, S_UP, START = 35, 80, 80

model = Model(seed=505)
on_hand = model.var("on_hand", START)
on_order = model.var("on_order", 0)
backordered = model.var("backordered", 0)


class Customer(Entity):
    qty = traced(1)
    filled = False  # freed from the backorder list (it may not have left the Wait yet)


class PurchaseOrder(Entity):
    qty = traced(0)


def position():
    return on_hand.value + on_order.value - backordered.value


def serve(block, c, port):
    """Serve from stock, or backorder. Either way, review the position and maybe order."""
    if not backordered.value and on_hand.value >= c.qty:
        on_hand.add(-c.qty)
        out = 0
    else:
        backordered.add(c.qty)
        out = 1
    if position() <= S_LOW:
        q = S_UP - position()
        on_order.add(q)
        block.create(lambda: PurchaseOrder(qty=q), 2)
    yield block.send(c, out)


def receive(block, po, port):
    on_order.add(-po.qty)
    on_hand.add(po.qty)
    block.model.signal()  # backorders re-check their condition
    yield block.send(po)


def fillable(c, block):
    """FIFO: only the oldest unfilled backorder may take stock, and only all of its quantity."""
    head = next(e for e in block.contents if not e.filled)
    return head is c and on_hand.value >= c.qty


def fill(c, block):
    c.filled = True
    on_hand.add(-c.qty)
    backordered.add(-c.qty)


customers = model.add(Source("customers", dist.expo(1 / 5), entity=lambda rng: Customer(qty=rng.randint(1, 3))))
store = model.add(Custom("store", serve, outputs=3))
backorders = model.add(Wait("backorders", condition=fillable, on_free=fill))
served = model.add(Sink("served"))
late = model.add(Sink("served_late"))
lead = model.add(Delay("lead_time", dist.uniform(2, 4)))
dock = model.add(Custom("receive", receive))
received = model.add(Sink("received"))

model.connect(customers.out, store.inp)
model.connect(store.out0, served.inp)
model.connect(store.out1, backorders.inp)
model.connect(store.out2, lead.inp)
model.connect(backorders.out, late.inp)
model.connect(lead.out, dock.inp)
model.connect(dock.out, received.inp)
