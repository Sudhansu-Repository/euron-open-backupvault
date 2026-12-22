#!/bin/sh
# The files and the SQLite database the demo server has to protect. Idempotent and
# deterministic: it only writes what is missing.
set -eu
app=/srv/app
if [ ! -f "$app/.seeded" ]; then
  mkdir -p "$app/public/assets" "$app/uploads" "$app/config" "$app/logs" "$app/cache"
  cat > "$app/public/index.html" <<HTML
<!doctype html><title>Northwind storefront</title><h1>Northwind Labs</h1>
HTML
  i=1
  while [ "$i" -le 40 ]; do
    yes "northwind asset $i: the quick brown fox jumps over the lazy dog" | head -c $((i * 3000)) > "$app/public/assets/asset-$i.txt"
    i=$((i + 1))
  done
  i=1
  while [ "$i" -le 25 ]; do
    yes "customer upload $i: contract text, line after line" | head -c $((i * 12000)) > "$app/uploads/upload-$i.dat"
    i=$((i + 1))
  done
  printf 'ENV=production\nREGION=eu-west-1\n' > "$app/config/app.env"
  chmod 600 "$app/config/app.env"
  ln -sf ../config/app.env "$app/public/env-link"
  echo "noise" > "$app/logs/app.log"
  echo "cache" > "$app/cache/tmp.cache"
  touch "$app/.seeded"
fi
if [ ! -f /srv/data/cms.db ]; then
  mkdir -p /srv/data
  sqlite3 /srv/data/cms.db <<SQL
CREATE TABLE pages (id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE posts (id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES pages(id), author TEXT NOT NULL, published INTEGER NOT NULL);
WITH RECURSIVE n(g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM n WHERE g < 60)
INSERT INTO pages (slug, title, body) SELECT 'page-' || g, 'Page ' || g, 'Content of page ' || g || ' ' || hex(randomblob(40)) FROM n;
WITH RECURSIVE n(g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM n WHERE g < 300)
INSERT INTO posts (page_id, author, published) SELECT 1 + g % 60, 'author-' || (g % 7), g % 2 FROM n;
SQL
fi
