"""Build the movie data in data/ from TMDB.

Fetches the 2,000 most-voted movies with director, genres, runtime, rating, vote count,
the top-billed cast and the TMDB poster, and writes the three CSV files that
`flask init-db` loads:

    data/Movies_Table.csv   data/Actors_Table.csv   data/Stars_In_Table.csv

Run it once and commit the CSVs; the deployed app then needs no TMDB key.

    python scripts/fetch_tmdb.py --count 2000

The key is read from TMDB_API_KEY in the environment or in the .env file
(a v3 API key or a v4 read access token both work).
"""
import argparse
import csv
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w500"
CAST_PER_MOVIE = 5


def api_key():
    key = os.environ.get("TMDB_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf8").splitlines():
            if line.strip().startswith("TMDB_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"')
    if not key:
        sys.exit("Set TMDB_API_KEY in the environment or in .env first.")
    return key


def make_session(key):
    s = requests.Session()
    if len(key) > 40:          # v4 read access token
        s.headers["Authorization"] = f"Bearer {key}"
    else:                      # v3 API key
        s.params = {"api_key": key}
    return s


def get(s, path, **params):
    for attempt in range(6):
        try:
            r = s.get(f"{API}{path}", params=params, timeout=20)
        except requests.exceptions.ConnectionError:   # dropped connection: back off and retry
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429:                      # rate limited: wait and retry
            time.sleep(int(r.headers.get("Retry-After", 2)))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"TMDB request failed after retries: {path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--count", type=int, default=2000, help="number of movies (default 2000)")
    args = ap.parse_args()
    s = make_session(api_key())

    # 1) The ids of the most-voted movies that have a poster
    ids, page = [], 1
    while len(ids) < args.count:
        # The most-voted movies first: the films most people know
        res = get(s, "/discover/movie", page=page, language="en-US", sort_by="vote_count.desc",
                  include_adult="false")
        ids += [m["id"] for m in res["results"] if m.get("poster_path") and m["id"] not in ids]
        if page >= res.get("total_pages", page):
            break
        page += 1
    ids = ids[:args.count]
    print(f"Found {len(ids)} movies, fetching details...")

    # 2) Details and cast for each movie
    movies, actors, stars = [], {}, []
    for i, tmdb_id in enumerate(ids, 1):
        d = get(s, f"/movie/{tmdb_id}", append_to_response="credits", language="en-US")
        year = (d.get("release_date") or "")[:4]
        directors = [c["name"] for c in d["credits"]["crew"] if c.get("job") == "Director"]
        if not (year and directors and d.get("poster_path")):
            continue
        movies.append({
            "tmdb_id": tmdb_id,
            "title": d["title"],
            "year": int(year),
            "director": ", ".join(directors[:2]),
            "genre": ", ".join(g["name"] for g in d.get("genres", [])) or "Unknown",
            "run_time": d.get("runtime") or 0,
            "IMDB_rating": round(d.get("vote_average") or 0, 1),
            "num_votes": d.get("vote_count") or 0,
            "poster_path": d["poster_path"],
            "poster_url": IMG + d["poster_path"],
        })
        movie_id = len(movies)            # matches the identity column when loaded in order
        cast = sorted(d["credits"]["cast"], key=lambda c: c.get("order", 999))[:CAST_PER_MOVIE]
        for actor_id in dict.fromkeys(actors.setdefault(c["id"], (len(actors) + 1, c["name"]))[0] for c in cast):
            stars.append((actor_id, movie_id))
        if i % 100 == 0:
            print(f"  {i}/{len(ids)}")
        time.sleep(0.05)

    # 3) Write the CSV files
    cols = ["tmdb_id", "title", "year", "director", "genre", "run_time", "IMDB_rating", "num_votes",
            "poster_url", "poster_path"]
    with open(DATA / "Movies_Table.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(movies)
    with open(DATA / "Actors_Table.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["actor_name"])
        w.writerows([name] for _, name in sorted(actors.values()))
    with open(DATA / "Stars_In_Table.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["actor_id", "movie_id"])
        w.writerows(stars)
    print(f"Wrote {len(movies)} movies, {len(actors)} actors and {len(stars)} cast links to {DATA}")


if __name__ == "__main__":
    main()
