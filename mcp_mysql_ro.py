import os

import pymysql
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from sql_guard import read_only_sql

MAX_ROWS = 100
MAX_BYTES = 1_000_000
TIMEOUT_S = 3
QUERY_TIMEOUT = 3024  # ER_QUERY_TIMEOUT

mcp = MCPServer("store-mysql-ro")


@mcp.tool()
def query_ro(sql: str) -> list[dict]:
    """Requête SQL en lecture seule sur sakila (max 100 lignes, 1 Mo, timeout 3s)."""
    # Le SDK ne transmet à l'agent que le texte d'une ToolError ; toute autre erreur reste muette.
    try:
        safe_sql = read_only_sql(sql, max_rows=MAX_ROWS)
    except ValueError as error:
        raise ToolError(str(error)) from error
    try:
        return _run(safe_sql)
    except pymysql.MySQLError as error:
        code, *message = error.args or (0,)
        if code == QUERY_TIMEOUT:
            raise ToolError(f"Requête arrêtée après {TIMEOUT_S} s.") from error
        raise ToolError(f"Erreur MySQL {code} : {' '.join(map(str, message))}") from error


def _run(safe_sql: str) -> list[dict]:
    conn = pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ["DB_RO_USER"],      # agent_ro uniquement
        password=os.environ["DB_RO_PASS"],
        database=os.environ.get("DB_NAME", "sakila"),
        # Lecture ligne à ligne : le curseur habituel charge d'abord tout le résultat en mémoire.
        cursorclass=pymysql.cursors.SSDictCursor,
        connect_timeout=TIMEOUT_S,
        # Le serveur s'arrête le premier ; ce délai ne sert que s'il ne répond plus.
        read_timeout=TIMEOUT_S + 2,
        autocommit=True,
    )
    with conn, conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute("SET SESSION max_execution_time = %s", (TIMEOUT_S * 1000,))
        cur.execute(safe_sql)
        return _read(cur)


def _read(cur) -> list[dict]:
    rows, size = [], 0
    while len(rows) < MAX_ROWS and (row := cur.fetchone()) is not None:
        row = {name: _as_text(value) for name, value in row.items()}
        size += sum(len(str(value)) for value in row.values())
        if size > MAX_BYTES:
            raise ToolError("Résultat trop volumineux : choisissez moins de colonnes ou de lignes.")
        rows.append(row)
    return rows


def _as_text(value):
    """Une image ou une géométrie n'est pas du texte : JSON la refuserait."""
    return "0x" + value.hex() if isinstance(value, bytes) else value


if __name__ == "__main__":
    mcp.run()
