import psycopg
import os
import click
from flask import current_app, g
import csv
from flask.cli import with_appcontext
import requests
import time

# Docker Compose and the hosting provider pass the connection string in DATABASE_URL.
# The default is the local development database from the README.
pg_uri = os.environ.get("DATABASE_URL", "postgresql://dis_project:dis_project@localhost:5432/imdb_copy")

def get_db():
    if 'db' not in g:
        g.db = psycopg.connect(pg_uri)
    return g.db

def get_poster_url(poster_path):
    if poster_path:
        return f"https://image.tmdb.org/t/p/w500{poster_path}"
    return "/static/no-poster.png"

def load_movies_csv():
    db = get_db()
    with open(os.path.join(os.path.dirname(__file__), '..', 'data', 'Movies_Table.csv'), newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        with db.cursor() as cur:
            for row in reader:
                # tmdb_id and poster_path come from scripts/fetch_tmdb.py; older CSVs lack them
                cur.execute(
                    "INSERT INTO movie (title, year, director, genre, run_time, IMDB_rating, num_votes, poster_url, tmdb_id, poster_path) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (row['title'], row['year'], row['director'], row['genre'], row['run_time'], row['IMDB_rating'], row['num_votes'], row['poster_url'],
                     row.get('tmdb_id') or None, row.get('poster_path') or None)
                )
        db.commit()
