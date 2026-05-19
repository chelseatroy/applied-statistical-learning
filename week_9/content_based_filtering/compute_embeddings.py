"""
compute_embeddings.py — Instructor utility (run once after fetch_and_match.py)

Loads data/matched_descriptions.csv, encodes each plot summary with
all-MiniLM-L6-v2, and saves:
  data/embeddings.npy   — float32 array (n_movies, 384)
  data/movie_ids.npy    — int32 array (n_movies,), ML-100k movie_id values

Usage:
    pip install sentence-transformers
    python compute_embeddings.py

Runtime: ~1 minute on CPU for 1200 movies.
"""

import os

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer

BASE_DIR   = os.path.dirname(__file__)
DATA_DIR   = os.path.join(BASE_DIR, "data")
CSV_PATH   = os.path.join(DATA_DIR, "matched_descriptions.csv")
EMB_PATH   = os.path.join(DATA_DIR, "embeddings.npy")
IDS_PATH   = os.path.join(DATA_DIR, "movie_ids.npy")

MODEL_NAME = "all-MiniLM-L6-v2"
BATCH_SIZE = 64


def main():
    if not os.path.exists(CSV_PATH):
        raise FileNotFoundError(
            f"{CSV_PATH} not found — run fetch_and_match.py first."
        )

    df = pd.read_csv(CSV_PATH)
    print(f"Loaded {len(df):,} matched descriptions.")

    # Truncate very long summaries at ~4000 chars (MiniLM max tokens ≈ 256)
    summaries = df["summary"].fillna("").str[:4000].tolist()
    movie_ids = df["movie_id"].values.astype(np.int32)

    print(f"Loading model: {MODEL_NAME} …")
    model = SentenceTransformer(MODEL_NAME)

    print(f"Encoding {len(summaries):,} summaries in batches of {BATCH_SIZE} …")
    embeddings = model.encode(
        summaries,
        batch_size=BATCH_SIZE,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,  # unit-norm → cosine sim = dot product
    )

    print(f"Embedding shape: {embeddings.shape}")
    np.save(EMB_PATH, embeddings.astype(np.float32))
    np.save(IDS_PATH, movie_ids)
    print(f"Saved:\n  {EMB_PATH}\n  {IDS_PATH}")


if __name__ == "__main__":
    main()
