"""Small persisted envelope around the existing InterviewSession snapshot."""
import json
import database


def load(live_id, owner=None):
    connection = database.connect()
    try:
        query = "SELECT owner_key, state_json, revision FROM live_interviews WHERE live_id = ?"
        args = (live_id,)
        if owner is not None:
            query += " AND owner_key = ?"
            args += (owner,)
        row = database.run(connection, query, args).fetchone()
        return (json.loads(row["state_json"]), row["revision"], row["owner_key"]) if row else None
    finally:
        connection.close()


def save(state, owner, revision=None):
    connection = database.connect()
    try:
        if revision is None:
            cursor = database.run(connection, "INSERT INTO live_interviews (live_id, owner_key, state_json) VALUES (?, ?, ?) ON CONFLICT (live_id) DO NOTHING", (state["id"], owner, json.dumps(state)))
        else:
            cursor = database.run(connection, "UPDATE live_interviews SET state_json = ?, revision = revision + 1 WHERE live_id = ? AND owner_key = ? AND revision = ?", (json.dumps(state), state["id"], owner, revision))
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()


def list_owned(owner):
    connection = database.connect()
    try:
        rows = database.run(connection, "SELECT state_json FROM live_interviews WHERE owner_key = ?", (owner,)).fetchall()
        return sorted([json.loads(row["state_json"]) for row in rows], key=lambda item: item["created_at"], reverse=True)[:20]
    finally:
        connection.close()
