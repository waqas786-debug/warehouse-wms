import os
from pathlib import Path
from dotenv import load_dotenv
from flask import Blueprint, request, jsonify, session
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from app.models import User, Client, Product, CustomerOrder
from app.inventory_sync import get_live_stock

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

ai_bp = Blueprint("ai_assistant", __name__)

ACTIVE_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemma-3-27b-it",
    "gemma-3-12b-it",
]

_LLM_CACHE = {}

def _get_llm(model_name: str, api_key: str):
    key = (model_name, api_key)
    if key not in _LLM_CACHE:
        _LLM_CACHE[key] = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=0.2,
            max_output_tokens=240,
            max_retries=0,
            timeout=8,
        )
    return _LLM_CACHE[key]

def _collect_data(role: str, client_id: int | None):
    products = Product.query.order_by(Product.id.asc()).all()
    stock_lines, low_lines = [], []
    total_units = 0
    for p in products:
        qty, _ = get_live_stock(p)
        total_units += qty
        unit = getattr(p, "unit", "Units")
        price = getattr(p, "unit_price", getattr(p, "selling_price", 0))
        reorder = int(getattr(p, "reorder_level", 15) or 15)
        stock_lines.append(f"- [{p.sku}] {p.name}: {qty} {unit} (Rate: Rs.{price})")
        if qty <= reorder:
            low_lines.append(f"- {p.name} ({p.sku}): {qty} {unit} left (Reorder: {reorder})")

    oq = CustomerOrder.query
    if role.lower() == "client" and client_id:
        oq = oq.filter_by(client_id=client_id)
    orders = oq.order_by(CustomerOrder.id.desc()).limit(6).all()
    order_lines = [
        f"- {getattr(o, 'order_number', f'ORD-{o.id}')}: {getattr(o, 'status', 'PENDING')} (Rs.{getattr(o, 'total_amount', 0)})"
        for o in orders
    ]
    return total_units, stock_lines, low_lines, order_lines

def _local_instant_answer(msg: str, total_units: int, stock_lines: list, low_lines: list, order_lines: list) -> str:
    """Zero-latency deterministic fallback when Google cloud has 503 spike."""
    q = msg.lower()
    if any(w in q for w in ("low", "kam", "short", "alert", "khatam", "reorder")):
        if low_lines:
            return "Low Stock Alerts:\n" + "\n".join(low_lines)
        return f"Abhi koi bhi item low stock nahi hai. Warehouse mein total {total_units:,} units maujood hain."
    if any(w in q for w in ("order", "bill", "sale", "dispatch", "status")):
        if order_lines:
            return "Recent Orders:\n" + "\n".join(order_lines)
        return "Abhi tak koi order record nahi hua."
    # Check specific SKU/product keyword match
    matched = [line for line in stock_lines if any(tok in line.lower() for tok in q.split() if len(tok) > 2)]
    if matched:
        return "Live Stock Details:\n" + "\n".join(matched)
    return f"Live Warehouse Inventory ({total_units:,} Total Units):\n" + "\n".join(stock_lines)

@ai_bp.route("/ai/chat", methods=["POST"])
def ai_chat():
    load_dotenv(BASE_DIR / ".env", override=True)
    if "user_id" not in session:
        return jsonify({"reply": "Session expired. Please login again."})

    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or "").strip()
    if not msg:
        return jsonify({"reply": "Please enter a message."})

    role = session.get("role") or session.get("role_name") or "Admin"
    client_id = None
    user = User.query.get(session["user_id"])
    if user and role.lower() == "client":
        c = Client.query.filter_by(email=user.email).first()
        if c:
            client_id = c.id

    total_units, stock_lines, low_lines, order_lines = _collect_data(role, client_id)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if api_key and "APNI_GEMINI" not in api_key:
        live_ctx = (
            f"TOTAL UNITS: {total_units}\nLIVE STOCK:\n" + ("\n".join(stock_lines) or "None") +
            "\n\nLOW STOCK:\n" + ("\n".join(low_lines) or "None (All healthy)") +
            "\n\nRECENT ORDERS:\n" + ("\n".join(order_lines) or "None")
        )
        sys_msg = SystemMessage(content=(
            f"You are MOLOGIX AI Warehouse Copilot (Role: {role}). "
            "Reply concisely in the user's language (Roman Urdu or English) using ONLY this live data:\n\n" + live_ctx
        ))
        for m in ACTIVE_MODELS:
            try:
                llm = _get_llm(m, api_key)
                res = llm.invoke([sys_msg, HumanMessage(content=msg)])
                reply = res.content
                if isinstance(reply, list):
                    reply = " ".join(p.get("text", "") for p in reply if isinstance(p, dict))
                if reply:
                    return jsonify({"reply": reply})
            except Exception:
                continue

    # Instant offline/fallback answer if all Google models have 503 traffic spikes
    return jsonify({"reply": _local_instant_answer(msg, total_units, stock_lines, low_lines, order_lines)})
