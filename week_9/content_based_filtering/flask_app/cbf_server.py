"""
cbf_server.py — Content-Based Filtering inference server

Loads pre-computed sentence-transformer embeddings at startup and serves
four endpoints compatible with the Getflix Session 8 dashboard.

Usage:
    cd week_9/content_based_filtering
    pip install -r flask_app/requirements.txt
    python flask_app/cbf_server.py

Endpoints:
    GET /health
    GET /cluster?user_id=X       (stub — returns "N/A" for dashboard compat)
    GET /cluster?movie=<title>&n=5  (movie similarity search)
    GET /forecast?genre=X&steps=1 (stub — returns [0.0])
    GET /recommend?user_id=X&n=5
    GET /movies?n=12
    POST /recommend_new_user     (body: {"ratings": {movie_id: score}, "n": 5})
"""

import os

import numpy as np
import pandas as pd
from flask import Flask, jsonify, request
from rapidfuzz import fuzz as fuzz_score, process as fuzz_process
from sklearn.metrics.pairwise import cosine_similarity

app = Flask(__name__)

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR = os.path.join(BASE_DIR, "data")
ML_DIR   = os.path.join(
    BASE_DIR, "..", "..", "week_7", "getflix_challenge", "data", "ml-100k"
)

_cache = {}


# ---------------------------------------------------------------------------
# Data loaders (called once at startup)
# ---------------------------------------------------------------------------

def load_embeddings():
    emb = np.load(os.path.join(DATA_DIR, "embeddings.npy"))
    ids = np.load(os.path.join(DATA_DIR, "movie_ids.npy"))
    # Build lookup: ml movie_id → row index in emb matrix
    id_to_idx = {int(mid): i for i, mid in enumerate(ids)}
    return emb, ids, id_to_idx


def load_ratings():
    path = os.path.join(ML_DIR, "u.data")
    return pd.read_csv(
        path, sep="\t", names=["user_id", "movie_id", "rating", "timestamp"]
    )


def load_movies():
    path = os.path.join(ML_DIR, "u.item")
    cols = (
        ["movie_id", "title", "release_date", "video_release_date", "imdb_url"]
        + [f"g{i}" for i in range(19)]
    )
    return pd.read_csv(path, sep="|", names=cols, encoding="latin-1")[
        ["movie_id", "title"]
    ]


def get(key, loader):
    if key not in _cache:
        _cache[key] = loader()
    return _cache[key]


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

