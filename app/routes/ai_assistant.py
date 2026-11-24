import os
from pathlib import Path
from dotenv import load_dotenv
from flask import Blueprint, request, jsonify, session
from langchain_core.messages import HumanMessage
from app.models import User, Client
from app.ai_agent import build_wms_agent

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

ai_bp = Blueprint("ai_assistant", __name__)

FALLBACK_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]

@ai_bp.route("/ai/chat", methods=["POST"])
def ai_chat():
    load_dotenv(BASE_DIR / ".env", override=True)
    if "user_id" not in session:
        return jsonify({"reply": "Session expired. Please refresh and login again."})

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or "APNI_GEMINI" in api_key:
        return jsonify({"reply": "GEMINI_API_KEY missing in .env file."})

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

    last_err = None
    for m in FALLBACK_MODELS:
        try:
            agent = build_wms_agent(user_role=role, client_id=client_id, model_name=m)
            result = agent.invoke({"messages": [HumanMessage(content=msg)]})
            reply_text = result["messages"][-1].content
            if isinstance(reply_text, list):
                reply_text = " ".join(p.get("text", "") for p in reply_text if isinstance(p, dict))
            return jsonify({"reply": reply_text or "No response generated."})
        except Exception as e:
            last_err = e
            err_str = str(e)
            if "503" in err_str or "404" in err_str or "UNAVAILABLE" in err_str or "NOT_FOUND" in err_str:
                continue
            return jsonify({"reply": f"AI Error: {type(e).__name__}: {err_str}"})

    return jsonify({"reply": f"All Gemini models are busy right now. Please try again in a few seconds. ({last_err})"})
