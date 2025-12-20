#!/bin/bash
cd /home/ubuntu/IMDB-Copy
source flaskr/venv/bin/activate
export FLASK_APP="flaskr:create_app()"
exec flask run --host=0.0.0.0 --port=5001
