import os
from . import db, routes
from flask import Flask, send_from_directory
from flask_cors import CORS


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    # SECRET_KEY signs the login tokens. Set it in the environment when the app is public.
    app.config.from_mapping(
        SECRET_KEY=os.environ.get('SECRET_KEY', 'dev'),
    )

    # In production Flask serves the built frontend itself, so the browser never makes a
    # cross-origin request. CORS only matters for extra origins listed in CORS_ORIGINS.
    origins = os.environ.get('CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173')
    CORS(app,
         origins=[o.strip() for o in origins.split(',') if o.strip()],
         methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
         allow_headers=["Content-Type", "Authorization"],
         supports_credentials=True
    )
    
    db.init_app(app)
    app.register_blueprint(routes.bp)

    # Serve static files from the 'static' folder
    @app.route('/assets/<path:filename>')
    def serve_assets(filename):
        return send_from_directory(os.path.join(app.root_path, 'static', 'assets'), filename)

    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def serve_react(path):
        if path and os.path.exists(os.path.join(app.root_path, 'static', path)):
            return send_from_directory(os.path.join(app.root_path, 'static'), path)
        return send_from_directory(os.path.join(app.root_path, 'static'), 'index.html')

    return app