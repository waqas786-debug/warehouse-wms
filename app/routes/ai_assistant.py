import os, re, sqlite3
from flask import Blueprint, request, jsonify
from app.branding import get_brand
from app.inventory_sync import get_live_stock

ai_bp = Blueprint("ai", __name__)

def _get_db_path():
    for root, _, files in os.walk("."):
        for f in files:
            if f.endswith(".db") or f.endswith(".sqlite3"):
                return os.path.join(root, f)
    return None

def _answer_wms_query(question: str) -> str:
    brand = get_brand()
    curr = brand.get("currency_symbol", "Rs.")
    unit = brand.get("unit_label", "Units")
    item_term = brand.get("item_term", "Catalog SKUs")
    ledger_term = brand.get("ledger_term", "Khata & Ledger")
    company = brand.get("company_name", "MOLOGIX WMS")

    q = (question or "").strip().lower()
    if not q:
        return f"Assalam-o-Alaikum! Main **{company}** ka Live AI Copilot hoon. Mujh se live stock, low stock, {ledger_term}, orders, ya suppliers ke baray mein kuch bhi poochein."

    dbp = _get_db_path()
    if not dbp:
        return "Database file not found."

    con = sqlite3.connect(dbp)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    tables = {r[0].lower(): r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    inv_rows = []
    pt = tables.get("product") or tables.get("products")
    st = tables.get("stock") or tables.get("inventory") or tables.get("bin_stock")
    if pt:
        pcols = [c[1] for c in cur.execute(f"PRAGMA table_info({pt})").fetchall()]
        if st:
            scols = [c[1] for c in cur.execute(f"PRAGMA table_info({st})").fetchall()]
            if "product_id" in scols and "quantity" in scols:
                sql = f"""
                    SELECT p.id, p.name, {'p.sku,' if 'sku' in pcols else "'' as sku,"}
                           {'p.price,' if 'price' in pcols else ('p.unit_price as price,' if 'unit_price' in pcols else '0 as price,')}
                           COALESCE(SUM(s.quantity), 0) as total_qty
                    FROM {pt} p LEFT JOIN {st} s ON s.product_id = p.id
                    GROUP BY p.id ORDER BY total_qty DESC
                """
                inv_rows = [dict(r) for r in cur.execute(sql).fetchall()]
        if not inv_rows and "quantity" in pcols:
            inv_rows = [dict(r) for r in cur.execute(f"SELECT id, name, '' as sku, 0 as price, COALESCE(quantity,0) as total_qty FROM {pt} ORDER BY total_qty DESC").fetchall()]

    # Specific product match
    for item in inv_rows:
        iname = (item.get("name") or "").lower()
        isku = (item.get("sku") or "").lower()
        words = [w for w in re.findall(r"[a-z0-9]{3,}", iname) if w not in ("oil", "can", "drum", "pail", "bottle", "box")]
        if (isku and isku in q) or (iname and iname in q) or (words and sum(1 for w in words if w in q) >= 2):
            con.close()
            qty = int(item["total_qty"] or 0)
            price = float(item["price"] or 0)
            return (
                f"**{item['name']}** (`{item['sku'] or 'SKU'}`) Live Stock:\n"
                f"• Available Quantity: **{qty:,} {unit}**\n"
                f"• Unit Rate: **{curr} {price:,.0f}**\n"
                f"• Stock Valuation: **{curr} {qty * price:,.0f}**\n"
                f"• Status: {'✅ In Stock' if qty >= 50 else '⚠️ Low Stock'}"
            )

    # Stock / Inventory / Low Stock queries
    if any(k in q for k in ["stock", "inventory", "item", "sku", "kitna", "kitni", "kam", "low", "zyada", "available", "product", "maal", "list"]):
        total_skus = len(inv_rows)
        total_units = sum(int(r["total_qty"] or 0) for r in inv_rows)
        low_items = [r for r in inv_rows if int(r["total_qty"] or 0) < 50]
        if any(k in q for k in ["low", "kam", "short", "khatam", "reorder"]):
            con.close()
            if not low_items:
                return f"✅ **Zero Low-Stock Alerts!** Tamam {total_skus} {item_term} mein healthy stock mojood hai (Total: **{total_units:,} {unit}**)."
            lines = "\n".join([f"• **{r['name']}**: {int(r['total_qty'])} {unit}" for r in low_items])
            return f"⚠️ **Low Stock Alert ({len(low_items)} items):**\n{lines}"
        lines = "\n".join([f"• **{r['name']}**: **{int(r['total_qty']):,} {unit}**" for r in inv_rows[:8]])
        con.close()
        return (
            f"📦 **{company} Live Inventory ({total_skus} {item_term} | {total_units:,} {unit}):**\n"
            f"{lines}"
        )

    # Khata / Ledger / Customer / Udhaar / Vasooli queries
    if any(k in q for k in ["khata", "ledger", "udhaar", "udhar", "balance", "vasooli", "customer", "dealer", "receivable", "payable", "paisa", "paise", "party"]):
        kt = tables.get("khata") or tables.get("ledger") or tables.get("khata_entry") or tables.get("khata_entries") or tables.get("customer") or tables.get("customers")
        if kt:
            rows = [dict(r) for r in cur.execute(f"SELECT * FROM {kt}").fetchall()]
            for r in rows:
                pname = str(r.get("party_name") or r.get("name") or r.get("customer_name") or "").strip()
                if pname and pname.lower() in q:
                    con.close()
                    bal = r.get("balance") or r.get("net_balance") or r.get("amount") or 0
                    return f"📒 **{pname}** ka live {ledger_term} balance: **{curr} {float(bal):,.0f}**"
            con.close()
            return f"📒 **{ledger_term}:** System mein total **{len(rows)}** ledger records active hain. Kisi specific party ka naam likh kar un ka exact balance pooch sakte hain."

    # Orders / Outbound / Dispatch queries
    if any(k in q for k in ["order", "outbound", "dispatch", "pending", "sale", "delivery", "bhejna", "fulfill"]):
        ot = tables.get("sales_order") or tables.get("sales_orders") or tables.get("outbound_order") or tables.get("orders")
        if ot:
            rows = [dict(r) for r in cur.execute(f"SELECT * FROM {ot}").fetchall()]
            pending = [r for r in rows if str(r.get("status", "")).lower() in ("pending", "completed", "new", "processing")]
            dispatched = [r for r in rows if "dispatch" in str(r.get("status", "")).lower()]
            con.close()
            return f"🚚 **Outbound Orders:** Total **{len(rows)}** orders | Dispatched: **{len(dispatched)}** | Pending: **{len(pending)}**"

    # Inbound / Suppliers queries
    if any(k in q for k in ["inbound", "po", "purchase", "supplier", "vendor", "grn"]):
        pot = tables.get("purchase_order") or tables.get("purchase_orders")
        supt = tables.get("supplier") or tables.get("suppliers")
        po_cnt = cur.execute(f"SELECT COUNT(*) FROM {pot}").fetchone()[0] if pot else 0
        sup_cnt = cur.execute(f"SELECT COUNT(*) FROM {supt}").fetchone()[0] if supt else 0
        con.close()
        return f"📥 **Inbound & Suppliers:** **{sup_cnt}** registered suppliers aur **{po_cnt}** purchase orders active hain."

    # Fleet / Shipments queries
    if any(k in q for k in ["fleet", "shipment", "truck", "vehicle", "pod", "tracking"]):
        sht = tables.get("shipment") or tables.get("shipments")
        sh_cnt = cur.execute(f"SELECT COUNT(*) FROM {sht}").fetchone()[0] if sht else 0
        con.close()
        return f"🚛 **Fleet & Logistics:** Total **{sh_cnt}** shipments tracked hain."

    total_skus = len(inv_rows)
    total_units = sum(int(r["total_qty"] or 0) for r in inv_rows)
    con.close()
    return (
        f"🤖 **{company} Live Overview:** {total_skus} {item_term} ({total_units:,} {unit} total stock).\n"
        f"Aap mujh se live stock, low-stock alerts, {ledger_term}, pending orders, ya suppliers ke baray mein kuch bhi pooch sakte hain!"
    )

@ai_bp.route("/ai/chat", methods=["POST", "GET"])
def ai_copilot_endpoint():
    data = request.get_json(silent=True) or request.form or request.args or {}
    q = data.get("question") or data.get("message") or data.get("prompt") or data.get("query") or ""
    ans = _answer_wms_query(q)
    return jsonify({"status": "ok", "reply": ans, "answer": ans, "response": ans})
