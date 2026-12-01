import os, time
from flask import Blueprint, render_template, request, redirect, flash, session
from werkzeug.utils import secure_filename
from app.branding import get_brand, save_brand, DEFAULT_BRAND

whitelabel_bp = Blueprint("whitelabel", __name__)

@whitelabel_bp.route("/white-label", methods=["GET", "POST"])
def white_label_settings():
    if session.get("role") == "Sub-Admin":
        flash("Sub-Admin Access Restricted: Contact Administrator.", "warning")
        return redirect("/")
    if request.method == "POST":
        if request.form.get("reset_defaults") == "1":
            save_brand(DEFAULT_BRAND)
            flash("White-Label settings reset to default standard terms.", "info")
            return redirect("/white-label")

        payload = {k: request.form.get(k, "") for k in DEFAULT_BRAND.keys() if k != "custom_logo_url"}
        if request.form.get("clear_custom_logo") == "1":
            payload["custom_logo_url"] = ""

        logo_file = request.files.get("custom_logo")
        if logo_file and logo_file.filename:
            fn = secure_filename(logo_file.filename)
            ext = os.path.splitext(fn)[1].lower()
            if ext in [".png", ".jpg", ".jpeg", ".webp", ".svg"]:
                os.makedirs("app/static/uploads", exist_ok=True)
                saved_name = f"brand_logo_{int(time.time())}{ext}"
                logo_file.save(os.path.join("app/static/uploads", saved_name))
                payload["custom_logo_url"] = f"/static/uploads/{saved_name}"

        save_brand(payload)
        flash("All Trade Terminology, Logo & 3D White-Label Settings updated live across the entire WMS!", "success")
        return redirect("/white-label")
    return render_template("white_label.html", brand=get_brand())
