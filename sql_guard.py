"""Garde-fou de lecture seule, fondé sur la grammaire SQL et non sur des mots-clés."""
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

DIALECT = "mysql"
SIDE_EFFECTS = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock)


def read_only_sql(sql: str) -> str:
    """Analyse la requête et renvoie le SQL à exécuter, ou lève ValueError.

    Le SQL renvoyé est réécrit depuis l'arbre : ce qui est exécuté est ce qui a été examiné.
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
    return statement.sql(dialect=DIALECT)


def _is_read(statement: exp.Expression) -> bool:
    if isinstance(statement, exp.Describe):  # EXPLAIN et DESCRIBE
        return isinstance(statement.this, (exp.Query, exp.Table))
    return isinstance(statement, (exp.Query, exp.Show))