def load_actors_csv():
    db = get_db()
    with open(os.path.join(os.path.dirname(__file__), '..', 'data', 'Actors_Table.csv'), newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        with db.cursor() as cur:
            for row in reader:
                cur.execute(
                    "INSERT INTO actors (actor_name) VALUES (%s)",
                    (row['actor_name'],)
                )
        db.commit()

def load_stars_in_csv():
    db = get_db()
    with open(os.path.join(os.path.dirname(__file__), '..', 'data', 'Stars_In_Table.csv'), newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        with db.cursor() as cur:
            for row in reader:
                cur.execute(
                    "INSERT INTO stars_in (actor_id, movie_id) VALUES (%s, %s)",
                    (row['actor_id'], row['movie_id'])
                )
        db.commit()

@click.command('link-tmdb')
@click.argument('api_key', envvar='TMDB_API_KEY')
@click.option('--batch-size', default=100, help='Number of movies to process.')
@with_appcontext
def link_tmdb_command(api_key, batch_size):
    """Find and link TMDB IDs for existing movies."""
    
    db = get_db()
    base_url = "https://api.themoviedb.org/3"
    linked_count = 0
    not_found_count = 0
    
    click.echo(f"--- Linking Movies to TMDB (batch: {batch_size}) ---")
    
    with db.cursor() as cur:
        # Get movies without tmdb_id
        cur.execute("""
            SELECT movie_id, title, year 
            FROM movie 
            WHERE tmdb_id IS NULL
            LIMIT %s
        """, (batch_size,))
        
        movies = cur.fetchall()
    
    click.echo(f"Found {len(movies)} movies to link")
    
    for movie_id, title, year in movies:
        try:
            # Search TMDB for the movie
            search_url = f"{base_url}/search/movie"
            params = {
                'api_key': api_key,
                'query': title,
                'year': year
            }
            search_resp = requests.get(search_url, params=params)
            
            if search_resp.status_code != 200:
                click.echo(f"  ⚠ Search failed for '{title}' ({year})")
                continue
            
            results = search_resp.json().get('results', [])
            
            if not results:
                click.echo(f"  ✗ Not found: '{title}' ({year})")
                not_found_count += 1
                continue
            
            # --- IMPROVEMENT: Sort by popularity ---
            # This ensures we pick the 'real' movie instead of a documentary
            results.sort(key=lambda x: x.get('popularity', 0), reverse=True)
            
            # Get the best match (highest popularity)
            best_match = results[0]
            tmdb_id = best_match['id']
            poster_path = best_match.get('poster_path')
            rating = best_match.get('vote_average', 0.0)
            votes = best_match.get('vote_count', 0)
            
            # Update the movie with TMDB data
            with db.cursor() as cur:
                cur.execute("""
                    UPDATE movie 
                    SET tmdb_id = %s,
                        poster_path = %s,
                        imdb_rating = %s,
                        num_votes = %s,
                        last_synced = NOW()
                    WHERE movie_id = %s
                """, (tmdb_id, poster_path, rating, votes, movie_id))
            
            db.commit()
            linked_count += 1
            click.echo(f"  ✓ Linked '{title}' → TMDB:{tmdb_id} (Pop: {best_match.get('popularity', 0):.1f})")
            
            time.sleep(0.25)  # Be nice to the API
            
        except Exception as e:
            db.rollback() # Critical fix for transaction blocks
            click.echo(f"  ✗ Error with '{title}': {e}")
            continue
    
    click.echo(click.style(f"\nDone! Linked: {linked_count}, Not found: {not_found_count}", fg='green'))

@click.command('update-movies')
@click.argument('api_key', envvar='TMDB_API_KEY')
@click.option('--batch-size', default=100, help='Number of movies to update per run.')
@click.option('--days-old', default=30, help='Update movies not synced in X days.')
@with_appcontext
def update_movies_command(api_key, batch_size, days_old):
    """Refresh existing movies with latest TMDB data."""
    
    db = get_db()
    base_url = "https://api.themoviedb.org/3"
    updated_count = 0
    error_count = 0

    click.echo(f"--- Updating Movies (batch: {batch_size}, older than {days_old} days) ---")

    with db.cursor() as cur:
        # Get movies that need updating
        cur.execute("""
        SELECT movie_id, tmdb_id, title, year
        FROM movie 
        WHERE tmdb_id IS NOT NULL
        AND (last_synced IS NULL OR last_synced < NOW() - INTERVAL '%s days')
        LIMIT %s
    """, (days_old, batch_size))
        
        movies_to_update = cur.fetchall()
    
    click.echo(f"Found {len(movies_to_update)} movies to update")
    
    for movie_id, tmdb_id, title, year in movies_to_update:
        try:
            # Get fresh data from TMDB
            detail_url = f"{base_url}/movie/{tmdb_id}?api_key={api_key}&append_to_response=credits"
            detail_resp = requests.get(detail_url)
            
            if detail_resp.status_code == 404:
                click.echo(f"  ⚠ Movie removed from TMDB: '{title}' (ID: {tmdb_id})")
                error_count += 1
                continue
            
            if detail_resp.status_code != 200:
                click.echo(f"  ⚠ API error for '{title}': {detail_resp.status_code}")
                error_count += 1
                continue
            
            details = detail_resp.json()
            
            # Extract updated data
            new_rating = details.get('vote_average', 0.0)
            new_votes = details.get('vote_count', 0)
            new_poster_path = details.get('poster_path')  # Can be None
            new_runtime = details.get('runtime', 0) or 0
            
            # Update database
            with db.cursor() as cur:
                cur.execute("""
                    UPDATE movie 
                    SET imdb_rating = %s,
                        num_votes = %s,
                        poster_path = %s,
                        run_time = %s,
                        last_synced = NOW()
                    WHERE movie_id = %s
                """, (new_rating, new_votes, new_poster_path, new_runtime, movie_id))
            
            db.commit()
            updated_count += 1
            click.echo(f"  ✓ Updated '{title}' - Rating: {new_rating}")
            
            time.sleep(0.25)
            
        except Exception as e:
            click.echo(f"  ✗ Error updating '{title}': {e}")
            error_count += 1
            db.rollback()
    
    click.echo(click.style(f"\nDone! Updated: {updated_count}, Errors: {error_count}", fg='green'))


@click.command('verify-posters')
@click.argument('api_key', envvar='TMDB_API_KEY') # Now takes API key to allow fetching new data
@click.option('--fix', is_flag=True, help='Automatically fetch new URLs for broken posters.')
@with_appcontext
def verify_posters_command(api_key, fix):
    """Check poster URLs. If broken, fetch a new one from TMDB."""
    
    db = get_db()
    broken_count = 0
    fixed_count = 0
    checked_count = 0
    
    click.echo("--- Verifying & Repairing Poster URLs ---")
    
    with db.cursor() as cur:
        # We need tmdb_id to look up the movie again if the poster is broken
        cur.execute("""
            SELECT movie_id, title, poster_path, tmdb_id 
            FROM movie 
            WHERE tmdb_id IS NOT NULL
        """)
        movies = cur.fetchall()
    
    click.echo(f"Checking {len(movies)} movies...")
    
    for movie_id, title, poster_path, tmdb_id in movies:
        checked_count += 1
        
        # If no path at all, consider it "broken" if --fix is on
        is_broken = False
        if not poster_path:
            is_broken = True
        else:
            full_url = f"https://image.tmdb.org/t/p/w500{poster_path}"
            try:
                # HEAD request is fast because it doesn't download the image
                resp = requests.head(full_url, timeout=5)
                if resp.status_code != 200:
                    is_broken = True
            except:
                is_broken = True

        if is_broken:
            click.echo(f"  ✗ Broken/Missing: '{title}'")
            broken_count += 1
            
            if fix:
                try:
                    # Attempt to fetch fresh data from TMDB
                    api_url = f"https://api.themoviedb.org/3/movie/{tmdb_id}?api_key={api_key}"
                    new_data = requests.get(api_url).json()
                    new_path = new_data.get('poster_path')
                    
                    with db.cursor() as cur:
                        if new_path:
                            cur.execute("UPDATE movie SET poster_path = %s, last_synced = NOW() WHERE movie_id = %s", (new_path, movie_id))
                            click.echo(f"    → Found new poster: {new_path}")
                            fixed_count += 1
                        else:
                            cur.execute("UPDATE movie SET poster_path = NULL WHERE movie_id = %s", (movie_id,))
                            click.echo(f"    → No poster found on TMDB. Set to NULL.")
                    
                    db.commit()
                except Exception as e:
                    click.echo(f"    → Failed to repair: {e}")
                    db.rollback()

        if checked_count % 50 == 0:
            click.echo(f"  ... processed {checked_count}/{len(movies)}")
            time.sleep(0.5) # Avoid hitting API rate limits
    
    click.echo(click.style(f"\nDone! Checked: {checked_count}, Broken: {broken_count}, Repaired: {fixed_count}", fg='cyan'))



def close_db(e=None):
    db = g.pop('db', None)

    if db is not None:
        db.close()

def init_db():
    db = get_db()
    with current_app.open_resource('schema.sql') as f:
        with db.cursor() as cur:
            cur.execute(f.read().decode('utf8'))
        db.commit()
    load_movies_csv()
    load_actors_csv()
    load_stars_in_csv()

def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(update_movies_command)
    app.cli.add_command(verify_posters_command)
    app.cli.add_command(link_tmdb_command)

@click.command('init-db')
@click.option('--if-empty', is_flag=True,
              help='Do nothing if the tables already exist (used when the container starts).')
@with_appcontext
def init_db_command(if_empty):
    """Clear the existing data and create new tables."""
    if if_empty:
        with get_db().cursor() as cur:
            cur.execute("SELECT to_regclass('public.movie')")
            if cur.fetchone()[0] is not None:
                click.echo('Database already set up, keeping the existing data.')
                return
    init_db()
    click.echo('Initialized the database.')
