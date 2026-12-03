"""Одноразовая безопасная миграция старого динамического списка тегов."""

if __package__:
    from .parser import setup_db
else:
    from parser import setup_db


def main():
    conn = setup_db()
    try:
        count = conn.execute("SELECT COUNT(*) FROM Tags").fetchone()[0]
        links = conn.execute("SELECT COUNT(*) FROM Location_Tags").fetchone()[0]
        print(f"Справочник в БД: {count} фиксированных тегов.")
        print(f"Существующих назначений тегов: {links}.")
        print("Старые связи очищены при необходимости.")
        print("Следующий шаг: python -m scripts.ai_builder")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
