import os
import pymysql
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("store-mysql-ro")
ALLOWED = ("SELECT", "SHOW", "EXPLAIN", "DESCRIBE")

@mcp.tool()
def query_ro(sql: str) -> list[dict]:
    """Requête SQL en lecture seule sur sakila (max 100 lignes, timeout 3s)."""
    clean = sql.strip().rstrip(";")
    if not clean.upper().startswith(ALLOWED) or ";" in clean:
        raise ValueError("Requête unique SELECT/SHOW/EXPLAIN/DESCRIBE uniquement.")

    conn = pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ["DB_RO_USER"],      # agent_ro uniquement
        password=os.environ["DB_RO_PASS"],
        database=os.environ.get("DB_NAME", "sakila"),
        cursorclass=pymysql.cursors.DictCursor,
        read_timeout=3,
        autocommit=True,
    )
    with conn, conn.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute("SET SESSION max_execution_time = 3000")
        cur.execute(clean)
        return cur.fetchmany(100)

if __name__ == "__main__":
    mcp.run()
