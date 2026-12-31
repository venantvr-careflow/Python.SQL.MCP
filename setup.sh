#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p init .vscode

# Dossier neuf et privé : un /tmp/sakila-db préparé par un autre compte serait exécuté par root dans MySQL.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL https://downloads.mysql.com/docs/sakila-db.tar.gz | tar -xz -C "$work"
cp "$work/sakila-db/sakila-schema.sql" init/01-sakila-schema.sql
cp "$work/sakila-db/sakila-data.sql"   init/02-sakila-data.sql

docker compose up -d

python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
