# Python SQL MCP — Sakila (Read-Only)

Lab léger exposant une base **MySQL 8.4 (Sakila)** sous Docker à un agent IA via un **serveur MCP Python en lecture seule** (`store-mysql-ro`).

## Arborescence

```text
.
├── docker-compose.yml       # Conteneur MySQL 8.4 (127.0.0.1:3306 uniquement)
├── setup.sh                 # Télécharge Sakila, démarre Docker, crée .venv
├── init/
│   ├── 01-sakila-schema.sql # Téléchargé par setup.sh
│   ├── 02-sakila-data.sql   # Téléchargé par setup.sh
│   └── 03-readonly.sql      # User agent_ro cloisonné (SELECT, SHOW VIEW, quotas)
├── mcp_mysql_ro.py          # Serveur MCP stdio (SDK mcp >= 2.0, MCPServer)
├── sql_guard.py             # Analyse la grammaire SQL (sqlglot) et refuse tout sauf la lecture
├── tests/                   # Sans base de données, sauf test_mysql.py (sur demande)
├── requirements.txt         # mcp, pymysql, sqlglot
├── .mcp.json                # Config MCP (Claude Code)
└── .vscode/
    └── mcp.json             # Config MCP (VS Code / Copilot)
```

## Démarrage rapide

```bash
chmod +x setup.sh && ./setup.sh
```

Attendre ~15 s que MySQL importe Sakila, puis ouvrir le projet (`code .`).

Pour arrêter la base :

```bash
docker compose down          # conserve le volume
docker compose down -v       # supprime aussi les données
```

## Configuration MCP

Deux serveurs MCP en lecture seule sont configurés :
- `store-mysql-ro` (`stdio`) : requêtes SQL lecture seule sur Sakila.
- `github-ro` (`http`, `https://api.githubcopilot.com/mcp/x/repos/readonly`) : accès GitHub distant limité au toolset `repos` en lecture seule (authentification OAuth dans VS Code).

