import app.models as models
from app.extensions import db

QTY_COLS = ("quantity_on_hand", "stock_quantity", "quantity", "stock", "available_qty", "current_stock", "qty")
REL_NAMES = ("inventories", "inventory", "stocks", "stock_items", "inventory_items", "balances")

def get_live_stock(prod):
    """Return (total_live_qty, backing_targets_list) from the true inventory records."""
    # Check relationship on Product first
    for rel in REL_NAMES:
        if hasattr(prod, rel):
            obj = getattr(prod, rel)
            if obj is not None:
                rows = obj if isinstance(obj, (list, tuple)) else [obj]
                targets = []
                total = 0
                for r in rows:
                    for qcol in QTY_COLS:
                        if hasattr(r, qcol):
                            v = int(getattr(r, qcol) or 0)
                            total += v
                            targets.append((r, qcol))
                            break
                if targets:
                    return total, targets

    # Check separate Inventory/Stock tables by product_id
    for mname in dir(models):
        cls = getattr(models, mname)
        if hasattr(cls, "__table__") and cls is not models.Product:
            cols = {c.name for c in cls.__table__.columns}
            if "product_id" in cols:
                for qcol in QTY_COLS:
                    if qcol in cols:
                        rows = cls.query.filter_by(product_id=prod.id).all()
                        total = sum(int(getattr(r, qcol) or 0) for r in rows)
                        targets = [(r, qcol) for r in rows]
                        if targets:
                            return total, targets

    # Fallback to direct column on Product
    for qcol in QTY_COLS:
        if hasattr(prod, qcol):
            val = getattr(prod, qcol)
            if val is not None:
                return int(val), [(prod, qcol)]

    return 0, []

def sync_product_cached_fields():
    """Keep any direct quantity column on Product synced with total Inventory table rows."""
    products = models.Product.query.all()
    report = []
    for p in products:
        live_qty, targets = get_live_stock(p)
        for qcol in QTY_COLS:
            if hasattr(p, qcol):
                # Only update if targets came from a child Inventory table
                if targets and targets[0][0] is not p:
                    setattr(p, qcol, live_qty)
        report.append((getattr(p, "sku", p.id), getattr(p, "name", ""), live_qty))
    db.session.commit()
    return report
