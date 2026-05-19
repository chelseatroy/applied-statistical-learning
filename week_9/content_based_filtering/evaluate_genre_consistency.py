#!/usr/bin/env python3
"""
evaluate_genre_consistency.py

Measures genre consistency of CBF movie similarity recommendations directly
from the pre-computed embeddings — no server required.

For each movie in embeddings.npy, finds the top-N most similar movies by
cosine similarity, then checks what fraction share at least one genre with
the query movie.

Run before and after genre augmentation; compare the two HTML reports.

Usage:
    python evaluate_genre_consistency.py
    python evaluate_genre_consistency.py --n 10 --output genre_consistency_baseline.html
"""

import argparse
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "data")
ML_DIR   = os.path.join(
    BASE_DIR, "..", "..", "week_7", "getflix_challenge", "data", "ml-100k"
)

SPOTLIGHT_TITLES = [
    "Star Wars (1977)",
    "Toy Story (1995)",
    "Silence of the Lambs, The (1991)",
    "Fargo (1996)",
    "Godfather, The (1972)",
    "Schindler's List (1993)",
    "Pulp Fiction (1994)",
    "Braveheart (1995)",
]

GENRE_NAMES = [
    "unknown", "Action", "Adventure", "Animation", "Children's", "Comedy",
    "Crime", "Documentary", "Drama", "Fantasy", "Film-Noir", "Horror",
    "Musical", "Mystery", "Romance", "Sci-Fi", "Thriller", "War", "Western",
]


def load_genres():
    cols = (
        ["movie_id", "title", "release_date", "video_release_date", "imdb_url"]
        + [f"g{i}" for i in range(19)]
    )
    df = pd.read_csv(
        os.path.join(ML_DIR, "u.item"), sep="|", names=cols, encoding="latin-1"
    )
    result = {}
    for _, row in df.iterrows():
        genres = frozenset(
            GENRE_NAMES[i]
            for i in range(19)
            if row[f"g{i}"] == 1 and GENRE_NAMES[i] != "unknown"
        )
        result[int(row["movie_id"])] = genres
    return result


def load_matched_titles():
    df = pd.read_csv(os.path.join(DATA_DIR, "matched_descriptions.csv"))[
        ["movie_id", "title"]
    ]
    return {int(row.movie_id): row.title for _, row in df.iterrows()}


def build_histogram_svg(scores, width=500, height=160):
    bins = np.linspace(0, 1, 12)
    counts, edges = np.histogram(scores, bins=bins)
    max_count = max(counts.max(), 1)
    pad_l, pad_r, pad_t, pad_b = 40, 10, 10, 30
    chart_w = width - pad_l - pad_r
    chart_h = height - pad_t - pad_b
    bar_w   = chart_w / len(counts)

    bars = []
    for i, count in enumerate(counts):
        bh = int(count / max_count * chart_h)
        x  = pad_l + i * bar_w
        y  = pad_t + chart_h - bh
        bars.append(
            f'<rect x="{x:.1f}" y="{y}" width="{bar_w - 2:.1f}" height="{bh}" '
            f'fill="#1a5c38" opacity="0.85" rx="2"/>'
        )
        if i % 2 == 0:
            bars.append(
                f'<text x="{x + bar_w/2:.1f}" y="{pad_t + chart_h + 18}" '
                f'font-size="9" fill="#4a6a4a" text-anchor="middle">'
                f'{edges[i]:.1f}</text>'
            )

    for pct in [0, 50, 100]:
        y = pad_t + chart_h - int(pct / 100 * chart_h)
        bars.append(
            f'<line x1="{pad_l-4}" y1="{y}" x2="{pad_l}" y2="{y}" '
            f'stroke="#90c8a0" stroke-width="1"/>'
            f'<text x="{pad_l-6}" y="{y+3}" font-size="9" fill="#4a6a4a" '
            f'text-anchor="end">{int(pct * max_count / 100)}</text>'
        )

    axes = (
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+chart_h}" '
        f'stroke="#90c8a0" stroke-width="1.5"/>'
        f'<line x1="{pad_l}" y1="{pad_t+chart_h}" x2="{pad_l+chart_w}" '
        f'y2="{pad_t+chart_h}" stroke="#90c8a0" stroke-width="1.5"/>'
    )
    return (
        f'<svg viewBox="0 0 {width} {height}" style="width:100%;max-height:{height}px;">'
        + axes + "".join(bars)
        + f'<text x="{pad_l + chart_w/2}" y="{height}" font-size="10" '
        f'fill="#2a5a2a" text-anchor="middle">Genre consistency score</text>'
        + "</svg>"
    )


