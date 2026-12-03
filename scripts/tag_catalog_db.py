"""Миграция и защита фиксированного справочника тегов в SQLite."""

import sqlite3
if __package__:
    from .tag_catalog import TAG_CATALOG_VERSION, TAG_ROWS
else:
    from tag_catalog import TAG_CATALOG_VERSION, TAG_ROWS


TRIGGER_NAMES = (
    "tags_block_insert",
    "tags_block_update",
    "tags_block_delete",
)


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})")}


def ensure_tag_catalog(conn: sqlite3.Connection) -> None:
    """Гарантирует, что в Tags лежат ровно 400 неизменяемых тегов.

    При первой миграции очищаются старые связи Location_Tags: они были
    назначены свободно генерируемыми тегами и должны быть пересчитаны ИИ.
    Повторный вызов безопасен и уже корректные связи не затрагивает.
    """
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Tags (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            group_name TEXT NOT NULL DEFAULT ''
        )
        """
    )

    # Совместимость с базой старой версии, где у Tags были только id и name.
    columns = _table_columns(conn, "Tags")
    if "group_name" not in columns:
        conn.execute(
            "ALTER TABLE Tags ADD COLUMN group_name TEXT NOT NULL DEFAULT ''"
        )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Location_Tags (
            location_id INTEGER NOT NULL,
            tag_id INTEGER NOT NULL,
            FOREIGN KEY(location_id) REFERENCES Locations(id),
            FOREIGN KEY(tag_id) REFERENCES Tags(id),
            UNIQUE(location_id, tag_id)
        )
        """
    )

    expected = [
        (tag_id, name, group_name)
        for tag_id, (name, group_name) in enumerate(TAG_ROWS, start=1)
    ]
    actual = conn.execute(
        "SELECT id, name, group_name FROM Tags ORDER BY id"
    ).fetchall()

    if actual != expected:
        # Снимаем защиту только на время штатной миграции.
        for trigger_name in TRIGGER_NAMES:
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger_name}")

        # Старые связи нельзя оставлять: их tag_id относятся к старому словарю.
        conn.execute("DELETE FROM Location_Tags")
        conn.execute("DELETE FROM Tags")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'Tags'")
        conn.executemany(
            "INSERT INTO Tags (id, name, group_name) VALUES (?, ?, ?)",
            expected,
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS App_Metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO App_Metadata (key, value)
            VALUES ('tag_catalog_version', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (TAG_CATALOG_VERSION,),
        )
        conn.commit()

    # После заполнения справочник закрывается от изменений на уровне SQLite.
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS tags_block_insert
        BEFORE INSERT ON Tags
        BEGIN
            SELECT RAISE(ABORT, 'Справочник тегов фиксированный: добавление запрещено');
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS tags_block_update
        BEFORE UPDATE ON Tags
        BEGIN
            SELECT RAISE(ABORT, 'Справочник тегов фиксированный: изменение запрещено');
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS tags_block_delete
        BEFORE DELETE ON Tags
        BEGIN
            SELECT RAISE(ABORT, 'Справочник тегов фиксированный: удаление запрещено');
        END
        """
    )
    conn.commit()


def get_tag_catalog(conn: sqlite3.Connection) -> list[dict]:
    """Возвращает разрешённые теги. ИИ получает именно этот список."""
    rows = conn.execute(
        "SELECT id, name, group_name FROM Tags ORDER BY id"
    ).fetchall()
    return [
        {"id": row[0], "name": row[1], "group": row[2]}
        for row in rows
    ]
