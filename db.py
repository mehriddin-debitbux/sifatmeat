"""PostgreSQL билан уланиш ва созламалар."""
import configparser
import os

import psycopg
from psycopg.rows import dict_row

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE, "config.ini")


def cfg():
    c = configparser.ConfigParser()
    c.read(CONFIG_PATH, encoding="utf-8")
    return c


def _params(dbname=None):
    c = cfg()["postgres"]
    return dict(
        host=c.get("host", "localhost"),
        port=c.getint("port", 5432),
        user=c.get("user", "postgres"),
        password=c.get("password", ""),
        dbname=dbname or c.get("dbname", "kuy_optom"),
    )


def connect(dbname=None, autocommit=False):
    return psycopg.connect(**_params(dbname), row_factory=dict_row, autocommit=autocommit)


def create_database():
    """Агар база бўлмаса, яратади ва жадвалларни қуради."""
    name = _params()["dbname"]
    with connect("postgres", autocommit=True) as con:
        exists = con.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone()
        if not exists:
            con.execute(f'CREATE DATABASE "{name}" ENCODING \'UTF8\' TEMPLATE template0')
            print(f"База яратилди: {name}")
        else:
            print(f"База бор: {name}")
    init_schema()


def init_schema():
    with open(os.path.join(BASE, "schema.sql"), encoding="utf-8") as f:
        sql = f.read()
    with connect() as con:
        con.execute(sql)
        con.commit()
        import foydalanuvchi
        foydalanuvchi.tayyorla(con)
