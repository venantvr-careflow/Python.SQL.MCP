#!/usr/bin/env bash
set -e
mkdir -p init .vscode

curl -fsSL https://downloads.mysql.com/docs/sakila-db.tar.gz | tar -xz -C /tmp
cp /tmp/sakila-db/sakila-schema.sql init/01-sakila-schema.sql
cp /tmp/sakila-db/sakila-data.sql   init/02-sakila-data.sql

docker compose up -d

python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
