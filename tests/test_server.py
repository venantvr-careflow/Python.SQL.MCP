"""Ce que l'agent reçoit : un refus expliqué, avant même d'ouvrir une connexion à la base."""
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import mcp_mysql_ro


@pytest.mark.parametrize("sql", [
    "EXPLAIN ANALYZE DELETE FROM film",
    "SELECT * FROM film FOR UPDATE",
])
def test_refused_query_never_reaches_the_database(monkeypatch, sql):
    connections = []
    monkeypatch.setattr(mcp_mysql_ro.pymysql, "connect", lambda **kwargs: connections.append(kwargs))
    # Avec le SDK mcp 2, seul le texte d'une ToolError parvient à l'agent.
    with pytest.raises(ToolError, match="Lecture seule"):
        mcp_mysql_ro.query_ro(sql)
    assert connections == []


def test_unreachable_database_is_explained_without_the_password(monkeypatch):
    monkeypatch.setenv("DB_PORT", "1")
    monkeypatch.setenv("DB_RO_USER", "agent_ro")
    monkeypatch.setenv("DB_RO_PASS", "mot-de-passe-secret")
    with pytest.raises(ToolError) as refusal:
        mcp_mysql_ro.query_ro("SELECT 1")
    assert "MySQL" in str(refusal.value)
    assert "mot-de-passe-secret" not in str(refusal.value)
