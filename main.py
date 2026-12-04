import logging
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from typing import List

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scripts.parser import get_db_path, setup_db


logger = logging.getLogger(name)
PIPELINE_INTERVAL_SECONDS = 12 * 60


def run_pipeline_periodically(stop_event: threading.Event) -> None:
    try:
        # Selenium загружается внутри фонового потока, а не при импорте API.
        from scripts.run_pipeline import main as execute_pipeline
    except Exception:
        logger.exception("Не удалось импортировать пайплайн. Проверьте зависимости requirements.txt.")
        return

    while not stop_event.is_set():
        cycle_started = time.monotonic()
        try:
            execute_pipeline()
        except Exception:
            logger.exception("Ошибка выполнения фонового пайплайна.")

        delay = max(0, PIPELINE_INTERVAL_SECONDS - (time.monotonic() - cycle_started))
        if stop_event.wait(delay):
            break


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Инициализируем БД и фиксированный каталог до запуска API и фонового парсера.
    db_connection = setup_db()
    db_connection.close()

    stop_event = threading.Event()
    worker = threading.Thread(
        target=run_pipeline_periodically,
        args=(stop_event,),
        name="data-pipeline",
        daemon=True,
    )
    worker.start()
    try:
        yield
    finally:
        stop_event.set()
        worker.join(timeout=5)
        if worker.is_alive():
            logger.warning("Фоновый пайплайн продолжает работу после остановки приложения.")


app = FastAPI(lifespan=lifespan)


class SearchRequest(BaseModel):
    query: str = ""
    visited: str = ""
    categories: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    sortBy: str = "rating"


def get_db_data():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT l.id, l.title, l.category, l.address, l.ai_summary, l.maps_url, l.rating,
               GROUP_CONCAT(t.name) as tags
        FROM Locations l
        LEFT JOIN Location_Tags lt ON l.id = lt.location_id
        LEFT JOIN Tags t ON lt.tag_id = t.id
        WHERE l.ai_summary IS NOT NULL
        GROUP BY l.id
    """)
    rows = cursor.fetchall()
    conn.close()

    places = []
    for row in rows:
        try:
            rating_val = float(row["rating"]) if row["rating"] is not None else 5.0
        except ValueError:
            rating_val = 5.0

        places.append({
            "id": row["id"],
            "title": row["title"],
            "city": "Москва",
            "category": row["category"],
            "address": row["address"],
            "desc": row["ai_summary"],
            "rating": rating_val,
            "maps_url": row["maps_url"],
            "tags": row["tags"].split(",") if row["tags"] else []
        })
    return places


def levenshtein(a: str, b: str) -> int:
    if not a: return len(b)
    if not b: return len(a)
    matrix = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1): matrix[i][0] = i
    for j in range(len(b) + 1): matrix[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            matrix[i][j] = min(matrix[i - 1][j] + 1, matrix[i][j - 1] + 1, matrix[i - 1][j - 1] + cost)
    return matrix[len(a)][len(b)]


def is_fuzzy_match(query: str, text: str) -> bool:
    if not query: return True
    if query in text: return True

    words = [text] + text.split()
    max_typos = 1 if len(query) <= 4 else 2

    for word in words:
        if len(query) > 2:
            prefix = word[:len(query)]
            if levenshtein(query, prefix) <= max_typos:
                return True
    return False


@app.post("/api/search")
def search_places(req: SearchRequest):
    places = get_db_data()

    query = req.query.strip().lower()
    visited_list = [v.strip().lower() for v in req.visited.split(',') if v.strip()]

    search_triggered_tags = set()
    exact_match_ids = set()

    # Поиск опечаток работает сразу здесь (для выдачи карточек)
    if query:
        for item in places:
            if is_fuzzy_match(query, item["title"].lower()):
                exact_match_ids.add(item["id"])
                if item["tags"]:
                    search_triggered_tags.update(item["tags"])

    scored_items = []
    for item in places:
        score = 0
        match_type = 'none'
        shared_tags_count = 0

        if item["id"] in exact_match_ids:
            score = 1000
            match_type = 'exact'
        elif query:
            if item["tags"]:
                for t in item["tags"]:
                    if t in search_triggered_tags:
                        shared_tags_count += 1

            if shared_tags_count > 0:
                score = shared_tags_count * 10
                match_type = 'similar'
            elif (item.get("city") and is_fuzzy_match(query, item["city"].lower())) or is_fuzzy_match(query, item[
                "title"].lower()):
                score = 50
                match_type = 'exact'
        else:
            score = 50
            match_type = 'regular'

        # Фильтры
        if any(is_fuzzy_match(v, item["title"].lower()) for v in visited_list):
            score = 0
        if req.categories and item["category"] not in req.categories:
            score = 0
        if req.tags:
            if not item["tags"] or not any(t in item["tags"] for t in req.tags):
                score = 0

        if score > 0:
            item["score"] = score
            item["matchType"] = match_type
            item["sharedTagsCount"] = shared_tags_count
            scored_items.append(item)

    if req.sortBy == 'rating':
        scored_items.sort(key=lambda x: x.get("rating", 5.0), reverse=True)
    elif req.sortBy == 'name':
        scored_items.sort(key=lambda x: x["title"])

    scored_items.sort(key=lambda x: x["score"], reverse=True)
    return scored_items


@app.get("/api/tags")
def get_tags():
    """Возвращает теги, назначенные хотя бы одной доступной для поиска локации."""
    conn = sqlite3.connect(get_db_path())
    try:
        rows = conn.execute(
            """
            SELECT t.name
            FROM Tags AS t
            WHERE EXISTS (
                SELECT 1
                FROM Location_Tags AS lt
                JOIN Locations AS l ON l.id = lt.location_id
                WHERE lt.tag_id = t.id
                  AND l.ai_summary IS NOT NULL
            )
            ORDER BY t.id
            """
        ).fetchall()
        return [row[0] for row in rows]
    finally:
        conn.close()


app.mount("/", StaticFiles(directory="static", html=True), name="static")


if name == "main":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)