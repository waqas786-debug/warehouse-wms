from flask import Blueprint, render_template, jsonify, session, redirect, url_for
from app.models import Product

warehouse_3d_bp = Blueprint("warehouse_3d", __name__)

@warehouse_3d_bp.route("/warehouse-3d")
def view_3d():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    return render_template("warehouse_3d.html")

@warehouse_3d_bp.route("/api/warehouse-3d")
def api_3d_data():
    products = Product.query.order_by(Product.id.asc()).all()
    items = []
    for idx, p in enumerate(products):
        qty = getattr(p, "quantity_on_hand", None)
        if qty is None:
            qty = getattr(p, "stock_quantity", None)
        if qty is None:
            qty = getattr(p, "quantity", 0)
        qty = int(qty or 0)

        reorder = int(getattr(p, "reorder_level", 15) or 15)
        sku = getattr(p, "sku", f"SKU-{p.id}")
        name = getattr(p, "name", f"Product {p.id}")
        unit = getattr(p, "unit", "Drums")
        zone = getattr(p, "location", None) or f"Rack-{chr(65 + (idx // 4))}-0{(idx % 4) + 1}"

        if qty <= 5:
            status = "CRITICAL"
        elif qty <= reorder:
            status = "LOW"
        else:
            status = "HEALTHY"

        items.append({
            "id": p.id,
            "sku": sku,
            "name": name,
            "qty": qty,
            "reorder": reorder,
            "unit": unit,
            "zone": zone,
            "status": status
        })
    return jsonify({"items": items, "total_skus": len(items)})
