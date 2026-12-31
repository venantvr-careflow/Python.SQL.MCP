"""Le garde-fou juge la structure de la requête, pas ses premiers mots."""
import re
from pathlib import Path

import pytest

from sql_guard import read_only_sql


@pytest.mark.parametrize("sql", [
    "SELECT title FROM film",
    "SELECT ';' AS separateur",
    "SELECT 'DROP TABLE film' AS texte",
    "WITH f AS (SELECT * FROM film) SELECT COUNT(*) FROM f",
    "(SELECT 1) UNION ALL (SELECT 2)",
    "SHOW TABLES",
    "SHOW CREATE TABLE film",
    "DESCRIBE film",
    "EXPLAIN SELECT * FROM film",
    "EXPLAIN FORMAT=TREE SELECT * FROM film",
    "EXPLAIN ANALYZE SELECT * FROM film",
])
def test_reading_is_accepted(sql):
    assert read_only_sql(sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM film",
    "DROP TABLE film",
    "SET @a = 1",
    "CALL rewards_report(1, 1, @n)",
    "WITH f AS (SELECT 1) DELETE FROM film",
    "EXPLAIN ANALYZE DELETE FROM film",
    "EXPLAIN UPDATE film SET title = 'x'",
])
def test_writing_or_running_is_refused(sql):
    with pytest.raises(ValueError):
        read_only_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM film FOR UPDATE",
    "SELECT * FROM film LOCK IN SHARE MODE",
    "SELECT * FROM (SELECT * FROM film FOR UPDATE) AS f",
    "SELECT title INTO @t FROM film",
    "SELECT * FROM film INTO OUTFILE '/tmp/film.csv'",
    "SELECT 1--1 INTO OUTFILE '/tmp/x'",
])
def test_select_with_a_side_effect_is_refused(sql):
    with pytest.raises(ValueError):
        read_only_sql(sql)


@pytest.mark.parametrize("sql", ["SELECT 1; DROP TABLE film", "SELECT 1; SELECT 2"])
def test_several_statements_are_refused(sql):
    with pytest.raises(ValueError):
        read_only_sql(sql)


@pytest.mark.parametrize("sql", ["", " ; ", "SELECT FROM WHERE", "SELECT 'ouvert"])
def test_unreadable_sql_is_refused(sql):
    with pytest.raises(ValueError):
        read_only_sql(sql)


@pytest.mark.parametrize("sql", [
    # MySQL exécute les deux premiers, l'analyseur n'y voit que des commentaires.
    "SELECT 1 /*! INTO OUTFILE '/tmp/x' */",
    "SELECT 1 /*!50000 INTO OUTFILE '/tmp/x' */",
    "SELECT 1 -- note",
    "SELECT 1 # note",
])
def test_comments_are_refused(sql):
    with pytest.raises(ValueError, match="ommentaire"):
        read_only_sql(sql)


def test_executable_comment_alone_is_refused():
    with pytest.raises(ValueError):
        read_only_sql("/*!50000 DROP TABLE film */")


def test_final_semicolon_is_accepted():
    assert read_only_sql("SELECT 1;") == "SELECT 1"


def test_readme_query_keeps_its_optimizer_hint():
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    query = next(q for q in re.findall(r"```sql\n(.*?)```", readme, re.S) if "JOIN_ORDER" in q)
    result = read_only_sql(query)
    assert "/*+ JOIN_ORDER(c, fc, i, r, p) INDEX(p fk_payment_rental) */" in result


@pytest.mark.parametrize("hint", [
    "MAX_EXECUTION_TIME(60000)",
    "max_execution_time(60000)",
    "INDEX(film idx_title) MAX_EXECUTION_TIME(60000)",
    "SET_VAR(sort_buffer_size = 4000000000)",
    "SET_VAR(sort_buffer_size = 16M) INDEX(film idx_title)",
    "RESOURCE_GROUP(batch)",
])
def test_hint_that_lifts_a_limit_is_refused(hint):
    """MySQL donne la priorité à l'indication sur la limite de 3 s posée par la session."""
    with pytest.raises(ValueError, match="limite"):
        read_only_sql(f"SELECT /*+ {hint} */ title FROM film")
    with pytest.raises(ValueError, match="limite"):
        read_only_sql(f"SELECT * FROM (SELECT /*+ {hint} */ title FROM film) AS f")


@pytest.mark.parametrize(("sql", "expected"), [
    ("SELECT title FROM film", "SELECT title FROM film LIMIT 100"),
    ("SELECT title FROM film LIMIT 5", "SELECT title FROM film LIMIT 5"),
    ("SELECT title FROM film LIMIT 5000", "SELECT title FROM film LIMIT 100"),
    ("SELECT title FROM film LIMIT 10, 5000", "SELECT title FROM film LIMIT 100 OFFSET 10"),
    ("SELECT 1 UNION ALL SELECT 2", "SELECT 1 UNION ALL SELECT 2 LIMIT 100"),
    ("(SELECT 1) UNION ALL (SELECT 2)", "(SELECT 1) UNION ALL (SELECT 2) LIMIT 100"),
    ("SELECT * FROM (SELECT * FROM film LIMIT 5000) AS f", "SELECT * FROM (SELECT * FROM film LIMIT 5000) AS f LIMIT 100"),
    ("EXPLAIN SELECT * FROM film", "DESCRIBE SELECT * FROM film"),
    ("SHOW TABLES", "SHOW TABLES"),
])
def test_row_limit_is_written_in_the_query(sql, expected):
    """La base s'arrête d'elle-même : sans LIMIT, tout le résultat traverse le réseau."""
    assert read_only_sql(sql, max_rows=100) == expected


@pytest.mark.parametrize("sql", ["SHOW GRANTS", "SHOW GRANTS FOR CURRENT_USER"])
def test_show_grants_stays_valid_sql(sql):
    assert read_only_sql(sql) == "SHOW GRANTS"
