"""Copies the interactive demo pages (the walkthrough .html files in week_*/) into docs/demos/ for the course site.

The site's session pages link to these at /demos/<their path in the repo>. They aren't committed under docs/
(that would be a second copy to keep in sync); the Pages workflow runs this before building, and docs/demos/
is gitignored. To preview the site locally with working demo links, run this first:

    python3 tools/copy_demos.py

Only files tracked by git are copied, minus Jupyter checkpoints and the Flask apps' static pages (those only
work when their server is running). `--check` exits 1 if a session page links to a demo that doesn't exist.
"""
import glob
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'docs', 'demos')
SKIP_PARTS = {'.ipynb_checkpoints', 'flask_app'}


def demo_files():
    out = subprocess.run(['git', 'ls-files', '-z', 'week_*/**.html', 'week_*/*.html'], cwd=REPO,
                         capture_output=True, check=True).stdout
    paths = {p.decode() for p in out.split(b'\0') if p}
    return sorted(p for p in paths if not SKIP_PARTS & set(p.split('/')))


def linked_demos():
    linked = set()
    for page in glob.glob(os.path.join(REPO, 'docs', '_sessions', '*.md')):
        linked |= set(re.findall(r'^\s*url: /demos/(\S+)', open(page).read(), flags=re.M))
    return linked


def main():
    files = demo_files()
    missing = linked_demos() - set(files)
    if missing:
        sys.exit('Session pages link to demos that are not in the repo:\n  ' + '\n  '.join(sorted(missing)))
    if '--check' in sys.argv:
        print(f'All linked demos exist ({len(files)} demo files).')
        return
    shutil.rmtree(OUT, ignore_errors=True)
    for path in files:
        dest = os.path.join(OUT, path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(os.path.join(REPO, path), dest)
    print(f'Copied {len(files)} demo files into docs/demos/')


if __name__ == '__main__':
    main()
