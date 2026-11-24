import random
from datetime import datetime
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for
from app.extensions import db
import app.models as models

pos_bp = Blueprint("pos", __name__)

def _find_stock_records(prod):
    """Find live stock quantity & backing Inventory/Stock records for a Product."""
    # 1. Check direct column on Product
    for attr in ("quantity_on_hand", "stock_quantity", "quantity", "stock", "available_qty", "current_stock"):
        if hasattr(prod, attr):
            val = getattr(prod, attr)
            if val is not None:
                return int(val), [(prod, attr)]

    # 2. Check relationship attributes on Product (e.g., prod.inventories, prod.stocks, prod.inventory_items)
    for rel in ("inventories", "inventory", "stocks", "stock_items", "inventory_items", "balances"):
        if hasattr(prod, rel):
            obj = getattr(prod, rel)
            if obj is None:
                continue
            rows = obj if isinstance(obj, (list, tuple)) else [obj]
            targets = []
            total = 0
            for r in rows:
                for qcol in ("quantity_on_hand", "quantity", "stock_quantity", "available_qty", "qty", "stock"):
                    if hasattr(r, qcol):
                        v = int(getattr(r, qcol) or 0)
                        total += v
                        targets.append((r, qcol))
                        break
            if targets:
                return total, targets

    # 3. Query separate Inventory/Stock model by product_id
    for mname in dir(models):
        cls = getattr(models, mname)
        if hasattr(cls, "__table__") and cls is not models.Product:
            cols = {c.name for c in cls.__table__.columns}
            if "product_id" in cols:
                for qcol in ("quantity_on_hand", "quantity", "stock_quantity", "available_qty", "qty", "stock"):
                    if qcol in cols:
                        rows = cls.query.filter_by(product_id=prod.id).all()
                        total = sum(int(getattr(r, qcol) or 0) for r in rows)
                        targets = [(r, qcol) for r in rows]
                        return total, targets
    return 0, []

def _get_price(prod):
    for attr in ("unit_price", "selling_price", "price", "rate", "cost_price"):
        if hasattr(prod, attr):
            val = getattr(prod, attr)
            if val and float(val) > 0:
                return float(val)
    return 4500.0

@pos_bp.route("/pos")
def pos_terminal():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    products = models.Product.query.order_by(models.Product.id.asc()).all()
    clients = models.Client.query.order_by(models.Client.client_name.asc()).all() if hasattr(models, "Client") else []

    items = []
    for p in products:
        qty, _ = _find_stock_records(p)
        price = _get_price(p)
        items.append({
            "id": p.id,
            "sku": getattr(p, "sku", f"SKU-{p.id}"),
            "name": getattr(p, "name", f"Product {p.id}"),
            "unit": getattr(p, "unit", "Units"),
            "qty": qty,
            "price": price
        })

    return render_template("pos.html", items=items, clients=clients)

@pos_bp.route("/pos/checkout", methods=["POST"])
def pos_checkout():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "Session expired. Please login again."}), 401

    data = request.get_json(silent=True) or {}
    cart = data.get("items") or []
    payment_method = (data.get("payment_method") or "Cash").strip()
    customer_name = (data.get("customer_name") or "Walk-in Customer").strip()
    client_id = data.get("client_id")
    discount = float(data.get("discount") or 0)

    if not cart:
        return jsonify({"ok": False, "error": "Cart is empty."})

    resolved = []
    subtotal = 0.0
    for row in cart:
        pid = int(row.get("id"))
        req_qty = int(row.get("qty") or 0)
        rate = float(row.get("price") or 0)
        if req_qty <= 0:
            continue
        prod = models.Product.query.get(pid)
        if not prod:
            return jsonify({"ok": False, "error": f"Product ID {pid} not found."})
        avail, targets = _find_stock_records(prod)
        if req_qty > avail:
            return jsonify({"ok": False, "error": f"Insufficient stock for {prod.name}. Available: {avail}"})
        line_total = req_qty * rate
        subtotal += line_total
        resolved.append((prod, targets, req_qty, rate, line_total))

    if not resolved:
        return jsonify({"ok": False, "error": "No valid items in cart."})

    grand_total = max(0.0, subtotal - discount)
    inv_no = f"POS-{datetime.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"

    try:
        # Deduct sold quantity across backing inventory records
        for prod, targets, req_qty, _, _ in resolved:
            rem = req_qty
            for rec, qcol in targets:
                if rem <= 0:
                    break
                cur = int(getattr(rec, qcol) or 0)
                take = min(cur, rem)
                setattr(rec, qcol, cur - take)
                rem -= take

        # Record completed sale in CustomerOrder if available
        if hasattr(models, "CustomerOrder"):
            OrderModel = models.CustomerOrder
            order_kwargs = {}
            c_cols = {c.name for c in OrderModel.__table__.columns}
            if "order_number" in c_cols:
                order_kwargs["order_number"] = inv_no
            if "client_id" in c_cols:
                if client_id:
                    order_kwargs["client_id"] = int(client_id)
                else:
                    first_c = models.Client.query.first() if hasattr(models, "Client") else None
                    if first_c:
                        order_kwargs["client_id"] = first_c.id
            if "status" in c_cols:
                order_kwargs["status"] = "COMPLETED"
            if "total_amount" in c_cols:
                order_kwargs["total_amount"] = grand_total
            if "payment_method" in c_cols:
                order_kwargs["payment_method"] = payment_method
            if "notes" in c_cols:
                order_kwargs["notes"] = f"POS Counter Sale ({payment_method}) - {customer_name}"

            try:
                sp = db.session.begin_nested()
                new_order = OrderModel(**order_kwargs)
                db.session.add(new_order)
                db.session.flush()
                if hasattr(models, "CustomerOrderItem"):
                    ItemModel = models.CustomerOrderItem
                    i_cols = {c.name for c in ItemModel.__table__.columns}
                    for prod, _, req_qty, rate, line_total in resolved:
                        ikw = {}
                        if "order_id" in i_cols: ikw["order_id"] = new_order.id
                        if "product_id" in i_cols: ikw["product_id"] = prod.id
                        if "quantity" in i_cols: ikw["quantity"] = req_qty
                        if "unit_price" in i_cols: ikw["unit_price"] = rate
                        if "subtotal" in i_cols: ikw["subtotal"] = line_total
                        db.session.add(ItemModel(**ikw))
                sp.commit()
            except Exception:
                sp.rollback()


        # Auto-post to Customer Khata if Credit / Khata sale
        if "credit" in payment_method.lower() or "khata" in payment_method.lower():
            try:
                from app.routes.khata import record_ledger_entry
                cid = int(client_id) if client_id else 0
                if cid > 0:
                    record_ledger_entry(
                        party_type="CUSTOMER",
                        party_id=cid,
                        party_name=customer_name,
                        entry_type="DEBIT",
                        amount=grand_total,
                        reference=inv_no,
                        payment_mode=payment_method,
                        description=f"POS Credit Sale ({len(resolved)} items)"
                    )
            except Exception:
                pass

        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(e)})

    receipt_items = [
        {"name": p.name, "sku": getattr(p, "sku", ""), "qty": rq, "rate": rt, "total": lt}
        for p, _, rq, rt, lt in resolved
    ]
    return jsonify({
        "ok": True,
        "invoice_no": inv_no,
        "date": datetime.now().strftime("%d-%b-%Y %I:%M %p"),
        "customer": customer_name,
        "payment_method": payment_method,
        "subtotal": subtotal,
        "discount": discount,
        "grand_total": grand_total,
        "items": receipt_items
    })
