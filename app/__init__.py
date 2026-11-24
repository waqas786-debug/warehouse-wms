from flask import Flask, redirect, url_for
from app.extensions import db, migrate, csrf
from config import DevelopmentConfig

def create_app(config_class=DevelopmentConfig):
    flask_app = Flask(__name__)
    flask_app.config.from_object(config_class)

    db.init_app(flask_app)
    migrate.init_app(flask_app, db)
    csrf.init_app(flask_app)

    import app.models

    from app.routes.auth import auth_bp
    from app.routes.inventory import inventory_bp
    from app.routes.inbound import inbound_bp
    from app.routes.outbound import outbound_bp
    from app.routes.fleet import fleet_bp
    from app.routes.portal import portal_bp

    from app.routes.warehouse_3d import warehouse_3d_bp
    from app.routes.ai_assistant import ai_bp
    from app.routes.pos import pos_bp
    from app.routes.khata import khata_bp
    flask_app.register_blueprint(khata_bp)
    try:
        from app.extensions import csrf as _khata_csrf
        _khata_csrf.exempt(khata_bp)
    except Exception:
        pass
    flask_app.register_blueprint(pos_bp)
    try:
        from app.extensions import csrf as _pos_csrf
        _pos_csrf.exempt(pos_bp)
    except Exception:
        pass
    flask_app.register_blueprint(ai_bp)
    from app.extensions import csrf as _csrf
    _csrf.exempt(ai_bp)
    flask_app.register_blueprint(warehouse_3d_bp)
    flask_app.register_blueprint(auth_bp, url_prefix='/auth')
    flask_app.register_blueprint(inventory_bp, url_prefix='/inventory')
    flask_app.register_blueprint(inbound_bp, url_prefix='/inbound')
    flask_app.register_blueprint(outbound_bp, url_prefix='/outbound')
    flask_app.register_blueprint(fleet_bp, url_prefix='/fleet')
    flask_app.register_blueprint(portal_bp, url_prefix='/portal')
    from app.routes.enterprise import enterprise_bp
    flask_app.register_blueprint(enterprise_bp)

    @flask_app.route('/')
    def root():
        return redirect(url_for('inventory.dashboard'))

    
    @flask_app.context_processor
    def inject_brand():
        from app.branding import get_brand
        return {'brand': get_brand()}

    
    @flask_app.after_request
    def mologix_live_sync(response):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    return flask_app
