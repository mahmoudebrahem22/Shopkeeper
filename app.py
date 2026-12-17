import os, random, sqlite3
from datetime import datetime, timedelta
from flask import Flask, g, render_template, request, redirect, url_for, flash

app = Flask(__name__)
app.secret_key = "change-me"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "store.db")
STATUSES = ["pending", "paid", "shipped", "cancelled"]
LOW_STOCK = 5


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def init_db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
        category TEXT, price REAL NOT NULL, stock INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, customer TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', created TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER,
        product_id INTEGER, qty INTEGER, price REAL);
    """)
    if not con.execute("SELECT 1 FROM products").fetchone():  # demo data
        items = [("Ceramic Mug", "Home", 12), ("Linen Tote", "Bags", 18), ("Desk Lamp", "Home", 45),
                 ("Notebook Set", "Stationery", 9), ("Leather Wallet", "Bags", 30), ("Wall Clock", "Home", 25)]
        for n, c, p in items:
            con.execute("INSERT INTO products(name,category,price,stock) VALUES(?,?,?,?)", (n, c, p, random.randint(3, 40)))
        names = ["Sara", "Omar", "Mona", "Youssef", "Laila", "Ahmed", "Nour"]
        for _ in range(60):
            when = datetime.now() - timedelta(days=random.randint(0, 29), hours=random.randint(0, 20))
            cur = con.execute("INSERT INTO orders(customer,status,created) VALUES(?,?,?)",
                              (random.choice(names), random.choice(STATUSES[:3]), when.isoformat(timespec="minutes")))
            for pid, _, price in random.sample([(i + 1, n, p) for i, (n, c, p) in enumerate(items)], random.randint(1, 3)):
                con.execute("INSERT INTO order_items(order_id,product_id,qty,price) VALUES(?,?,?,?)",
                            (cur.lastrowid, pid, random.randint(1, 3), price))
    con.commit()
    con.close()


@app.route("/")
def dashboard():
    q = db().execute
    live = "o.status != 'cancelled'"
    kpi = q(f"""SELECT COALESCE(SUM(i.qty*i.price),0) revenue, COUNT(DISTINCT o.id) orders
                FROM orders o JOIN order_items i ON i.order_id=o.id WHERE {live}""").fetchone()
    since = (datetime.now() - timedelta(days=13)).date().isoformat()
    rows = {r["d"]: r["t"] for r in q(f"""SELECT substr(o.created,1,10) d, SUM(i.qty*i.price) t FROM orders o
                JOIN order_items i ON i.order_id=o.id WHERE {live} AND d>=? GROUP BY d""", (since,))}
    days = [(datetime.now() - timedelta(days=n)).date().isoformat() for n in range(13, -1, -1)]
    top = q(f"""SELECT p.name, SUM(i.qty) units, SUM(i.qty*i.price) revenue FROM order_items i
                JOIN products p ON p.id=i.product_id JOIN orders o ON o.id=i.order_id
                WHERE {live} GROUP BY p.id ORDER BY revenue DESC LIMIT 5""").fetchall()
    low = q("SELECT * FROM products WHERE stock<=? ORDER BY stock", (LOW_STOCK,)).fetchall()
    recent = q("""SELECT o.*, SUM(i.qty*i.price) total FROM orders o JOIN order_items i ON i.order_id=o.id
                  GROUP BY o.id ORDER BY o.created DESC LIMIT 6""").fetchall()
    avg = kpi["revenue"] / kpi["orders"] if kpi["orders"] else 0
    return render_template("dashboard.html", kpi=kpi, avg=avg, top=top, low=low, recent=recent,
                           labels=[d[5:] for d in days], values=[round(rows.get(d, 0), 2) for d in days])


@app.route("/products", methods=["GET", "POST"])
def products():
    if request.method == "POST":
        f = request.form
        try:
            db().execute("INSERT INTO products(name,category,price,stock) VALUES(?,?,?,?)",
                         (f["name"].strip(), f["category"].strip(), float(f["price"]), int(f["stock"])))
            db().commit()
            flash("Product added.")
        except (ValueError, KeyError):
            flash("Enter a valid price and stock number.")
        return redirect(url_for("products"))
    return render_template("products.html", products=db().execute("SELECT * FROM products ORDER BY name").fetchall(), low=LOW_STOCK)


@app.post("/products/<int:pid>/stock")
def set_stock(pid):
    db().execute("UPDATE products SET stock=? WHERE id=?", (max(0, int(request.form["stock"])), pid))
    db().commit()
    flash("Stock updated.")
    return redirect(url_for("products"))


@app.post("/products/<int:pid>/delete")
def delete_product(pid):
    db().execute("DELETE FROM products WHERE id=?", (pid,))
    db().commit()
    flash("Product deleted.")
    return redirect(url_for("products"))


@app.route("/orders", methods=["GET", "POST"])
def orders():
    if request.method == "POST":
        f = request.form
        p = db().execute("SELECT * FROM products WHERE id=?", (f["product_id"],)).fetchone()
        qty = int(f["qty"])
        if not p or qty < 1 or qty > p["stock"]:
            flash("Not enough stock for that order.")
        else:
            cur = db().execute("INSERT INTO orders(customer,created) VALUES(?,?)",
                               (f["customer"].strip(), datetime.now().isoformat(timespec="minutes")))
            db().execute("INSERT INTO order_items(order_id,product_id,qty,price) VALUES(?,?,?,?)",
                         (cur.lastrowid, p["id"], qty, p["price"]))
            db().execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, p["id"]))
            db().commit()
            flash("Order created.")
        return redirect(url_for("orders"))
    status = request.args.get("status", "")
    rows = db().execute("""SELECT o.*, SUM(i.qty*i.price) total, SUM(i.qty) items FROM orders o
        JOIN order_items i ON i.order_id=o.id WHERE (?='' OR o.status=?)
        GROUP BY o.id ORDER BY o.created DESC""", (status, status)).fetchall()
    prods = db().execute("SELECT * FROM products WHERE stock>0 ORDER BY name").fetchall()
    return render_template("orders.html", orders=rows, products=prods, statuses=STATUSES, current=status)


@app.post("/orders/<int:oid>/status")
def set_status(oid):
    if request.form["status"] in STATUSES:
        db().execute("UPDATE orders SET status=? WHERE id=?", (request.form["status"], oid))
        db().commit()
    return redirect(request.referrer or url_for("orders"))


init_db()  # runs on import too, so gunicorn works

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"\n  Open http://127.0.0.1:{port}\n")
    app.run(debug=True, port=port)
