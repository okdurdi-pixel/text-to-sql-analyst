"""Deterministic sample database. Real SQLite, seeded in code, no external data."""
from __future__ import annotations

import sqlite3

SCHEMA_DDL = """
CREATE TABLE customers (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, segment TEXT NOT NULL,
  region TEXT NOT NULL, country TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE products (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
  unit_price REAL NOT NULL CHECK (unit_price >= 0));
CREATE TABLE orders (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  order_date TEXT NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_price REAL NOT NULL, status TEXT NOT NULL);
CREATE INDEX idx_orders_date ON orders(order_date);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_orders_product ON orders(product_id);
CREATE INDEX idx_customers_region ON customers(region);
"""

CUSTOMERS = [
    (1, "Acme Retail", "Enterprise", "North", "India", "2023-01-14"),
    (2, "Beta Stores", "SMB", "South", "India", "2023-03-02"),
    (3, "Cedar Labs", "Enterprise", "North", "UAE", "2023-05-19"),
    (4, "Delta Foods", "SMB", "West", "India", "2023-07-08"),
    (5, "Ember Health", "Mid-Market", "East", "India", "2023-09-21"),
    (6, "Fjord Supply", "Enterprise", "West", "Norway", "2024-01-11"),
    (7, "Grain Co", "SMB", "South", "India", "2024-02-03"),
    (8, "Harbor Tech", "Mid-Market", "North", "Singapore", "2024-04-17"),
]
PRODUCTS = [
    (1, "Analytics Suite", "Software", 499.0),
    (2, "Data Pipeline", "Software", 299.0),
    (3, "Sensor Kit", "Hardware", 149.0),
    (4, "Gateway Unit", "Hardware", 249.0),
    (5, "Support Plan", "Services", 99.0),
    (6, "Training Day", "Services", 399.0),
]
# (id, customer, product, date, qty, price, status) — fixed rows, hand-auditable.
ORDERS = [
    (1, 1, 1, "2024-01-05", 4, 499.0, "completed"), (2, 2, 3, "2024-01-12", 10, 149.0, "completed"),
    (3, 3, 2, "2024-01-20", 2, 299.0, "completed"), (4, 4, 5, "2024-02-03", 6, 99.0, "completed"),
    (5, 5, 1, "2024-02-14", 1, 499.0, "completed"), (6, 6, 4, "2024-02-22", 8, 249.0, "completed"),
    (7, 7, 3, "2024-03-04", 12, 149.0, "completed"), (8, 8, 2, "2024-03-15", 3, 299.0, "completed"),
    (9, 1, 5, "2024-03-28", 4, 99.0, "refunded"), (10, 2, 1, "2024-04-06", 2, 499.0, "completed"),
    (11, 3, 6, "2024-04-18", 2, 399.0, "completed"), (12, 4, 3, "2024-05-02", 20, 149.0, "completed"),
    (13, 5, 2, "2024-05-16", 5, 299.0, "completed"), (14, 6, 1, "2024-06-01", 3, 499.0, "completed"),
    (15, 7, 5, "2024-06-13", 9, 99.0, "completed"), (16, 8, 4, "2024-07-04", 6, 249.0, "completed"),
    (17, 1, 2, "2024-07-19", 4, 299.0, "completed"), (18, 2, 6, "2024-08-08", 1, 399.0, "completed"),
    (19, 3, 1, "2024-08-25", 6, 499.0, "completed"), (20, 4, 4, "2024-09-09", 4, 249.0, "pending"),
    (21, 5, 3, "2024-09-21", 15, 149.0, "completed"), (22, 6, 5, "2024-10-03", 12, 99.0, "completed"),
    (23, 7, 2, "2024-10-17", 2, 299.0, "completed"), (24, 8, 1, "2024-11-05", 2, 499.0, "completed"),
    (25, 1, 6, "2024-11-20", 3, 399.0, "completed"), (26, 2, 4, "2024-12-02", 5, 249.0, "completed"),
    (27, 3, 3, "2024-12-15", 7, 149.0, "completed"), (28, 5, 5, "2025-01-10", 8, 99.0, "completed"),
    (29, 6, 2, "2025-01-24", 4, 299.0, "completed"), (30, 8, 6, "2025-02-07", 2, 399.0, "completed"),
]


def build_sample_db(path: str = ":memory:") -> sqlite3.Connection:
    """Create and seed the sample DB. Caller owns the connection."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_DDL)
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?)", CUSTOMERS)
    conn.executemany("INSERT INTO products VALUES (?,?,?,?)", PRODUCTS)
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?)", ORDERS)
    conn.commit()
    return conn


def open_readonly(path: str) -> sqlite3.Connection:
    """Open an on-disk DB read-only via URI mode, so writes fail at the engine."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn
