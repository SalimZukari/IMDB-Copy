#!/bin/sh
set -e

# Wait until the database accepts connections, then create and fill the tables.
# --if-empty keeps users, ratings and watchlists when the container restarts.
tries=0
until flask init-db --if-empty; do
  tries=$((tries + 1))
  if [ "$tries" -ge 30 ]; then
    echo "Could not set up the database, giving up."
    exit 1
  fi
  echo "Database not ready yet, retrying in 2 seconds..."
  sleep 2
done

# Hosting platforms such as Render pass the port in $PORT
exec gunicorn --workers 2 --bind "0.0.0.0:${PORT:-8000}" --access-logfile - "flaskr:create_app()"
