"""Le serveur refuse avant même d'ouvrir une connexion à la base."""
import pytest

import mcp_mysql_ro


@pytest.mark.parametrize("sql", [
    "EXPLAIN ANALYZE DELETE FROM film",
    "SELECT * FROM film FOR UPDATE",
])
def test_refused_query_never_reaches_the_database(monkeypatch, sql):
    connections = []
    monkeypatch.setattr(mcp_mysql_ro.pymysql, "connect", lambda **kwargs: connections.append(kwargs))
    with pytest.raises(ValueError):
        mcp_mysql_ro.query_ro(sql)
    assert connections == []
