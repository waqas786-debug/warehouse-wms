from flask import Blueprint, render_template, redirect, url_for, flash, session
from werkzeug.security import check_password_hash
from app.models.auth import User
from app.forms.auth_forms import LoginForm

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        user_role = (session.get('role') or '').lower()
        if user_role == 'client':
            return redirect(url_for('portal.dashboard'))
        return redirect(url_for('inventory.dashboard'))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter(
            (User.username == form.username.data) | (User.email == form.username.data)
        ).first()

        if user and check_password_hash(user.password_hash, form.password.data):
            if not user.is_active:
                flash('Account is deactivated. Contact admin.', 'danger')
                return render_template('auth/login.html', form=form)

            session['user_id'] = user.id
            session['username'] = user.username
            role_name = user.role.name if user.role else 'Client'
            session['role'] = role_name

            flash(f'Welcome back, {user.username}!', 'success')

            if role_name.lower() == 'client':
                return redirect(url_for('portal.dashboard'))
            else:
                return redirect(url_for('inventory.dashboard'))

        flash('Invalid username or password.', 'danger')

    return render_template('auth/login.html', form=form)

@auth_bp.route('/logout')
def logout():
    session.pop('user_id', None)
    session.pop('username', None)
    session.pop('role', None)
    flash('Logged out successfully.', 'info')
    return redirect(url_for('auth.login'))

@auth_bp.route('/register', methods=['POST'])
def register():
    from flask import request, flash, redirect, url_for, session
    from werkzeug.security import generate_password_hash
    from app.extensions import db
    from app.models import User, Role, Client

    full_name = request.form.get('full_name', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '').strip()

    if not username or not password:
        flash('Username and password are required.', 'danger')
        return redirect(url_for('auth.login', tab='register'))

    if User.query.filter_by(username=username).first():
        flash('Username already registered. Please Login.', 'warning')
        return redirect(url_for('auth.login'))

    user_email = email or f"{username}@client.local"
    if User.query.filter_by(email=user_email).first():
        flash('Email already registered. Please use another email or Login.', 'warning')
        return redirect(url_for('auth.login', tab='register'))

    client_role = Role.query.filter(Role.name.ilike('%client%')).first() or Role.query.order_by(Role.id.desc()).first()
    role_id = client_role.id if client_role else 1

    user = User(
        role_id=role_id,
        username=username,
        email=user_email,
        password_hash=generate_password_hash(password),
        is_active=True
    )
    if hasattr(user, 'set_password'):
        user.set_password(password)

    db.session.add(user)
    db.session.flush()

    dealer_name = full_name or username
    existing_client = Client.query.filter_by(email=user_email).first()
    if not existing_client:
        new_client = Client(
            client_name=dealer_name,
            company_name=dealer_name,
            email=user_email,
            phone='0300-0000000',
            billing_address='Lahore, Pakistan'
        )
        db.session.add(new_client)

    db.session.commit()

    session['user_id'] = user.id
    session['username'] = user.username
    session['role'] = client_role.name if client_role else 'Client'
    session['role_name'] = client_role.name if client_role else 'Client'

    flash(f'Account created! Welcome, {dealer_name}.', 'success')
    return redirect(url_for('portal.dashboard'))