- **VS Code** : prêt via `.vscode/mcp.json` (cliquer sur **Start** au-dessus du serveur dans le fichier, puis autoriser l'OAuth GitHub).
- **Claude Code** : prêt via `.mcp.json`.
- **Antigravity** : ajouter les entrées dans `~/.gemini/config/mcp_config.json` (chemins absolus pour `store-mysql-ro`, et `"url"` pour `github-ro`) :

```json
{
  "mcpServers": {
    "store-mysql-ro": {
      "command": "/home/rvv/Python.SQL.MCP/.venv/bin/python",
      "args": ["/home/rvv/Python.SQL.MCP/mcp_mysql_ro.py"],
      "env": {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "3306",
        "DB_NAME": "sakila",
        "DB_RO_USER": "agent_ro",
        "DB_RO_PASS": "ro_pass"
      }
    },
    "github-ro": {
      "url": "https://api.githubcopilot.com/mcp/x/repos/readonly"
    }
  }
}
```

## Sécurité (version durcie)

L'outil MCP `query_ro(sql)` cumule cinq contrôles :
1. **Exposition réseau locale** : MySQL publié uniquement sur `127.0.0.1:3306`.
2. **Analyse de la grammaire** (`sql_guard.py`) : la requête est transformée en arbre par `sqlglot`, puis jugée sur sa structure.
   - Accepté : une seule requête `SELECT` (y compris `WITH` et `UNION`), `SHOW`, `EXPLAIN` ou `DESCRIBE`.
   - Refusé : écriture même derrière `EXPLAIN ANALYZE`, `INTO`, `FOR UPDATE`, plusieurs requêtes, SQL illisible.
   - Refusé aussi : les commentaires, car MySQL exécute le contenu de `/*! ... */`. Les indications `/*+ ... */` restent permises, sauf celles qui lèvent une limite : `MAX_EXECUTION_TIME`, `SET_VAR` et `RESOURCE_GROUP`. MySQL leur donne la priorité sur la session.
   - Le SQL exécuté est réécrit depuis l'arbre : ce qui est exécuté est ce qui a été examiné.
3. **Limites de volume** : 100 lignes, écrites dans la requête (`LIMIT`), et 1 Mo de résultat, lu ligne à ligne.
4. **Session SQL contrainte** : `SET SESSION TRANSACTION READ ONLY` et `SET SESSION max_execution_time = 3000`. MySQL arrête lui-même la requête après 3 s ; le client n'abandonne qu'après 5 s, si le serveur ne répond plus.
5. **Compte MySQL cloisonné** : `agent_ro` révoqué de tout autre droit, limité à `SELECT, SHOW VIEW ON sakila.*`, avec quotas (`MAX_QUERIES_PER_HOUR 500`, `MAX_USER_CONNECTIONS 3`).

L'analyse donne une erreur claire et rapide, que l'agent reçoit telle quelle ; c'est le compte `agent_ro` qui garantit la lecture seule. Une colonne binaire (image, géométrie) est rendue en hexadécimal : `0x00ff…`.

Ce que ces contrôles ne font pas :
- ils ne masquent aucune donnée : tout ce que `agent_ro` peut lire dans `sakila`, l'agent peut le lire ;
- ils ne protègent pas d'un texte piégé stocké dans la base et lu par l'agent ;
- `max_execution_time` ne s'applique qu'aux `SELECT` : `SHOW` et `DESCRIBE` n'ont que le délai du client.

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest                      # sans base
RUN_MYSQL_TESTS=1 .venv/bin/python -m pytest    # avec la base du lab démarrée
```

---

## Mémo `EXPLAIN` (optimisation SQL)

`EXPLAIN` se place devant un `SELECT` pour afficher le plan d'exécution choisi par MySQL :

- `EXPLAIN SELECT ...;` — plan estimé en tableau (**n'exécute pas** la requête).
- `EXPLAIN FORMAT=TREE SELECT ...;` — plan estimé en arbre avec coûts.
- `EXPLAIN ANALYZE SELECT ...;` — **exécute** la requête et affiche les temps/lignes réels (`actual time`, `rows`, `loops`).

Colonnes clés :

| Colonne | Rôle | Bon signe / Alerte |
|---|---|---|
| `table` | Ordre de lecture des tables | La table la plus filtrée doit venir en premier |
| `type` | Méthode d'accès | `const` / `eq_ref` → `ref` → `range` → `index` → **`ALL`** *(full table scan)* |
| `key` | Index utilisé | `NULL` sur une grosse table = alerte |
| `rows` | Lignes estimées | Un écart fort avec `EXPLAIN ANALYZE` signale des stats périmées |
| `Extra` | Opérations internes | `Using index` = covering index (top) ; `Using temporary; Using filesort` = tri/table temp |

### Exemple sur Sakila : Top 10 clients « Action » en 2005

Bonnes pratiques illustrées sur cette requête :
- **Supprimer les jointures inutiles** (`film` n'est pas nécessaire entre `film_category` et `inventory`).
- **Rendre les filtres de date sargables** (`>= '2005-01-01' AND < '2006-01-01'` au lieu de `YEAR(payment_date) = 2005`).
- **Pré-agréger avant de joindre `customer`** (*deferred join* : 10 lookups PK au lieu d'un par paiement).

```sql
SELECT
    cu.customer_id,
    cu.first_name,
    cu.last_name,
    top_cust.total_revenue
FROM (
    SELECT /*+ JOIN_ORDER(c, fc, i, r, p) INDEX(p fk_payment_rental) */
        p.customer_id,
        SUM(p.amount) AS total_revenue
    FROM category c
    JOIN film_category fc ON fc.category_id = c.category_id
    JOIN inventory i      ON i.film_id = fc.film_id
    JOIN rental r         ON r.inventory_id = i.inventory_id
    JOIN payment p        ON p.rental_id = r.rental_id
    WHERE c.name = 'Action'
      AND p.payment_date >= '2005-01-01'
      AND p.payment_date <  '2006-01-01'
    GROUP BY p.customer_id
    ORDER BY total_revenue DESC, p.customer_id ASC
    LIMIT 10
) AS top_cust
JOIN customer cu ON cu.customer_id = top_cust.customer_id
ORDER BY top_cust.total_revenue DESC, cu.customer_id ASC;
```

### Maintenance & index recommandés (en admin)

Après import du dump Sakila, rafraîchir les stats InnoDB (permet de retirer les hints) et ajouter deux index pour éliminer tout full table scan :

```sql
ANALYZE TABLE payment, rental;
ALTER TABLE category ADD UNIQUE KEY uk_category_name (name);
ALTER TABLE payment  ADD KEY idx_payment_rental_date_cust_amt (rental_id, payment_date, customer_id, amount);
```

## Licence

Copyright 2026 venantvr. Code sous licence [Apache 2.0](LICENSE).
