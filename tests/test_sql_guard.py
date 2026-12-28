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
