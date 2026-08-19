import sqlite3
from datetime import datetime, timezone
from decimal import Decimal


class Database:
    def __init__(self, path):
        self.path = path

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self):
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                full_name TEXT,
                username TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS medicines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                generic TEXT,
                strength TEXT,
                dosage TEXT,
                company TEXT,
                price TEXT NOT NULL,
                unit TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_medicine_name ON medicines(name);
            CREATE INDEX IF NOT EXISTS idx_medicine_generic ON medicines(generic);
            CREATE INDEX IF NOT EXISTS idx_medicine_company ON medicines(company);

            CREATE TABLE IF NOT EXISTS cart (
                user_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                PRIMARY KEY(user_id, medicine_id),
                FOREIGN KEY(medicine_id) REFERENCES medicines(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                total TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                medicine_id INTEGER,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                price TEXT NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE
            );
            """)

    def upsert_user(self, user_id, full_name, username):
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as c:
            c.execute("""
                INSERT INTO users(user_id, full_name, username, created_at)
                VALUES(?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    full_name=excluded.full_name,
                    username=excluded.username
            """, (user_id, full_name, username, now))

    def replace_medicines(self, rows):
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as c:
            c.execute("DELETE FROM medicines")
            c.executemany("""
                INSERT INTO medicines
                (name,generic,strength,dosage,company,price,unit,created_at)
                VALUES(?,?,?,?,?,?,?,?)
            """, [
                (
                    r["name"], r["generic"], r["strength"], r["dosage"],
                    r["company"], r["price"], r["unit"], now
                ) for r in rows
            ])
            return len(rows)

    def search_medicines(self, query, limit=6, offset=0):
        q = f"%{query.strip().lower()}%"
        with self.connect() as c:
            rows = c.execute("""
                SELECT * FROM medicines
                WHERE lower(name) LIKE ?
                   OR lower(generic) LIKE ?
                   OR lower(strength) LIKE ?
                   OR lower(dosage) LIKE ?
                   OR lower(company) LIKE ?
                ORDER BY name
                LIMIT ? OFFSET ?
            """, (q, q, q, q, q, limit, offset)).fetchall()
            return [dict(r) for r in rows]

    def get_medicine(self, medicine_id):
        with self.connect() as c:
            r = c.execute("SELECT * FROM medicines WHERE id=?", (medicine_id,)).fetchone()
            return dict(r) if r else None

    def add_to_cart(self, user_id, medicine_id, quantity):
        with self.connect() as c:
            c.execute("""
                INSERT INTO cart(user_id, medicine_id, quantity)
                VALUES(?,?,?)
                ON CONFLICT(user_id, medicine_id)
                DO UPDATE SET quantity = quantity + excluded.quantity
            """, (user_id, medicine_id, quantity))

    def get_cart(self, user_id):
        with self.connect() as c:
            rows = c.execute("""
                SELECT cart.user_id, cart.medicine_id, cart.quantity,
                       medicines.name, medicines.price, medicines.unit
                FROM cart
                JOIN medicines ON medicines.id = cart.medicine_id
                WHERE cart.user_id=?
                ORDER BY medicines.name
            """, (user_id,)).fetchall()
            return [dict(r) for r in rows]

    def get_cart_item(self, user_id, medicine_id):
        with self.connect() as c:
            r = c.execute("""
                SELECT cart.*, medicines.name, medicines.price, medicines.unit
                FROM cart JOIN medicines ON medicines.id=cart.medicine_id
                WHERE cart.user_id=? AND cart.medicine_id=?
            """, (user_id, medicine_id)).fetchone()
            return dict(r) if r else None

    def update_cart_quantity(self, user_id, medicine_id, quantity):
        with self.connect() as c:
            c.execute("""
                UPDATE cart SET quantity=?
                WHERE user_id=? AND medicine_id=?
            """, (quantity, user_id, medicine_id))

    def remove_cart_item(self, user_id, medicine_id):
        with self.connect() as c:
            c.execute(
                "DELETE FROM cart WHERE user_id=? AND medicine_id=?",
                (user_id, medicine_id)
            )

    def clear_cart(self, user_id):
        with self.connect() as c:
            c.execute("DELETE FROM cart WHERE user_id=?", (user_id,))

    def create_order(self, user_id, customer_name, phone, address, items, total):
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as c:
            cur = c.execute("""
                INSERT INTO orders(user_id, customer_name, phone, address, total, status, created_at)
                VALUES(?,?,?,?,?,'pending',?)
            """, (user_id, customer_name, phone, address, str(total), now))
            order_id = cur.lastrowid
            c.executemany("""
                INSERT INTO order_items(order_id, medicine_id, name, quantity, price)
                VALUES(?,?,?,?,?)
            """, [
                (order_id, i["medicine_id"], i["name"], i["quantity"], str(i["price"]))
                for i in items
            ])
            return order_id

    def get_order(self, order_id):
        with self.connect() as c:
            order = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if not order:
                return None
            items = c.execute(
                "SELECT * FROM order_items WHERE order_id=? ORDER BY id",
                (order_id,)
            ).fetchall()
            result = dict(order)
            result["items"] = [dict(i) for i in items]
            return result

    def get_recent_orders(self, limit=20):
        with self.connect() as c:
            ids = c.execute(
                "SELECT id FROM orders ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self.get_order(r["id"]) for r in ids]

    def get_user_orders(self, user_id, limit=10):
        with self.connect() as c:
            rows = c.execute("""
                SELECT * FROM orders WHERE user_id=?
                ORDER BY id DESC LIMIT ?
            """, (user_id, limit)).fetchall()
            return [dict(r) for r in rows]

    def update_order_status(self, order_id, status):
        with self.connect() as c:
            c.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))

    def get_all_user_ids(self):
        with self.connect() as c:
            return [r["user_id"] for r in c.execute("SELECT user_id FROM users").fetchall()]

    def stats(self):
        with self.connect() as c:
            medicines = c.execute("SELECT COUNT(*) n FROM medicines").fetchone()["n"]
            users = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            orders = c.execute("SELECT COUNT(*) n FROM orders").fetchone()["n"]
            pending = c.execute(
                "SELECT COUNT(*) n FROM orders WHERE status='pending'"
            ).fetchone()["n"]
            value = c.execute(
                "SELECT COALESCE(SUM(CAST(total AS REAL)),0) n FROM orders"
            ).fetchone()["n"]
            return {
                "medicines": medicines,
                "users": users,
                "orders": orders,
                "pending": pending,
                "order_value": value,
            }
