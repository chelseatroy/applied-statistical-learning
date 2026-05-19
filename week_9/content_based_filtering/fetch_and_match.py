"""
fetch_and_match.py — Instructor utility (run once)

Downloads the CMU Movie Summary Corpus, fuzzy-matches its titles against
MovieLens 100k, and writes data/matched_descriptions.csv.

Usage:
    pip install rapidfuzz
    python fetch_and_match.py

Output: data/matched_descriptions.csv
  Columns: movie_id, title, year, summary, match_score
"""

import io
import os
import re
import tarfile
import urllib.request

import pandas as pd
from rapidfuzz import fuzz, process

CMU_URL = "http://www.cs.cmu.edu/~ark/personas/data/MovieSummaries.tar.gz"

BASE_DIR  = os.path.dirname(__file__)
DATA_DIR  = os.path.join(BASE_DIR, "data")
RAW_DIR   = os.path.join(DATA_DIR, "cmu_raw")
ML_DIR    = os.path.join(BASE_DIR, "..", "..", "week_7", "getflix_challenge", "data", "ml-100k")
OUT_CSV   = os.path.join(DATA_DIR, "matched_descriptions.csv")

MATCH_THRESHOLD = 85  # rapidfuzz token_sort_ratio threshold


# ---------------------------------------------------------------------------
# Download + extract
# ---------------------------------------------------------------------------

def download_cmu():
    os.makedirs(RAW_DIR, exist_ok=True)
    tarball = os.path.join(RAW_DIR, "MovieSummaries.tar.gz")
    if not os.path.exists(tarball):
        print(f"Downloading CMU corpus from {CMU_URL} …")
        urllib.request.urlretrieve(CMU_URL, tarball)
        print("  download complete.")
    else:
        print("  tarball already present, skipping download.")

    meta_path = os.path.join(RAW_DIR, "MovieSummaries", "movie.metadata.tsv")
    if not os.path.exists(meta_path):
        print("Extracting …")
        with tarfile.open(tarball, "r:gz") as tf:
            tf.extractall(RAW_DIR)
        print("  extraction complete.")
    return os.path.join(RAW_DIR, "MovieSummaries")


# ---------------------------------------------------------------------------
# Parse CMU data
# ---------------------------------------------------------------------------

def load_cmu(cmu_dir):
    meta_path = os.path.join(cmu_dir, "movie.metadata.tsv")
    plot_path = os.path.join(cmu_dir, "plot_summaries.txt")

    meta = pd.read_csv(
        meta_path, sep="\t", header=None,
        names=["wiki_id", "freebase_id", "title", "release_date",
               "revenue", "runtime", "languages", "countries", "genres"],
        encoding="utf-8",
    )
    meta["year"] = meta["release_date"].apply(_extract_year)

    plots = pd.read_csv(
        plot_path, sep="\t", header=None, names=["wiki_id", "summary"],
        encoding="utf-8",
    )

    cmu = meta[["wiki_id", "title", "year"]].merge(plots, on="wiki_id", how="inner")
    cmu["title_lower"] = cmu["title"].str.lower().str.strip()
    return cmu


def _extract_year(date_str):
    if pd.isna(date_str):
        return None
    m = re.search(r"\b(\d{4})\b", str(date_str))
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Parse ML-100k
# ---------------------------------------------------------------------------

def load_ml100k():
    path = os.path.join(ML_DIR, "u.item")
    cols = (
        ["movie_id", "title", "release_date", "video_release_date", "imdb_url"]
        + [f"g{i}" for i in range(19)]
    )
    df = pd.read_csv(path, sep="|", names=cols, encoding="latin-1")[
        ["movie_id", "title"]
    ]
    # Extract year from the title "(YYYY)" suffix — more reliable than release_date,
    # which sometimes reflects a re-release year rather than the original theatrical year.
    df["year"] = pd.to_numeric(
        df["title"].str.extract(r"\((\d{4})\)\s*$")[0], errors="coerce"
    )
    df["title_clean"] = df["title"].str.replace(r"\s*\(\d{4}\)\s*$", "", regex=True).str.strip()
    df["title_lower"] = df["title_clean"].str.lower()
    return df


# ---------------------------------------------------------------------------
# Fuzzy matching
# ---------------------------------------------------------------------------

_STOPWORDS = {"a", "an", "the", "of", "and", "in", "on", "at", "to", "for",
              "is", "it", "its", "be", "by", "with", "from", "that"}


