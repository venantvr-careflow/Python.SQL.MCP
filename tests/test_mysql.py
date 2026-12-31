"""Les mêmes promesses, tenues par un vrai MySQL.

À lancer sur la base du lab : `RUN_MYSQL_TESTS=1 .venv/bin/python -m pytest`.
Le compte root ne sert qu'à regarder, de l'extérieur, les requêtes qui tournent encore.
"""
import asyncio
import os
import time

import pymysql
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import mcp_mysql_ro

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MYSQL_TESTS") != "1", reason="RUN_MYSQL_TESTS=1 demande un MySQL démarré."
)

SLOW = "SELECT COUNT(*) FROM {0} a, {0} b, {0} c, {0} d WHERE a.TABLE_NAME < b.TABLE_NAME"
COLUMNS = "information_schema.COLUMNS"


@pytest.fixture(autouse=True)
def account(monkeypatch):
    monkeypatch.setenv("DB_RO_USER", os.environ.get("DB_RO_USER", "agent_ro"))
    monkeypatch.setenv("DB_RO_PASS", os.environ.get("DB_RO_PASS", "ro_pass"))


def running_queries(extract):
    connection = pymysql.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user="root",
        password=os.environ.get("DB_ROOT_PASS", "root"),
    )
    with connection, connection.cursor() as cursor:
        cursor.execute("SHOW FULL PROCESSLIST")
        return [row[7] for row in cursor.fetchall() if row[1] == "agent_ro" and extract in (row[7] or "")]


def test_too_slow_query_is_stopped_on_the_server_too():
    start = time.monotonic()
    with pytest.raises(ToolError, match="3 s"):
        mcp_mysql_ro.query_ro(SLOW.format(COLUMNS))
    assert time.monotonic() - start < 5
    assert running_queries("a.TABLE_NAME < b.TABLE_NAME") == []


def test_binary_column_reaches_the_agent():
    result = asyncio.run(mcp_mysql_ro.mcp.call_tool("query_ro", {"sql": "SELECT UNHEX('00FFE9') AS octets"}))
    assert "0x00ffe9" in str(result.content)


def test_rows_are_limited():
    rows = mcp_mysql_ro.query_ro(f"SELECT a.TABLE_NAME FROM {COLUMNS} a, {COLUMNS} b")
    assert len(rows) == 100


def test_oversized_result_is_refused():
    with pytest.raises(ToolError, match="volumineux"):
        mcp_mysql_ro.query_ro(f"SELECT REPEAT('x', 1000000) AS bloc FROM {COLUMNS}")


def test_sql_error_is_explained():
    with pytest.raises(ToolError, match="nope"):
        mcp_mysql_ro.query_ro("SELECT nope FROM information_schema.TABLES")


def test_account_cannot_write_even_without_the_guard(monkeypatch):
    """Le compte garantit la lecture seule : l'analyse retirée, l'écriture échoue encore."""
    monkeypatch.setattr(mcp_mysql_ro, "read_only_sql", lambda sql, **_: sql)
    with pytest.raises(ToolError, match="denied|READ ONLY"):
        mcp_mysql_ro.query_ro("CREATE TABLE sakila.intrus (id INT)")


def test_show_grants_answers():
    grants = str(mcp_mysql_ro.query_ro("SHOW GRANTS"))
    assert "SELECT, SHOW VIEW" in grants
    assert "INSERT" not in grants
