from datetime import datetime
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for
from app.extensions import db
import app.models as models

khata_bp = Blueprint("khata", __name__)

class LedgerEntry(db.Model):
    __tablename__ = "ledger_entries"
    id = db.Column(db.Integer, primary_key=True)
    party_type = db.Column(db.String(20), nullable=False)  # 'CUSTOMER' or 'SUPPLIER'
    party_id = db.Column(db.Integer, nullable=False)
    party_name = db.Column(db.String(150), nullable=False)
    entry_type = db.Column(db.String(10), nullable=False)  # 'DEBIT' (Bill/Udhaar) or 'CREDIT' (Vasooli/Payment)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    reference = db.Column(db.String(80), default="")
    payment_mode = db.Column(db.String(40), default="Cash")
    description = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def ensure_ledger_table():
    LedgerEntry.__table__.create(bind=db.engine, checkfirst=True)

def record_ledger_entry(party_type, party_id, party_name, entry_type, amount, reference="", payment_mode="Cash", description=""):
    ensure_ledger_table()
    entry = LedgerEntry(
        party_type=party_type.upper(),
        party_id=int(party_id),
        party_name=party_name,
        entry_type=entry_type.upper(),
        amount=float(amount),
        reference=reference,
        payment_mode=payment_mode,
        description=description
    )
    db.session.add(entry)
    return entry

def _get_suppliers():
    for name in ("Supplier", "Vendor"):
        if hasattr(models, name):
            return getattr(models, name).query.all()
    return []

@khata_bp.route("/khata")
def khata_dashboard():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    ensure_ledger_table()

    clients = models.Client.query.order_by(models.Client.client_name.asc()).all() if hasattr(models, "Client") else []
    suppliers = _get_suppliers()
    entries = LedgerEntry.query.order_by(LedgerEntry.id.desc()).all()

    # Build Customer Summaries
    cust_summary = []
    total_receivable = 0.0
    for c in clients:
        c_entries = [e for e in entries if e.party_type == "CUSTOMER" and e.party_id == c.id]
        debit = sum(e.amount for e in c_entries if e.entry_type == "DEBIT")
        credit = sum(e.amount for e in c_entries if e.entry_type == "CREDIT")
        bal = debit - credit
        total_receivable += bal
        cust_summary.append({
            "id": c.id,
            "name": getattr(c, "client_name", f"Client {c.id}"),
            "phone": getattr(c, "phone", getattr(c, "contact_phone", "-")),
            "debit": debit,
            "credit": credit,
            "balance": bal
        })

    # Build Supplier Summaries
    supp_summary = []
    total_payable = 0.0
    for s in suppliers:
        s_name = getattr(s, "name", getattr(s, "supplier_name", getattr(s, "company_name", f"Supplier {s.id}")))
        s_entries = [e for e in entries if e.party_type == "SUPPLIER" and e.party_id == s.id]
        credit = sum(e.amount for e in s_entries if e.entry_type == "CREDIT")  # Purchase bill
        debit = sum(e.amount for e in s_entries if e.entry_type == "DEBIT")    # Paid to supplier
        bal = credit - debit
        total_payable += bal
        supp_summary.append({
            "id": s.id,
            "name": s_name,
            "phone": getattr(s, "phone", getattr(s, "contact", "-")),
            "credit": credit,
            "debit": debit,
            "balance": bal
        })

    return render_template(
        "khata.html",
        cust_summary=cust_summary,
        supp_summary=supp_summary,
        entries=entries[:100],
        total_receivable=total_receivable,
        total_payable=total_payable
    )

@khata_bp.route("/khata/add", methods=["POST"])
def khata_add():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "Session expired"}), 401
    ensure_ledger_table()

    data = request.get_json(silent=True) or {}
    party_type = (data.get("party_type") or "CUSTOMER").upper()
    party_id = int(data.get("party_id") or 0)
    party_name = (data.get("party_name") or "").strip()
    entry_type = (data.get("entry_type") or "CREDIT").upper()
    amount = float(data.get("amount") or 0)
    payment_mode = (data.get("payment_mode") or "Cash").strip()
    reference = (data.get("reference") or "").strip()
    description = (data.get("description") or "").strip()

    if party_id <= 0 or amount <= 0:
        return jsonify({"ok": False, "error": "Please select party and enter valid amount."})

    try:
        record_ledger_entry(party_type, party_id, party_name, entry_type, amount, reference, payment_mode, description)
        db.session.commit()
        return jsonify({"ok": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(e)})
