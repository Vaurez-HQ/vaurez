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
"""
from vz import Entity, Model, dist, traced
from vz.blocks import Custom, Sink, Source, Wait

S_LOW, S_UP, START = 35, 80, 80

model = Model(seed=505)
inv = {}  # model state that is not an entity: on hand, on order, backorder FIFO; reset per replication


class Customer(Entity):
    qty = traced(1)


def position():
    return inv["on_hand"] + inv["on_order"] - sum(c.qty for c in inv["back"])


def log_stock(block):
    model.emit({"on_hand": inv["on_hand"], "on_order": inv["on_order"],
                "backordered": sum(c.qty for c in inv["back"])}, block=block)


def review(block):
    if position() <= S_LOW:
        q = S_UP - position()
        inv["on_order"] += q
        model.emit({"order": q}, block=block)
        block.env.process(deliver(block, q))


def deliver(block, q):
    yield block.env.timeout(block.model.rng.uniform(2, 4))
    inv["on_order"] -= q
    inv["on_hand"] += q
    log_stock(block)
    model.signal()  # backorders re-check their condition


def reset(block):
    """Custom start runs once per replication: the only place to reset user state."""
    inv.update(on_hand=START, on_order=0, back=[])
    log_stock(block)
    yield block.env.timeout(0)


def serve(block, c, port):
    if not inv["back"] and inv["on_hand"] >= c.qty:
        inv["on_hand"] -= c.qty
        review(block)
        log_stock(block)
        yield block.send(c, 0)
    else:
        inv["back"].append(c)
        review(block)
        log_stock(block)
        yield block.send(c, 1)


def fill(c, block):
    """FIFO: only the oldest backorder may take stock. Side effect inside a condition."""
    if inv["back"] and inv["back"][0] is c and inv["on_hand"] >= c.qty:
        inv["back"].pop(0)
        inv["on_hand"] -= c.qty
        log_stock(block)
        return True
    return False


customers = model.add(Source("customers", dist.expo(1 / 5), entity=lambda rng: Customer(qty=rng.randint(1, 3))))
store = model.add(Custom("store", serve, outputs=2, start=reset))
backorders = model.add(Wait("backorders", condition=fill))
served = model.add(Sink("served"))
late = model.add(Sink("served_late"))

model.connect(customers.out, store.inp)
model.connect(store.out0, served.inp)
model.connect(store.out1, backorders.inp)
model.connect(backorders.out, late.inp)