def _token_subset_match(query, cmu_df, yr_key=None, window=10):
    """Find CMU titles that contain all non-stopword query tokens within year window.

    "empire strikes back" → matches "star wars episode v: the empire strikes back"
    but not "back streets" (missing "empire" and "strikes").
    """
    import re as _re
    key_tokens = {t for t in _re.sub(r"[^a-z0-9 ]", " ", query.lower()).split()
                  if t not in _STOPWORDS and len(t) > 2}
    if not key_tokens:
        return None

    if yr_key is not None:
        mask = cmu_df["year"].apply(
            lambda y: y is not None and not pd.isna(y) and abs(int(y) - yr_key) <= window
        )
        candidates = cmu_df[mask]
    else:
        candidates = cmu_df

    # Vectorized: require each key token to appear as a word in the CMU title.
    combined_mask = pd.Series([True] * len(candidates), index=candidates.index)
    for token in key_tokens:
        combined_mask &= candidates["title_lower"].str.contains(
            r"(?<![a-z])" + _re.escape(token) + r"(?![a-z])", regex=True, na=False
        )
    hits = candidates[combined_mask]
    if hits.empty:
        return None

    # Rank hits: prefer closer year, then titles that START with the query tokens
    # (avoids "The Making of Star Wars" beating "Star Wars Episode IV: A New Hope").
    query_tokens_str = " ".join(sorted(query.split()))  # token-sorted query prefix check
    query_token_count = len(query.split())
    hits = hits.copy()
    yr = yr_key if yr_key is not None else 0

    def _score(r):
        year_penalty = (
            abs(int(r["year"]) - yr) * 50
            if r["year"] is not None and not pd.isna(r["year"])
            else 500
        )
        # Prefer titles that begin with the query (franchise sub-titles)
        starts_with_query = 1 if r["title_lower"].startswith(query) else 0
        length_diff = abs(len(r["title_lower"].split()) - query_token_count)
        return year_penalty - starts_with_query * 20 + length_diff

    hits["_rank"] = hits.apply(_score, axis=1)
    best_row = hits.loc[hits["_rank"].idxmin()]
    return {"summary": best_row["summary"], "score": 90}


def match_titles(ml_df, cmu_df):
    cmu_by_year = cmu_df.groupby("year")

    rows = []
    for _, ml_row in ml_df.iterrows():
        ml_title = ml_row["title_lower"]
        ml_year  = ml_row["year"]

        yr_key = int(ml_year) if ml_year is not None and not pd.isna(ml_year) else None

        # Pass 1: same year + token_sort_ratio ≥ 85
        result = _fuzzy_against(
            ml_title,
            cmu_by_year.get_group(yr_key) if yr_key in cmu_by_year.groups else pd.DataFrame(),
        )

        # Pass 2: ±2 years + token_sort_ratio ≥ 85
        if result is None and yr_key is not None:
            neighbor_dfs = [
                cmu_by_year.get_group(y)
                for y in range(yr_key - 2, yr_key + 3)
                if y in cmu_by_year.groups and y != yr_key
            ]
            if neighbor_dfs:
                result = _fuzzy_against(ml_title, pd.concat(neighbor_dfs))

        # Pass 3: ±10 years + token-subset match.
        # "return of the jedi" → find CMU titles containing {"return", "jedi"}.
        # Reliable for franchise sub-titles ("Star Wars Episode V: The Empire Strikes Back").
        if result is None:
            result = _token_subset_match(ml_title, cmu_df, yr_key=yr_key, window=10)

        # Pass 4: global token_sort_ratio ≥ 95 (for films with no year or unusual year data)
        if result is None:
            result = _fuzzy_against(ml_title, cmu_df, threshold=95)

        if result:
            rows.append({
                "movie_id":    ml_row["movie_id"],
                "title":       ml_row["title"],
                "year":        ml_year,
                "summary":     result["summary"],
                "match_score": result["score"],
            })
        else:
            print(f"  no match: [{ml_year}] {ml_row['title']}")

    return pd.DataFrame(rows)


def _fuzzy_against(query, candidates_df, threshold=MATCH_THRESHOLD,
                   scorer=fuzz.token_sort_ratio, prefer_longer=False):
    if candidates_df.empty:
        return None
    choices = candidates_df["title_lower"].tolist()

    hits = process.extract(query, choices, scorer=scorer, limit=10)
    hits = [(title, score, idx) for title, score, idx in hits if score >= threshold]
    if not hits:
        return None

    top_score = hits[0][1]
    tied = [(title, idx) for title, score, idx in hits if score >= top_score - 1]

    if prefer_longer:
        # Partial matching inflates scores for short titles ("The Return" gets 100
        # against "Return of the Jedi"). Prefer the longest (most specific) match.
        best_title, best_idx = max(tied, key=lambda t: len(t[0]))
    else:
        # For full-string matching, prefer the title closest in length to the query.
        query_tokens = len(query.split())
        best_title, best_idx = min(
            tied, key=lambda t: abs(len(t[0].split()) - query_tokens),
        )

    row = candidates_df.iloc[best_idx]
    return {"summary": row["summary"], "score": top_score}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    os.makedirs(DATA_DIR, exist_ok=True)

    cmu_dir = download_cmu()
    print("Loading CMU corpus …")
    cmu = load_cmu(cmu_dir)
    print(f"  {len(cmu):,} CMU movies with summaries")

    print("Loading ML-100k …")
    ml = load_ml100k()
    print(f"  {len(ml):,} ML-100k movies")

    print("Fuzzy-matching titles …")
    matched = match_titles(ml, cmu)

    rate = len(matched) / len(ml) * 100
    print(f"\nMatch rate: {len(matched)}/{len(ml)} = {rate:.1f}%")
    print(f"Writing {OUT_CSV} …")
    matched.to_csv(OUT_CSV, index=False)
    print("Done.")


if __name__ == "__main__":
    main()
