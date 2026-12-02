from functools import wraps
from flask import Blueprint, request, jsonify, g
from .db import get_db
from .auth import generate_token, verify_token
from werkzeug.security import generate_password_hash, check_password_hash
import re

VALID_USERNAME = r'[_a-zA-Z0-9\.\-]+'

bp = Blueprint('api', __name__, url_prefix='/api')


def token_required(f):
    """Only let the request through with a valid login token, and put the user in g.user.

    User-specific routes take the user from the token, never from the request body,
    so a user can only read and change their own data."""
    @wraps(f)
    def decorated(*args, **kwargs):
        parts = request.headers.get('Authorization', '').split(" ")
        user = verify_token(parts[1]) if len(parts) == 2 and parts[0] == "Bearer" else None
        if not user:
            return jsonify({'success': False, 'error': 'Token is missing or invalid'}), 401
        g.user = user
        return f(*args, **kwargs)
    return decorated


def own_data_only(user_id):
    """403 response if the URL asks for another user's data, otherwise None."""
    if user_id != g.user:
        return jsonify({'success': False, 'error': 'You can only see your own data'}), 403
    return None


def read_rating(data):
    """The rating from the request as a number from 1 to 10, or None if it is invalid."""
    try:
        rating = float(data.get("rating"))
    except (TypeError, ValueError):
        return None
    return rating if 1 <= rating <= 10 else None

@bp.route('/movies', methods=['GET'])
def show_movies():
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT movie_id, poster_url, poster_path, title, year, director, genre, run_time, IMDB_rating, num_votes FROM movie")
        movies = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'movies': movies, 'columns': column_names})

@bp.route('/actors', methods=['GET'])
def show_actors():
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT actor_id, actor_name FROM actors")
        actors = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'actors': actors, 'columns': column_names})

@bp.route('/watchlist/<user_id>', methods=['GET'])
@token_required
def show_watchlist(user_id):
    denied = own_data_only(user_id)
    if denied:
        return denied
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT movie_id FROM watchlist WHERE user_id = %s", (user_id,))
        movie_ids = [row[0] for row in cur.fetchall()]
        if not movie_ids:
            return jsonify({'movies': [], 'columns': []})
        format_strings = ','.join(['%s'] * len(movie_ids))
        cur.execute(f"""
            SELECT movie_id, poster_url, poster_path, title, year, director, genre, run_time, IMDB_rating, num_votes
            FROM movie
            WHERE movie_id IN ({format_strings})
        """, tuple(movie_ids))
        movies = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'movies': movies, 'columns': column_names})

@bp.route('/movie/<int:movie_id>/actors', methods=['GET'])
def get_movie_actors(movie_id):
    db = get_db()
    with db.cursor() as cur:
        cur.execute("""
            SELECT a.actor_name
            FROM actors a
            JOIN stars_in si ON a.actor_id = si.actor_id
            WHERE si.movie_id = %s
        """, (movie_id,))
        actors = [row[0] for row in cur.fetchall()]
    return jsonify({'success': True, 'actors': actors})

@bp.route('/favourite_actor/<user_id>', methods=['GET'])
@token_required
def show_favourite_actor(user_id):
    denied = own_data_only(user_id)
    if denied:
        return denied
    db = get_db()
    with db.cursor() as cur:
        cur.execute("""
            SELECT a.actor_id, a.actor_name
            FROM favourite_actor fa
            JOIN actors a ON fa.actor_id = a.actor_id
            WHERE fa.user_id = %s
        """, (user_id,))
        actors = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'actors': actors, 'columns': column_names})


@bp.route('/add_rating', methods=['POST'])
@token_required
def add_rating():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    movie_id = data.get("movie_id")
    rating = read_rating(data)
    if rating is None:
        return jsonify({'success': False, 'error': 'Rating must be between 1 and 10'}), 400

    db = get_db()
    with db.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO rating (user_id, movie_id, rating) VALUES (%s, %s, %s)",
                (user_id, movie_id, rating)
            )
        except Exception:
            db.rollback()
            return jsonify({'success': False, 'error': 'You have already rated this movie'}), 400
        cur.execute(
            "SELECT IMDB_rating, num_votes FROM movie WHERE movie_id = %s",
            (movie_id,)
        )
        imdb_rating, num_votes = cur.fetchone()
        new_num_votes = num_votes + 1
        new_imdb_rating = (imdb_rating * num_votes + rating) / new_num_votes
        cur.execute(
            "UPDATE movie SET IMDB_rating = %s, num_votes = %s WHERE movie_id = %s",
            (new_imdb_rating, new_num_votes, movie_id)
        )
        db.commit()

    return jsonify({'success': True})

@bp.route('/change_rating', methods=['POST'])
@token_required
def change_rating():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    movie_id = data.get("movie_id")
    new_rating = read_rating(data)
    if new_rating is None:
        return jsonify({'success': False, 'error': 'Rating must be between 1 and 10'}), 400

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "UPDATE rating SET rating = %s WHERE user_id = %s AND movie_id = %s",
            (new_rating, user_id, movie_id)
        )
        db.commit()

    return jsonify({'success': True})

