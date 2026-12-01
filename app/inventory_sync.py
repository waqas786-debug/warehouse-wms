import sqlite3, os, datetime

def get_db_path():
    for root, _, files in os.walk("."):
        for f in files:
            if f.endswith(".db") or f.endswith(".sqlite3"):
                return os.path.join(root, f)
    return os.path.join("instance", "wms.db")

def get_total_product_stock(product_id):
    """Returns exact live stock across all warehouse bins for a product."""
    dbp = get_db_path()
    if not os.path.exists(dbp):
        return 0
    con = sqlite3.connect(dbp)
    cur = con.cursor()
    total = 0
    for t in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]:
        cols = [c[1] for c in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        if "product_id" in cols and "quantity" in cols and "stock" in t.lower():
            row = cur.execute(f"SELECT COALESCE(SUM(quantity), 0) FROM {t} WHERE product_id = ?", (product_id,)).fetchone()
            total = int(row[0] or 0)
            break
    con.close()
    return total

def deduct_stock_across_bins(product_id, qty_needed):
    """Deducts stock across multiple bins cleanly if total live inventory >= qty_needed."""
    qty_needed = int(qty_needed)
    if qty_needed <= 0:
        return True, "Zero quantity"
    dbp = get_db_path()
    con = sqlite3.connect(dbp)
    cur = con.cursor()
    stock_table = None
    for t in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]:
        cols = [c[1] for c in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        if "product_id" in cols and "quantity" in cols and "stock" in t.lower():
            stock_table = t
            break
    if not stock_table:
        con.close()
        return False, "Stock table not found"

    rows = cur.execute(f"SELECT id, quantity FROM {stock_table} WHERE product_id = ? AND quantity > 0 ORDER BY quantity DESC", (product_id,)).fetchall()
    total_avail = sum(int(r[1]) for r in rows)
    if total_avail < qty_needed:
        con.close()
        return False, f"Insufficient total stock! Required: {qty_needed}, Available across all bins: {total_avail}"

    rem = qty_needed
    for row_id, avail in rows:
        if rem <= 0:
            break
        take = min(int(avail), rem)
        cur.execute(f"UPDATE {stock_table} SET quantity = quantity - ? WHERE id = ?", (take, row_id))
        rem -= take

    con.commit()
    con.close()
    return True, f"Deducted {qty_needed} units across bins"

def credit_stock_to_primary_bin(product_id, qty_add):
    """Credits inbound GRN / stock return directly to the product's active warehouse bin."""
    qty_add = int(qty_add)
    if qty_add <= 0:
        return True
    dbp = get_db_path()
    con = sqlite3.connect(dbp)
    cur = con.cursor()
    stock_table = None
    for t in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]:
        cols = [c[1] for c in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        if "product_id" in cols and "quantity" in cols and "stock" in t.lower():
            stock_table = t
            break
    if stock_table:
        row = cur.execute(f"SELECT id FROM {stock_table} WHERE product_id = ? ORDER BY quantity DESC LIMIT 1", (product_id,)).fetchone()
        if row:
            cur.execute(f"UPDATE {stock_table} SET quantity = quantity + ? WHERE id = ?", (qty_add, row[0]))
        else:
            cols = [c[1] for c in cur.execute(f"PRAGMA table_info({stock_table})").fetchall()]
            if "bin_id" in cols:
                b = cur.execute("SELECT id FROM bins LIMIT 1").fetchone()
                bid = b[0] if b else 1
                cur.execute(f"INSERT INTO {stock_table} (product_id, bin_id, quantity) VALUES (?, ?, ?)", (product_id, bid, qty_add))
            else:
                cur.execute(f"INSERT INTO {stock_table} (product_id, quantity) VALUES (?, ?)", (product_id, qty_add))
        con.commit()
    con.close()
    return True


def get_live_stock(product_id=None):
    import sqlite3, os
    for root, _, files in os.walk("."):
        for f in files:
            if f.endswith(".db") or f.endswith(".sqlite3"):
                con = sqlite3.connect(os.path.join(root, f))
                con.row_factory = sqlite3.Row
                cur = con.cursor()
                tables = {r[0].lower(): r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                pt = tables.get("product") or tables.get("products")
                st = tables.get("stock") or tables.get("inventory") or tables.get("bin_stock")
                if pt and st:
                    rows = [dict(r) for r in cur.execute(f"""
                        SELECT p.id, p.name, COALESCE(SUM(s.quantity), 0) AS quantity
                        FROM {pt} p LEFT JOIN {st} s ON s.product_id = p.id
                        GROUP BY p.id
                    """).fetchall()]
                    con.close()
                    if product_id is not None:
                        for r in rows:
                            if r["id"] == product_id:
                                return int(r["quantity"] or 0)
                        return 0
                    return rows
                con.close()
    return 0 if product_id is not None else []
