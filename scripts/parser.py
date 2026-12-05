import os
import json
import sqlite3
import requests
from urllib.parse import quote

if __package__:
    from .config import load_config
    from .tag_catalog_db import ensure_tag_catalog
else:
    from config import load_config
    from tag_catalog_db import ensure_tag_catalog

PAGE_SIZE = 10


def get_db_path():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, 'data', 'database.db')


def setup_db():
    db_path = get_db_path()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    conn = sqlite3.connect(db_path, timeout=30)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            category TEXT,
            address TEXT,
            osm_id TEXT,
            gis_id TEXT,
            maps_url TEXT,
            raw_description TEXT,
            comments TEXT,
            ai_summary TEXT,
            rating REAL DEFAULT 5.0
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Tags (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            group_name TEXT NOT NULL DEFAULT ''
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Location_Tags (
            location_id INTEGER,
            tag_id INTEGER,
            FOREIGN KEY(location_id) REFERENCES Locations(id),
            FOREIGN KEY(tag_id) REFERENCES Tags(id),
            UNIQUE(location_id, tag_id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Parser_State (
            category TEXT PRIMARY KEY,
            next_page INTEGER DEFAULT 1
        )
    ''')

    ensure_tag_catalog(conn)
    conn.commit()
    return conn


def get_next_page(cursor, category):
    cursor.execute("SELECT next_page FROM Parser_State WHERE category = ?", (category,))
    row = cursor.fetchone()
    return row[0] if row else 1


def save_next_page(conn, cursor, category, next_page):
    cursor.execute('''
        INSERT INTO Parser_State (category, next_page)
        VALUES (?, ?)
        ON CONFLICT(category) DO UPDATE SET next_page = excluded.next_page
    ''', (category, next_page))
    conn.commit()

def search_2gis_places(category, api_key, page=1):
    """Возвращает (список_мест, успех_запроса)."""
    url = (
        f"https://catalog.api.2gis.com/3.0/items"
        f"?q={quote(category)}&location=37.61556,55.75222&radius=20000"
        f"&page_size={PAGE_SIZE}&page={page}&fields=items.reviews&key={api_key}"
    )
    try:
        response = requests.get(url, timeout=15)
        data = response.json()
        meta = data.get("meta", {})
        meta_code = meta.get("code", response.status_code)

        if response.status_code == 200 and meta_code == 200:
            items = data.get("result", {}).get("items", [])
            return items, True

        # 404 в 2GIS означает, что результаты действительно закончились
        if meta_code == 404 or response.status_code == 404:
            msg = meta.get("error", {}).get("message", "результаты не найдены")
            print(f"    [i] 2GIS ({category}, стр. {page}): {msg}")
            return [], True

        # Любая другая ошибка (лимит ключа, 403, 400 и т.д.) — не сбрасываем страницу
        err = meta.get("error", data)
        print(f"    [!] Ошибка API 2GIS ({category}, стр. {page}): HTTP {response.status_code}, meta {meta_code} -> {err}")
        return [], False
        

    except Exception as e:
        print(f"Ошибка поиска {category} (стр. {page}) в 2GIS: {e}")
        return [], False

    """Возвращает (список_мест, успех_запроса)."""
    url = "https://catalog.api.2gis.com/3.0/items"
    params = {
        "q": category,
        "location": "37.61556,55.75222",
        "radius": 20000,
        "page_size": PAGE_SIZE,
        "page": page,
        "fields": "items.reviews",
        "key": api_key,
    }
    try:
        response = requests.get(url, params=params, timeout=15)
        if response.status_code == 200:
            data = response.json()
            if 'result' in data and 'items' in data['result']:
                return data['result']['items'], True
            return [], True
        elif response.status_code in (400, 404):
            # Выход за предел доступных страниц API 2GIS
            print(f"    [i] Предел страниц для '{category}' (стр. {page}, статус {response.status_code})")
            return [], True
        else:
            print(f"Ошибка API 2GIS ({category}, стр. {page}): статус {response.status_code}")
            return [], False
    except Exception as e:
        print(f"Ошибка поиска {category} (стр. {page}) в 2GIS: {e}")
        return [], False


def main():
    api_key = load_config()["2gis_api_key"]
    conn = setup_db()
    cursor = conn.cursor()
    categories = ['Музей', 'Парк', 'Ресторан', 'Кафе', 'Сквер', 'Усадьба', 'Галерея']

    print("Сбор базовых данных через API 2GIS...\n")

    for category in categories:
        page = get_next_page(cursor, category)
        print(f" -> Категория: {category} (страница {page})")

        places, ok = search_2gis_places(category, api_key, page=page)
        if not ok:
            save_next_page(conn, cursor, category, 1)
            print(f"    [i] Cледующий запуск начнётся со стр. 1")
            continue

        if not places:
            # Локации или лимит страниц закончились — сбрасываем на 1-ю страницу
            save_next_page(conn, cursor, category, 1)
            print(f"    [i] Страницы закончились, следующий запуск начнётся со стр. 1")
            continue

        added_count = 0
        for place in places:
            try:
                gis_id = str(place.get('id', ''))
                if not gis_id:
                    continue

                cursor.execute("SELECT id FROM Locations WHERE gis_id = ?", (gis_id,))
                if cursor.fetchone():
                    continue

                title = place.get('name', 'Без названия')
                address = place.get('address_name', '')
                maps_url = f"https://2gis.ru/moscow/firm/{gis_id}"
                raw_text = f"Данные 2GIS: {json.dumps(place, ensure_ascii=False)}."

                raw_rating = None
                if isinstance(place.get('reviews'), dict):
                    raw_rating = place['reviews'].get('general_rating')
                if raw_rating is None:
                    raw_rating = place.get('rating')

                try:
                    rating = round(float(raw_rating), 2) if raw_rating is not None else None
                except (ValueError, TypeError):
                    rating = None

                cursor.execute('''
                    INSERT INTO Locations (title, category, address, osm_id, gis_id, maps_url, raw_description, comments, rating)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
                ''', (title, category, address, "", gis_id, maps_url, raw_text, rating))

                conn.commit()
                added_count += 1
                rating_str = f"{rating:.2f}" if rating is not None else "подтянет Selenium"
                print(f"    + {title} (Рейтинг: {rating_str})")

            except Exception as e:
                print(f"    [!] Ошибка сохранения места: {e}")
                continue

        # Если пришло меньше PAGE_SIZE мест — это последняя страница, сбрасываем на 1
        next_page = 1 if len(places) < PAGE_SIZE else page + 1
        save_next_page(conn, cursor, category, next_page)
        print(f"    Добавлено новых: {added_count} | Следующая страница: {next_page}")

    conn.close()
    print("\nСбор мест через API 2GIS завершён.")


if __name__ == "__main__":
    main()