def detail_table(rows, title):
    trs = "".join(
        f'<tr><td>{r["title"]}</td>'
        f'<td>{", ".join(sorted(r["query_genres"]))}</td>'
        f'<td style="text-align:center">{r["score"]:.2f}</td></tr>'
        for r in rows
    )
    return f"""
    <h3>{title}</h3>
    <table>
      <thead><tr><th>Movie</th><th>Genres</th><th>Score</th></tr></thead>
      <tbody>{trs}</tbody>
    </table>"""


def build_spotlight_section(spotlight):
    cards = []
    for entry in spotlight:
        if entry.get("missing"):
            cards.append(
                f'<div class="spotlight-card">'
                f'<div class="spotlight-title">{entry["query_title"]}</div>'
                f'<div style="color:#8a5010;font-size:0.82rem;">Not found in dataset</div>'
                f'</div>'
            )
            continue
        rows = "".join(
            f'<tr><td>{r["title"]}</td>'
            f'<td>{", ".join(sorted(r["genres"]))}</td>'
            f'<td style="text-align:center">{r["sim"]:.3f}</td></tr>'
            for r in entry["results"]
        )
        query_genres = ", ".join(sorted(entry["query_genres"]))
        cards.append(
            f'<div class="spotlight-card">'
            f'<div class="spotlight-title">{entry["query_title"]}</div>'
            f'<div class="spotlight-genres">Genres: {query_genres}</div>'
            f'<table>'
            f'<thead><tr><th>Similar movie</th><th>Genres</th><th>Similarity</th></tr></thead>'
            f'<tbody>{rows}</tbody>'
            f'</table>'
            f'</div>'
        )
    return (
        '<h2 style="font-size:1rem;color:#1a5c38;margin:28px 0 12px;">Spotlight: top 10 for well-known movies</h2>'
        '<div class="spotlight-grid">' + "".join(cards) + "</div>"
    )


def build_html(scores, rows_detail, n, skipped, spotlight):
    arr  = np.array(scores)
    ts   = datetime.now().strftime("%Y-%m-%d %H:%M")
    svg  = build_histogram_svg(scores)
    worst = sorted(rows_detail, key=lambda r:  r["score"])[:20]
    best  = sorted(rows_detail, key=lambda r: -r["score"])[:20]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Genre Consistency Report</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
       background: #f0f8f4; color: #1a2e22; padding: 32px; }}
