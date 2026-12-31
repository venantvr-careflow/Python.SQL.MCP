"""Garde-fou de lecture seule, fondé sur la grammaire SQL et non sur des mots-clés."""
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

DIALECT = "mysql"
SIDE_EFFECTS = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock)
# Ces indications l'emportent sur les limites de la session : durée, mémoire, priorité.
LIMIT_LIFTING_HINTS = re.compile(r"\b(MAX_EXECUTION_TIME|SET_VAR|RESOURCE_GROUP)\b", re.IGNORECASE)


def read_only_sql(sql: str, max_rows: int | None = None) -> str:
    """Analyse la requête et renvoie le SQL à exécuter, ou lève ValueError.

    Le SQL renvoyé est réécrit depuis l'arbre : ce qui est exécuté est ce qui a été examiné.
    Avec max_rows, un SELECT porte toujours un LIMIT, pour que la base s'arrête d'elle-même.
    """
    try:
        tokens = sqlglot.tokenize(sql, read=DIALECT)
        statements = sqlglot.parse(sql, read=DIALECT)
    except SqlglotError as error:
        raise ValueError("Requête SQL illisible.") from error

    # MySQL exécute le contenu de « /*! ... */ », que l'analyseur prend pour un commentaire.
    # Les indications d'optimisation « /*+ ... */ » restent permises.
    if any(token.comments for token in tokens if token.token_type != TokenType.HINT):
        raise ValueError("Commentaires SQL refusés.")
    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Une seule requête à la fois.")

    statement = statements[0]
    if not _is_read(statement) or statement.find(*SIDE_EFFECTS):
        raise ValueError("Lecture seule : SELECT, SHOW, EXPLAIN ou DESCRIBE, sans effet de bord.")
    if any(LIMIT_LIFTING_HINTS.search(hint.sql(dialect=DIALECT)) for hint in statement.find_all(exp.Hint)):
        raise ValueError("Indication refusée : elle lèverait une limite de durée ou de mémoire.")

    if isinstance(statement, exp.Show) and statement.name == "GRANTS" and _is_current_user(statement):
        return "SHOW GRANTS"  # sqlglot écrirait « SHOW GRANTS FOR », que MySQL refuse
    if max_rows is not None and isinstance(statement, exp.Query):
        _limit_rows(statement, max_rows)
    return statement.sql(dialect=DIALECT)


def _limit_rows(query: exp.Query, max_rows: int) -> None:
    limit = query.args.get("limit")
    asked = limit.expression if isinstance(limit, exp.Limit) else None
    if isinstance(asked, exp.Literal) and asked.is_int and int(asked.this) <= max_rows:
        return
    query.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))


def _is_current_user(show: exp.Show) -> bool:
    target = show.args.get("target")
    return target is None or target.name.upper() == "CURRENT_USER"


def _is_read(statement: exp.Expression) -> bool:
    if isinstance(statement, exp.Describe):  # EXPLAIN et DESCRIBE
        return isinstance(statement.this, (exp.Query, exp.Table))
    return isinstance(statement, (exp.Query, exp.Show))
