"""Databases from before order codes gain a code for every order and keep their data."""
import sqlite3

from app.sandbox.db import DEFAULT_SYNTHETIC_ORDERS, init_db
from app.sandbox.service import find_owned_order


def test_upgrade_adds_codes_and_keeps_orders(tmp_path):
    path = str(tmp_path / "old.db")
    init_db(path).close()
    # Rebuild orders the way it was before the access_code column existed.
    conn = sqlite3.connect(path)
    with conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("CREATE TABLE old_orders AS SELECT id, customer_name, currency, paid_amount, refundable_amount, "
                     "original_destination, status, created_at FROM orders")
        conn.execute("DROP TABLE orders")
        conn.execute("ALTER TABLE old_orders RENAME TO orders")
        conn.execute("INSERT INTO orders (id, customer_name, currency, paid_amount, refundable_amount, original_destination, status) "
                     "VALUES ('ORD-900', 'Added later', 'BDT', 1000, 600, 'card_x', 'partially_refunded')")
    conn.close()

    conn = init_db(path)
    try:
        codes = dict(conn.execute("SELECT id, access_code FROM orders").fetchall())
        for seed in DEFAULT_SYNTHETIC_ORDERS:
            assert codes[seed["id"]] == seed["access_code"]
        assert len(codes["ORD-900"]) == 8 and codes["ORD-900"] not in {s["access_code"] for s in DEFAULT_SYNTHETIC_ORDERS}
        assert conn.execute("SELECT refundable_amount FROM orders WHERE id = 'ORD-900'").fetchone()[0] == 600
        assert find_owned_order(conn, "ORD-900", codes["ORD-900"].lower())["refundable_amount"] == 600
        assert find_owned_order(conn, "ORD-900", "RC7K-2M9Q") is None
        # A second start changes nothing.
        conn.close()
        conn = init_db(path)
        assert dict(conn.execute("SELECT id, access_code FROM orders").fetchall()) == codes
    finally:
        conn.close()


def test_order_without_a_code_cannot_be_claimed(tmp_path):
    conn = init_db(str(tmp_path / "db.db"))
    try:
        conn.execute("UPDATE orders SET access_code = NULL WHERE id = 'ORD-101'")
        assert find_owned_order(conn, "ORD-101", "RC7K-2M9Q") is None
        assert find_owned_order(conn, "ORD-404", "RC7K-2M9Q") is None
    finally:
        conn.close()
