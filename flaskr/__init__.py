import os
from . import db, routes
from flask import Flask, send_from_directory
from flask_cors import CORS


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY='dev',
        DATABASE=os.path.join(app.instance_path, 'flaskr.psql'),
    )

    CORS(app, 
         origins=["http://13.60.234.109", "http://127.0.0.1:5173"],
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