"""Orders, payments and deliveries in SQLite: reference facts the app only reads.

The database is rebuilt from the synthetic fixtures every time the app starts.
"""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from app.core.settings import get_settings

TABLES = """
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS payments;
CREATE TABLE orders (order_id TEXT PRIMARY KEY, customer_id TEXT, status TEXT, currency TEXT,
                     delivery TEXT);
CREATE TABLE payments (payment_ref TEXT PRIMARY KEY, order_id TEXT, customer_id TEXT, status TEXT,
                       amount_minor_units INTEGER, currency TEXT);
CREATE INDEX payments_by_order ON payments (order_id);
"""


def build(path: str, fixtures: str) -> dict[str, int]:
    with Path(fixtures).open() as lines:
        worlds = [json.loads(line) for line in lines]
    orders, payments = [], []
    for world in worlds:
        order, customer = world["order"], world["customer_id"]
        order_id = order["order_id"] if order else None
        if order:
            delivery = json.dumps(world["delivery"])
            row = (order_id, customer, order["status"], order["currency"], delivery)
            orders.append(row)
        for paid in world["payment_events"]:
            money = (paid["amount_minor_units"], paid["currency"])
            payments.append((paid["payment_ref"], order_id, customer, paid["status"], *money))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(TABLES)
        db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", orders)
        db.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?)", payments)
    return {"orders": len(orders), "payments": len(payments)}


def find_order(path: str, order_id: str) -> dict[str, Any] | None:
    """The order with its payments and delivery, or None if there is no such order."""
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        order = db.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        if order is None:
            return None
        paid = db.execute("SELECT * FROM payments WHERE order_id = ?", (order_id,)).fetchall()
    found = dict(order)
    found["delivery"] = json.loads(found["delivery"])
    return {**found, "payments": [dict(row) for row in paid]}


def find_orders_in(path: str, text: str) -> list[dict[str, Any]]:
    """The known orders whose numbers appear in the text."""
    found = (find_order(path, number) for number in re.findall(r"ORD-\d+", text))
    return [order for order in found if order]


if __name__ == "__main__":
    settings = get_settings()
    print(build(settings.sqlite_path, settings.records_path), "->", settings.sqlite_path)