h1 {{ font-size: 1.4rem; color: #1a5c38; margin-bottom: 4px; }}
.meta {{ font-size: 0.82rem; color: #4a6a4a; margin-bottom: 24px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 12px; margin-bottom: 28px; }}
.card {{ background: #fff; border-radius: 10px; padding: 16px 18px;
         box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
.card .val {{ font-size: 1.8rem; font-weight: 700; color: #1a5c38; }}
.card .lbl {{ font-size: 0.78rem; color: #4a6a4a; margin-top: 2px; }}
.chart-box {{ background: #fff; border-radius: 10px; padding: 20px;
              box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 28px; }}
.chart-box h2 {{ font-size: 0.95rem; color: #1a5c38; margin-bottom: 12px; }}
.tables {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
h3 {{ font-size: 0.92rem; color: #1a5c38; margin-bottom: 8px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem;
         background: #fff; border-radius: 10px; overflow: hidden;
         box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
thead th {{ background: #d0eed8; color: #1a5c38; font-weight: 700;
            padding: 7px 10px; text-align: left; }}
tbody td {{ padding: 6px 10px; border-bottom: 1px solid #e8f4ec; }}
tbody tr:last-child td {{ border-bottom: none; }}
.spotlight-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
                   gap: 16px; margin-bottom: 28px; }}
.spotlight-card {{ background: #fff; border-radius: 10px; padding: 16px;
                   box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
.spotlight-title {{ font-size: 1rem; font-weight: 700; color: #1a5c38; margin-bottom: 2px; }}
.spotlight-genres {{ font-size: 0.78rem; color: #4a6a4a; margin-bottom: 10px; }}
</style>
</head>
<body>
<h1>Genre Consistency Report</h1>
<div class="meta">Top-N: {n} &nbsp;·&nbsp; Generated: {ts}</div>

<div class="cards">
  <div class="card"><div class="val">{len(scores)}</div>
    <div class="lbl">Movies evaluated</div></div>
  <div class="card"><div class="val">{arr.mean():.3f}</div>
    <div class="lbl">Mean consistency</div></div>
  <div class="card"><div class="val">{np.median(arr):.3f}</div>
    <div class="lbl">Median</div></div>
  <div class="card"><div class="val">{arr.std():.3f}</div>
    <div class="lbl">Std dev</div></div>
  <div class="card"><div class="val">{100*(arr==1.0).mean():.1f}%</div>
    <div class="lbl">Perfect score (1.0)</div></div>
  <div class="card"><div class="val">{100*(arr==0.0).mean():.1f}%</div>
    <div class="lbl">Zero score (0.0)</div></div>
  <div class="card"><div class="val">{skipped}</div>
    <div class="lbl">Skipped (no genres)</div></div>
</div>

<div class="chart-box">
  <h2>Distribution of genre consistency scores</h2>
  {svg}
</div>

<div class="tables">
  {detail_table(worst, "20 lowest-scoring movies")}
  {detail_table(best,  "20 highest-scoring movies")}
</div>

{build_spotlight_section(spotlight)}
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n",      type=int, default=10)
    parser.add_argument("--output", default="genre_consistency_report.html")
    args = parser.parse_args()

    print("Loading embeddings …")
    emb = np.load(os.path.join(DATA_DIR, "embeddings.npy"))  # (M, 384), unit-norm
    ids = np.load(os.path.join(DATA_DIR, "movie_ids.npy"))   # (M,)

    print("Loading genre and title data …")
    genres = load_genres()
    titles = load_matched_titles()

    print(f"Computing {len(ids)}×{len(ids)} similarity matrix …")
    # Embeddings are unit-norm, so dot product = cosine similarity
    sim_matrix = emb @ emb.T  # (M, M)

    scores      = []
    rows_detail = []
    skipped     = 0

    for i, movie_id in enumerate(ids):
        movie_id     = int(movie_id)
        query_genres = genres.get(movie_id, frozenset())

        if not query_genres:
            skipped += 1
            continue

        # Top-N most similar, excluding self (index i)
        row         = sim_matrix[i].copy()
        row[i]      = -1
        top_indices = np.argpartition(row, -args.n)[-args.n:]
        top_indices = top_indices[np.argsort(row[top_indices])[::-1]]
        similar_ids = [int(ids[j]) for j in top_indices]

        hits  = sum(1 for sid in similar_ids if genres.get(sid, frozenset()) & query_genres)
        score = hits / len(similar_ids)
        scores.append(score)
        rows_detail.append({
            "title":        titles.get(movie_id, str(movie_id)),
            "query_genres": query_genres,
            "score":        score,
        })

    if not scores:
        print("No results — check that embeddings.npy and u.item exist.")
        sys.exit(1)

    # Spotlight: top-10 for well-known movies
    id_to_idx = {int(mid): i for i, mid in enumerate(ids)}
    title_to_id = {v: k for k, v in titles.items()}
    spotlight = []
    for query_title in SPOTLIGHT_TITLES:
        movie_id = title_to_id.get(query_title)
        if movie_id is None or movie_id not in id_to_idx:
            spotlight.append({"query_title": query_title, "missing": True})
            continue
        i = id_to_idx[movie_id]
        row = sim_matrix[i].copy()
        row[i] = -1
        top_idx = np.argpartition(row, -10)[-10:]
        top_idx = top_idx[np.argsort(row[top_idx])[::-1]]
        results = [
            {
                "title":  titles.get(int(ids[j]), str(ids[j])),
                "genres": genres.get(int(ids[j]), frozenset()),
                "sim":    float(sim_matrix[i][j]),
            }
            for j in top_idx
        ]
        spotlight.append({
            "query_title":  query_title,
            "query_genres": genres.get(movie_id, frozenset()),
            "results":      results,
        })

    arr = np.array(scores)
    print(f"Mean consistency : {arr.mean():.3f}")

    html = build_html(scores, rows_detail, args.n, skipped, spotlight)
    out  = os.path.join(BASE_DIR, args.output)
    with open(out, "w") as f:
        f.write(html)
    print(f"Report written   : {out}")


if __name__ == "__main__":
    main()