@app.after_request
def _cors(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------

@app.route("/health")
def health():
    return jsonify({
        "clustering":  {"model_type": "N/A", "fill_strategy": "N/A"},
        "recommender": {"algo_type": "content-based"},
        "timeseries":  {"genres": []},
    })


# ---------------------------------------------------------------------------
# /cluster
#   ?user_id=X          → stub "N/A" (keeps dashboard happy)
#   ?movie=<title>&n=5  → find movies with similar plot embeddings
# ---------------------------------------------------------------------------

@app.route("/cluster")
def cluster():
    movie_query = request.args.get("movie", "").strip()

    if movie_query:
        n = request.args.get("n", default=5, type=int)
        return _similar_movies(movie_query, n)

    user_id = request.args.get("user_id", type=int)
    if user_id is None:
        return jsonify({"error": "user_id or movie required"}), 400
    return jsonify({"user_id": user_id, "cluster": "N/A"})


def _similar_movies(query, n):
    emb, ids, id_to_idx = get("embeddings", load_embeddings)
    movies_df            = get("movies",     load_movies)

    # Fuzzy-match the query against titles we actually have embeddings for.
    # Use token_sort_ratio on lowercased titles so "star wars" → "Star Wars (1977)" = 100.
    titled       = movies_df[movies_df["movie_id"].isin(id_to_idx)].copy()
    titles_lower = titled["title"].str.lower().tolist()
    match        = fuzz_process.extractOne(
        query.lower(), titles_lower, scorer=fuzz_score.token_sort_ratio
    )
    if match is None or match[1] < 50:
        return jsonify({"error": f"no match found for '{query}'"}), 404

    matched_title = titled.iloc[match[2]]["title"]
    score         = match[1]
    matched_id    = int(titled.iloc[match[2]]["movie_id"])
    query_idx   = id_to_idx[matched_id]
    query_vec   = emb[query_idx].reshape(1, -1)

    sims = cosine_similarity(query_vec, emb)[0]
    ranked = sorted(
        [(int(ids[i]), float(sims[i])) for i in range(len(ids)) if i != query_idx],
        key=lambda x: -x[1],
    )

    results = []
    for movie_id, sim in ranked[:n]:
        row   = movies_df[movies_df["movie_id"] == movie_id]
        title = row["title"].values[0] if len(row) else f"Movie {movie_id}"
        results.append({"movie_id": movie_id, "title": title, "similarity": round(sim, 3)})

    return jsonify({"query": matched_title, "match_score": score, "similar": results})


# ---------------------------------------------------------------------------
# /forecast  (stub)
# ---------------------------------------------------------------------------

@app.route("/forecast")
def forecast():
    genre = request.args.get("genre", "Drama")
    steps = request.args.get("steps", default=1, type=int)
    return jsonify({
        "genre":    genre,
        "steps":    steps,
        "forecast": [0.0] * steps,
    })


# ---------------------------------------------------------------------------
# /recommend
# ---------------------------------------------------------------------------

@app.route("/recommend")
def recommend():
    user_id = request.args.get("user_id", type=int)
    n       = request.args.get("n", default=5, type=int)
    if user_id is None:
        return jsonify({"error": "user_id required"}), 400

    emb, ids, id_to_idx = get("embeddings", load_embeddings)
    ratings_df           = get("ratings",    load_ratings)
    movies_df            = get("movies",     load_movies)

    user_ratings = ratings_df[ratings_df["user_id"] == user_id]
    if user_ratings.empty:
        return jsonify({"error": f"user {user_id} not found"}), 404

    liked = user_ratings[user_ratings["rating"] >= 4]["movie_id"].tolist()
    liked_with_emb = [m for m in liked if m in id_to_idx]

    if not liked_with_emb:
        # Fallback: use all rated movies
        liked_with_emb = [m for m in user_ratings["movie_id"].tolist() if m in id_to_idx]

    if not liked_with_emb:
        return jsonify({"error": "no embeddings for this user's movies", "recommendations": []}), 200

    liked_vecs = emb[[id_to_idx[m] for m in liked_with_emb]]
    user_vec   = liked_vecs.mean(axis=0, keepdims=True)

    # Cosine similarity (embeddings are unit-norm → dot product = cosine sim)
    sims = cosine_similarity(user_vec, emb)[0]

    already_rated = set(user_ratings["movie_id"].tolist())
    ranked = sorted(
        [(int(ids[i]), float(sims[i])) for i in range(len(ids))
         if int(ids[i]) not in already_rated],
        key=lambda x: -x[1],
    )

    results = []
    for movie_id, score in ranked[:n]:
        row   = movies_df[movies_df["movie_id"] == movie_id]
        title = row["title"].values[0] if len(row) else f"Movie {movie_id}"
        results.append({
            "movie_id":         movie_id,
            "title":            title,
            "predicted_rating": round(score, 2),
        })

    return jsonify({"user_id": user_id, "recommendations": results})


# ---------------------------------------------------------------------------
# /movies  (most-rated, for dashboard Rate & Rec tab)
# ---------------------------------------------------------------------------

@app.route("/movies")
def movies_endpoint():
    n          = request.args.get("n", default=12, type=int)
    ratings_df = get("ratings", load_ratings)
    movies_df  = get("movies",  load_movies)
    popular = (
        ratings_df.groupby("movie_id")
        .size()
        .reset_index(name="n_ratings")
        .nlargest(n, "n_ratings")
        .merge(movies_df, on="movie_id")
    )
    return jsonify([
        {"movie_id": int(r.movie_id), "title": r.title}
        for _, r in popular.iterrows()
    ])


# ---------------------------------------------------------------------------
# /recommend_new_user  (CBF for arbitrary ratings, for dashboard Rate & Rec)
# ---------------------------------------------------------------------------

@app.route("/recommend_new_user", methods=["POST"])
def recommend_new_user():
    data    = request.get_json(silent=True) or {}
    raw     = data.get("ratings", {})
    n       = data.get("n", 5)
    new_ratings = {int(k): float(v) for k, v in raw.items() if float(v) > 0}

    if not new_ratings:
        return jsonify({"error": "at least one rating required"}), 400

    emb, ids, id_to_idx = get("embeddings", load_embeddings)
    movies_df            = get("movies",     load_movies)

    liked = [mid for mid, score in new_ratings.items() if score >= 4 and mid in id_to_idx]
    if not liked:
        liked = [mid for mid in new_ratings if mid in id_to_idx]

    if not liked:
        return jsonify({"error": "none of the rated movies have embeddings", "recommendations": []}), 200

    liked_vecs = emb[[id_to_idx[m] for m in liked]]
    user_vec   = liked_vecs.mean(axis=0, keepdims=True)
    sims       = cosine_similarity(user_vec, emb)[0]

    already = set(new_ratings.keys())
    ranked  = sorted(
        [(int(ids[i]), float(sims[i])) for i in range(len(ids))
         if int(ids[i]) not in already],
        key=lambda x: -x[1],
    )

    results = []
    for movie_id, score in ranked[:n]:
        row   = movies_df[movies_df["movie_id"] == movie_id]
        title = row["title"].values[0] if len(row) else f"Movie {movie_id}"
        results.append({
            "movie_id":         movie_id,
            "title":            title,
            "predicted_rating": round(score, 2),
        })

    return jsonify({
        "nearest_user":    None,
        "similarity":      None,
        "recommendations": results,
    })


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Pre-loading data …")
    get("embeddings", load_embeddings)
    get("ratings",    load_ratings)
    get("movies",     load_movies)
    print("Content-Based Filtering server ready.")
    print("Open http://localhost:5056")
    app.run(host="0.0.0.0", port=5056, debug=False)
