# Content-Based Filtering — Week 9

A content-based movie recommender that runs alongside the Getflix Session 8 dashboard.

## How It Works

1. **Data:** ML-100k ratings + CMU Movie Summary Corpus plot descriptions (pre-matched, pre-embedded)
2. **Embeddings:** each plot summary encoded with `all-MiniLM-L6-v2` (384-dim sentence-transformer)
3. **Recommendations:** average embeddings of user's liked movies → cosine similarity to all movie embeddings → return top N

## Quick Start (instructor server)

```bash
cd week_9/content_based_filtering
pip install -r flask_app/requirements.txt
python flask_app/cbf_server.py
# → http://localhost:5056
```

The `data/` directory must contain `embeddings.npy` and `movie_ids.npy` (pre-computed, committed to repo).

## Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /health` | Returns model metadata (dashboard-compatible) |
| `GET /cluster?user_id=X` | Stub — returns `{"cluster": "N/A"}` |
| `GET /forecast?genre=X&steps=1` | Stub — returns `{"forecast": [0.0]}` |
| `GET /recommend?user_id=X&n=5` | CBF recommendations |
| `GET /movies?n=12` | Most-rated movies (for dashboard Rate & Rec tab) |
| `POST /recommend_new_user` | CBF for an arbitrary set of ratings |

## Dashboard Integration

Add the server URL to the Getflix Google Sheet alongside the CF server URLs. The Session 8 dashboard will show the CBF server in all four tabs (Live, Compare, Ensemble, Rate & Rec).

## Re-building the Data Files (instructor only)

Run these once in order if you need to regenerate:

```bash
pip install rapidfuzz
python fetch_and_match.py          # → data/matched_descriptions.csv

pip install sentence-transformers
python compute_embeddings.py       # → data/embeddings.npy, data/movie_ids.npy
```

`fetch_and_match.py` downloads ~180MB from the CMU corpus on first run.

## Walkthroughs

Open these HTML files in a browser — no server needed:

| File | Topic |
|------|-------|
| `walkthroughs/01_data_quality.html` | Match rate, title disambiguation, summary length, quality checklist |
| `walkthroughs/02_vectorization.html` | TF-IDF vs Word2Vec vs Sentence Transformers vs OpenAI; why MiniLM |
| `walkthroughs/03_cbf_pipeline.html` | Full pipeline step by step; CBF vs CF comparison |