@bp.route('/delete_rating', methods=['POST'])
@token_required
def delete_rating():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    movie_id = data.get("movie_id")

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "DELETE FROM rating WHERE user_id = %s AND movie_id = %s",
            (user_id, movie_id)
        )
        cur.execute(
            "SELECT IMDB_rating, num_votes FROM movie WHERE movie_id = %s",
            (movie_id,)
        )
        imdb_rating, num_votes = cur.fetchone()
        new_num_votes = num_votes - 1 if num_votes > 1 else 0
        new_imdb_rating = (imdb_rating * num_votes) / new_num_votes if new_num_votes > 0 else 0
        cur.execute(
            "UPDATE movie SET IMDB_rating = %s, num_votes = %s WHERE movie_id = %s",
            (new_imdb_rating, new_num_votes, movie_id)
        )
        db.commit()

    return jsonify({'success': True})

@bp.route('/rated_movies/<user_id>', methods=['GET'])
@token_required
def show_rated_movies(user_id):
    denied = own_data_only(user_id)
    if denied:
        return denied
    db = get_db()
    with db.cursor() as cur:
        cur.execute("""
            SELECT m.movie_id, m.poster_url, m.poster_path, m.title, m.year, m.director, m.genre, m.run_time, 
                   m.IMDB_rating, m.num_votes, r.rating AS user_rating
            FROM rating r
            JOIN movie m ON r.movie_id = m.movie_id
            WHERE r.user_id = %s
        """, (user_id,))
        movies = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'movies': movies, 'columns': column_names})

@bp.route('/rating/<user_id>', methods=['GET'])
@token_required
def show_rating(user_id):
    denied = own_data_only(user_id)
    if denied:
        return denied
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT movie_id, rating FROM rating WHERE user_id = %s", (user_id,))
        ratings = cur.fetchall()
        column_names = [desc[0] for desc in cur.description]
    return jsonify({'ratings': ratings, 'columns': column_names})

@bp.route('/add_to_watchlist', methods=['POST'])
@token_required
def add_to_watchlist():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    movie_id = data.get("movie_id")
    if not user_id or not movie_id:
        return jsonify({'success': False, 'error': 'Missing user_id or movie_id'}), 400

    db = get_db()
    with db.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO watchlist (user_id, movie_id) VALUES (%s, %s)",
                (user_id, movie_id)
            )
            db.commit()
            return jsonify({'success': True})
        except Exception as e:
            db.rollback()
            return jsonify({'success': False, 'error': str(e)}), 400

@bp.route('/remove_from_watchlist', methods=['POST'])
@token_required
def remove_from_watchlist():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    movie_id = data.get("movie_id")

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "DELETE FROM watchlist WHERE user_id = %s AND movie_id = %s",
            (user_id, movie_id)
        )
        db.commit()

    return jsonify({'success': True})

@bp.route('/add_favourite_actor', methods=['POST'])
@token_required
def add_favourite_actor():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    actor_id = data.get("actor_id")
    if not user_id or not actor_id:
        return jsonify({'success': False, 'error': 'Missing user_id or actor_id'}), 400

    db = get_db()
    with db.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO favourite_actor (user_id, actor_id) VALUES (%s, %s)",
                (user_id, actor_id)
            )
            db.commit()
            return jsonify({'success': True})
        except Exception as e:
            db.rollback()
            return jsonify({'success': False, 'error': str(e)}), 400

@bp.route('/remove_favourite_actor', methods=['POST'])
@token_required
def remove_favourite_actor():
    data = request.get_json(silent=True) or {}
    user_id = g.user
    actor_id = data.get("actor_id")

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "DELETE FROM favourite_actor WHERE user_id = %s AND actor_id = %s",
            (user_id, actor_id)
        )
        db.commit()

    return jsonify({'success': True})

@bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    username = data.get('username') or ''
    password = data.get('password')
    if (re.fullmatch(VALID_USERNAME, username) == None):
        return jsonify({'success': False, 'error': 'Invalid username format'}), 401
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT password FROM user_profile WHERE user_id=%s", (username,))
        row = cur.fetchone()
        if row and check_password_hash(row[0], password):
            token = generate_token(username)
            return jsonify({'success': True, 'token': token})
        else:
            return jsonify({'success': False, 'error': 'Invalid username or password'}), 401

@bp.route('/register', methods=['POST'])
def register():
    data = request.get_json(silent=True) or {}
    username = data.get('username') or ''
    if (re.fullmatch(VALID_USERNAME, username) == None):
        return jsonify({'success': False, 'error': 'Invalid username format'}), 401
    password = data.get('password')
    if not username or not password:
        return jsonify({'success': False, 'error': 'Username and password required'}), 400

    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT user_id FROM user_profile WHERE user_id=%s", (username,))
        if cur.fetchone():
            return jsonify({'success': False, 'error': 'User already exists'}), 409

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        cur.execute("INSERT INTO user_profile (user_id, password) VALUES (%s, %s)", (username, hashed_password))
        db.commit()
    return jsonify({'success': True, 'message': 'User registered successfully'})


@bp.route('/protected', methods=['GET'])
@token_required
def protected_route():
    return jsonify({'success': True, 'message': 'You are authorized'})