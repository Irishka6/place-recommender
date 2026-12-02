import os
import json
import sqlite3
import requests

API_KEY = "56570d62-1a63-427a-b4df-4786d2df927d"


def get_db_path():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, 'data', 'database.db')


def setup_db():
    db_path = get_db_path()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    conn = sqlite3.connect(db_path)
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
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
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

    conn.commit()
    return conn


def search_2gis_places(category, api_key=API_KEY):
    url = (
        f"https://catalog.api.2gis.com/3.0/items"
        f"?q={category}&location=37.61556,55.75222&radius=20000&page_size=10"
        f"&fields=items.reviews&key={api_key}"
    )
    try:
        response = requests.get(url, timeout=15)
        if response.status_code == 200:
            data = response.json()
            if 'result' in data and 'items' in data['result']:
                return data['result']['items']
        else:
            print(f"Ошибка API 2GIS ({category}): статус {response.status_code}")
    except Exception as e:
        print(f"Ошибка поиска {category} в 2GIS: {e}")
    return []


def main():
    conn = setup_db()
    cursor = conn.cursor()
    categories = ['Музей', 'Парк', 'Ресторан', 'Кафе', 'Сквер', 'Усадьба', 'Галерея']

    print("Сбор базовых данных через API 2GIS...\n")

    for category in categories:
        print(f" -> Категория: {category}")
        places = search_2gis_places(category)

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

                # Извлекаем рейтинг из API (если есть) и округляем до 2 знаков
                raw_rating = None
                if isinstance(place.get('reviews'), dict):
                    raw_rating = place['reviews'].get('general_rating')
                if raw_rating is None:
                    raw_rating = place.get('rating')

                try:
                    rating = round(float(raw_rating), 2) if raw_rating is not None else None
                except (ValueError, TypeError):
                    rating = None

                # comments оставляем NULL — их заполнит selenium_parser.py
                cursor.execute('''
                    INSERT INTO Locations (title, category, address, osm_id, gis_id, maps_url, raw_description, comments, rating)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
                ''', (title, category, address, "", gis_id, maps_url, raw_text, rating))

                conn.commit()
                rating_str = f"{rating:.2f}" if rating is not None else "подтянет Selenium"
                print(f"    + {title} (Рейтинг: {rating_str})")

            except Exception as e:
                print(f"    [!] Ошибка сохранения места: {e}")
                continue

    conn.close()
    print("\nСбор мест через API 2GIS завершён.")


if __name__ == "__main__":
    main()