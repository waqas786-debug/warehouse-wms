from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models.auth import User, Role
from app.models.outbound import Client

users_bp = Blueprint("users", __name__)

def get_or_create_role(role_name, desc=""):
    r = Role.query.filter_by(name=role_name).first()
    if not r:
        kwargs = {"name": role_name}
        if hasattr(Role, "description"):
            kwargs["description"] = desc or f"{role_name} access role"
        r = Role(**kwargs)
        db.session.add(r)
        db.session.commit()
    return r

def build_user(username, password, role_obj, full_name="", email=""):
    u = User(username=username)
    if hasattr(u, "role_id"):
        u.role_id = role_obj.id
    elif hasattr(u, "role"):
        u.role = role_obj
    if hasattr(u, "full_name") and full_name:
        u.full_name = full_name
    if hasattr(u, "email") and email:
        u.email = email
    if hasattr(u, "is_active"):
        u.is_active = True
    if hasattr(u, "set_password"):
        u.set_password(password)
    elif hasattr(u, "password_hash"):
        u.password_hash = generate_password_hash(password)
    elif hasattr(u, "password"):
        u.password = generate_password_hash(password)
    return u

@users_bp.route("/register", methods=["GET", "POST"])
def client_register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        company_name = request.form.get("company_name", "").strip() or full_name
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip() or "0300-0000000"
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if not username or not password or not full_name:
            flash("Full Name, Username, and Password are required.", "danger")
            return render_template("auth/register.html")

        if User.query.filter_by(username=username).first():
            flash("Username already taken. Please choose another.", "warning")
            return render_template("auth/register.html")

        client_role = get_or_create_role("Client", "External B2B Client Portal access")
        new_user = build_user(username, password, client_role, full_name=full_name, email=email)
        db.session.add(new_user)

        existing_client = Client.query.filter_by(email=email).first() if email else None
        if not existing_client:
            db.session.add(Client(
                client_name=full_name,
                company_name=company_name,
                email=email or f"{username}@client.local",
                phone=phone,
                billing_address="Pakistan"
            ))
        db.session.commit()
        flash("Client account created successfully! Please sign in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")

@users_bp.route("/users", methods=["GET", "POST"])
def manage_users():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if session.get("role") != "Administrator":
        flash("Access Denied: Only Administrator can manage users and roles.", "danger")
        return redirect(url_for("inventory.dashboard") if hasattr(db, "Model") else "/")

    get_or_create_role("Administrator", "Full system & settings access")
    get_or_create_role("Sub-Admin", "Operational access without stock adjustment or system settings")
    get_or_create_role("Client", "Client portal read & order access")

    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "delete":
            uid = request.form.get("user_id")
            target = User.query.get(uid)
            if target and target.username != "admin" and target.id != session.get("user_id"):
                db.session.delete(target)
                db.session.commit()
                flash(f"User '{target.username}' removed.", "info")
            return redirect(url_for("users.manage_users"))

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        role_choice = request.form.get("role", "Sub-Admin")

        if not username or not password:
            flash("Username and Password are required.", "danger")
            return redirect(url_for("users.manage_users"))

        if User.query.filter_by(username=username).first():
            flash("Username already exists!", "warning")
            return redirect(url_for("users.manage_users"))

        role_obj = get_or_create_role(role_choice)
        new_user = build_user(username, password, role_obj, full_name=full_name, email=email)
        db.session.add(new_user)

        if role_choice == "Client":
            db.session.add(Client(
                client_name=full_name or username,
                company_name=full_name or username,
                email=email or f"{username}@client.local",
                phone="0300-0000000",
                billing_address="Pakistan"
            ))

        db.session.commit()
        flash(f"{role_choice} account '{username}' registered successfully!", "success")
        return redirect(url_for("users.manage_users"))

    all_users = User.query.order_by(User.id.desc()).all()
    return render_template("auth/users_manage.html", users=all_users)
