# IMDB-Copy

A movie database web app inspired by IMDb. Users can browse and search the 2,000 most-voted movies on TMDB,
see the cast, rate movies, keep a watchlist and save favourite actors.

- **Frontend:** React 19, Vite, Material UI
- **Backend:** Flask REST API with JWT login, served by gunicorn
- **Database:** PostgreSQL (psycopg 3), filled from the CSV files in `data/`
- **Movie data:** fetched from the TMDB API by `scripts/fetch_tmdb.py` and stored as CSV in `data/`
- **Deployment:** one Docker image (the React build is served by Flask), with nginx in front in Docker Compose

## Run it with Docker (recommended)

You need Docker Desktop (or Docker Engine with the Compose plugin).

```
cp .env.example .env      # then set POSTGRES_PASSWORD and SECRET_KEY in .env
docker compose up --build
```

Open http://localhost. The first start creates the tables and loads the movies. Later starts keep the
existing data. To start again from scratch: `docker compose down -v`.

## Run it for development

Backend (needs a local PostgreSQL with a database `imdb_copy` and a user `dis_project` / `dis_project`,
or set `DATABASE_URL`):

```
python -m venv venv
venv/bin/pip install -r flaskr/requirements.txt      # Windows: venv\Scripts\pip
flask --app flaskr init-db
flask --app flaskr run --debug --port 5001
```

Frontend, in a second terminal (Vite forwards `/api` to port 5001):

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Configuration

| Variable | Used for | Default |
|----------|----------|---------|
| `DATABASE_URL` | PostgreSQL connection string | the local development database |
| `SECRET_KEY` | signing login tokens; set a long random value when the app is public | `dev` |
| `CORS_ORIGINS` | extra origins allowed to call the API (comma-separated) | the Vite dev server |
| `PORT` | port gunicorn listens on inside the container | `8000` |
| `TMDB_API_KEY` | the TMDB commands below | none |

## Movie data from TMDB

The CSV files in `data/` hold the 2,000 most-voted movies on TMDB (director, genres, runtime, rating,
votes, top-billed cast and poster), so the running app needs no API key. To fetch them again, put a free
TMDB API key in `TMDB_API_KEY` (or in `.env`) and run:

```
python scripts/fetch_tmdb.py --count 2000
```

The app can also update an existing database in place:

```
flask --app flaskr link-tmdb --batch-size 100     # find the TMDB id and poster for each movie
flask --app flaskr update-movies                  # refresh ratings, votes, runtime and posters
flask --app flaskr verify-posters --fix           # replace broken poster links
```

In Docker: `docker compose exec app flask link-tmdb`.

## Hosting

The `Dockerfile` builds a single image that runs anywhere that runs containers. It reads `DATABASE_URL`,
`SECRET_KEY` and `PORT` from the environment, so it works on a container host with a managed PostgreSQL
database, or on a small Linux server with `docker compose up -d` (nginx on port 80).

Movie data and posters come from [TMDB](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.
