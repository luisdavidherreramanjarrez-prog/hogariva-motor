"""Lectura de las tablas de datos de n8n (Candidatos, Productos publicados...) buscándolas por nombre."""
import os
import psycopg


def conectar():
    return psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), dbname=os.environ.get("N8N_BASE", "n8n"),
                           user=os.environ.get("PG_USUARIO", "hogariva"), password=os.environ.get("PG_CLAVE", ""),
                           port=int(os.environ.get("PG_PUERTO", "5432")), autocommit=True)


def filas(db, nombre, donde="TRUE", params=(), limite=500):
    t = db.execute("SELECT id FROM data_table WHERE name = %s", (nombre,)).fetchone()
    if not t:
        return []
    cur = db.execute(f'SELECT * FROM "data_table_user_{t[0]}" WHERE {donde} ORDER BY id DESC LIMIT {int(limite)}', params)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
