"""Private transport state kept separate from the public panel conversation."""
import json
import database


def load(panel_id, owner=None):
    connection = database.connect()
    try:
        query = "SELECT state_json, revision FROM avatar_rooms WHERE panel_id = ?"
        args = (panel_id,)
        if owner is not None:
            query += " AND owner_key = ?"
            args += (owner,)
        row = database.run(connection, query, args).fetchone()
        return (json.loads(row["state_json"]), row["revision"]) if row else None
    finally:
        connection.close()


def save(panel_id, state, owner, revision=None):
    connection = database.connect()
    try:
        if revision is None:
            cursor = database.run(connection, "INSERT INTO avatar_rooms (panel_id, owner_key, state_json) VALUES (?, ?, ?) ON CONFLICT (panel_id) DO NOTHING", (panel_id, owner, json.dumps(state)))
        else:
            cursor = database.run(connection, "UPDATE avatar_rooms SET state_json = ?, revision = revision + 1 WHERE panel_id = ? AND owner_key = ? AND revision = ?", (json.dumps(state), panel_id, owner, revision))
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()
