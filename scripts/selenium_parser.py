import os
import re
import time
import sqlite3

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.edge.options import Options as EdgeOptions

# --- НАСТРОЙКИ ---
BROWSER = "edge"               # "edge", "chrome" или "yandex"
YANDEX_DRIVER_PATH = r"D:\yandexdriver.exe"
HEADLESS = False               # False — видно работу браузера
REPARSE_EMPTY = True           # True — перепарсит места, где раньше записалось "Отзывы скрыты или отсутствуют."


def get_db_path():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, 'data', 'database.db')


def create_driver():
    # Без --disable-gpu, иначе WebGL-карта 2GIS вешает рендерер Edge
    common_args = [
        '--no-sandbox',
        '--disable-dev-shm-usage',
        '--window-size=1366,900',
        '--disable-blink-features=AutomationControlled',
        '--disable-notifications',
    ]

    if BROWSER == "edge":
        options = EdgeOptions()
        options.page_load_strategy = 'eager'  # Не ждём бесконечную прогрузку тайлов карты
        if HEADLESS:
            options.add_argument('--headless=new')
        for arg in common_args:
            options.add_argument(arg)
        options.add_experimental_option('excludeSwitches', ['enable-automation', 'enable-logging'])
        driver = webdriver.Edge(options=options)

    elif BROWSER == "chrome":
        options = ChromeOptions()
        options.page_load_strategy = 'eager'
        if HEADLESS:
            options.add_argument('--headless=new')
        for arg in common_args:
            options.add_argument(arg)
        options.add_experimental_option('excludeSwitches', ['enable-automation', 'enable-logging'])
        driver = webdriver.Chrome(options=options)

    elif BROWSER == "yandex":
        options = ChromeOptions()
        options.page_load_strategy = 'eager'
        if HEADLESS:
            options.add_argument('--headless=new')
        for arg in common_args:
            options.add_argument(arg)
        service = ChromeService(executable_path=YANDEX_DRIVER_PATH)
        driver = webdriver.Chrome(service=service, options=options)

    else:
        raise ValueError(f"Неизвестный браузер: {BROWSER}")

    driver.set_page_load_timeout(20)
    driver.set_script_timeout(15)
    return driver


def click_buttons_js(driver, target_texts):
    """Ищет видимую кнопку по тексту через JS (сначала реальные кнопки, потом div/span) и кликает."""
    js = """
        const targets = arguments[0].map(t => t.toLowerCase());

        function tryClick(selector) {
            const elements = Array.from(document.querySelectorAll(selector));
            for (const el of elements) {
                const rect = el.getBoundingClientRect();
                if (rect.width === 0 || rect.height === 0) continue;

                const style = window.getComputedStyle(el);
                if (style.visibility === 'hidden' || style.display === 'none' || style.opacity === '0') continue;

                const text = (el.innerText || el.textContent || '').trim().toLowerCase();
                if (!text || text.length > 40) continue;

                const exact = targets.find(t => text === t);
                const partial = exact || targets.find(t => text.includes(t));
                if (partial) {
                    const clickable = el.closest('button, a, [role="button"]') || el;
                    clickable.click();
                    return partial;
                }
            }
            return null;
        }

        return tryClick('button, a, [role="button"]') || tryClick('span, div');
    """
    try:
        return driver.execute_script(js, target_texts)
    except Exception:
        return None


def click_close_icons_js(driver):
    """Кликает по крестикам закрытия модальных окон."""
    js = """
        const selectors = [
            "button[aria-label*='Закрыть']",
            "div[aria-label*='Закрыть']",
            "button[title*='Закрыть']",
            "button[aria-label*='Close']"
        ];
        for (const sel of selectors) {
            for (const el of document.querySelectorAll(sel)) {
                const rect = el.getBoundingClientRect();
                if (rect.width > 0 && rect.height > 0) {
                    el.click();
                    return sel;
                }
            }
        }
        return null;
    """
    try:
        return driver.execute_script(js)
    except Exception:
        return None


def close_popups(driver, passes=3):
    """Многопроходное закрытие окон: «Браузер устарел», «Изменили сортировку отзывов» -> «Хорошо» и др."""
    outdated_texts = [
        'Пропустить обновление',
        'Всё равно перейти',
        'Все равно перейти',
        'Перейти на сайт',
        'Продолжить работу',
        'Продолжить без обновления',
    ]

    popup_texts = [
        'Хорошо',
        'Понятно',
        'Принять',
        'Согласен',
        'Продолжить в браузере',
        'Остаться на сайте',
        'Не сейчас',
        'Позже',
        'Нет, спасибо',
        'Закрыть',
    ]

    clicked = click_buttons_js(driver, outdated_texts)
    if clicked:
        print(f"    [окно закрыто]: {clicked}")
        time.sleep(3.0)

    for _ in range(passes):
        clicked_btn = click_buttons_js(driver, popup_texts)
        if clicked_btn:
            print(f"    [окно закрыто]: {clicked_btn}")
            time.sleep(1.0)
            continue

        clicked_icon = click_close_icons_js(driver)
        if clicked_icon:
            print("    [окно закрыто]: крестик")
            time.sleep(0.7)
            continue

        time.sleep(0.6)

    try:
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    except Exception:
        pass


def scroll_reviews_panel(driver):
    """Прокручивает левую панель отзывов 2GIS."""
    js_scroll = """
        const divs = Array.from(document.querySelectorAll('div'));
        for (const el of divs) {
            if (el.scrollHeight > el.clientHeight + 200 && el.clientWidth > 250 && el.clientWidth < 700) {
                el.scrollTop = arguments[0] === 'half' ? el.scrollHeight / 2 : el.scrollHeight;
            }
        }
    """
    try:
        driver.execute_script(js_scroll, 'half')
        time.sleep(1.0)
        driver.execute_script(js_scroll, 'full')
        time.sleep(1.5)
    except Exception:
        pass


def extract_rating_from_page(page_text):
    """Ищет рейтинг формата 4.8 или 4,9 в верхней части страницы 2GIS."""
    lines = [line.strip() for line in page_text.split('\n') if line.strip()]
    for line in lines[:60]:
        if re.fullmatch(r'[1-5][.,]\d{1,2}', line):
            val = float(line.replace(',', '.'))
            if 1.0 <= val <= 5.0:
                return round(val, 2)
    return None


def scrape_2gis_page(driver, gis_id, is_first_page=False):
    """Возвращает (список_отзывов, рейтинг_со_страницы, успех_загрузки)."""
    url = f"https://2gis.ru/moscow/firm/{gis_id}/tab/reviews"
    reviews = []
    scraped_rating = None

    try:
        try:
            driver.get(url)
        except TimeoutException:
            # Если тяжёлые скрипты карты долго грузятся — просто останавливаем их и работаем с тем, что уже на экране
            print("    [i] Карта грузилась слишком долго, останавливаем загрузку и читаем DOM...")
            try:
                driver.execute_script("window.stop();")
            except Exception:
                pass

        # Ждём отрисовки React-интерфейса 2GIS
        time.sleep(4.0 if is_first_page else 2.5)

        close_popups(driver, passes=4 if is_first_page else 2)
        scroll_reviews_panel(driver)

        if click_buttons_js(driver, ['Хорошо', 'Понятно']):
            print("    [окно закрыто после скролла]: Хорошо/Понятно")
            time.sleep(0.8)

        page_text = driver.execute_script("return document.body.innerText;") or ""
        scraped_rating = extract_rating_from_page(page_text)

        stop_phrases = (
            "2гис", "условия", "сортировк", "отзывы", "написать отзыв",
            "по умолчанию", "политика конфиденциальности", "войти",
            "скачать приложение", "проложить маршрут", "показать на карте",
            "ваш браузер устарел", "обновите браузер",
            "по доверию", "подтверждённым посещением", "по актуальности"
        )

        for line in page_text.split('\n'):
            text = line.strip()
            low = text.lower()
            real_words = [w for w in text.split() if any(c.isalpha() for c in w)]

            if len(real_words) >= 9 and not any(bad in low for bad in stop_phrases):
                if text not in reviews:
                    reviews.append(text)
                if len(reviews) == 3:
                    break

        return reviews, scraped_rating, True

    except Exception as e:
        print(f"    [!] Ошибка Selenium для {gis_id}: {e}")
        return [], None, False


def main():
    conn = sqlite3.connect(get_db_path())
    cursor = conn.cursor()

    if REPARSE_EMPTY:
        cursor.execute("""
            SELECT id, title, gis_id, rating
            FROM Locations
            WHERE comments IS NULL OR comments = '' OR comments = 'Отзывы скрыты или отсутствуют.'
        """)
    else:
        cursor.execute("""
            SELECT id, title, gis_id, rating
            FROM Locations
            WHERE comments IS NULL OR comments = ''
        """)

    rows = cursor.fetchall()

    if not rows:
        print("У всех локаций в базе уже есть отзывы!")
        conn.close()
        return

    print(f"Найдено локаций для парсинга отзывов: {len(rows)}")
    print(f"Запускаем Selenium ({BROWSER})...\n")

    try:
        driver = create_driver()
    except Exception as e:
        print(f"[ОШИБКА ЗАПУСКА SELENIUM]: {e}")
        conn.close()
        return

    try:
        for idx, (row_id, title, gis_id, current_rating) in enumerate(rows):
            print(f" -> Парсинг: {title} ({gis_id})...")
            reviews, page_rating, ok = scrape_2gis_page(driver, gis_id, is_first_page=(idx == 0))

            if not ok:
                print("    [!] Пропуск сохранения из-за ошибки (повторится при следующем запуске)")
                continue

            comments_text = ' | '.join(reviews) if reviews else "Отзывы скрыты или отсутствуют."

            final_rating = (
                current_rating if current_rating is not None
                else (page_rating if page_rating is not None else 5.00)
            )
            final_rating = round(float(final_rating), 2)

            cursor.execute(
                "UPDATE Locations SET comments = ?, rating = ? WHERE id = ?",
                (comments_text, final_rating, row_id)
            )
            conn.commit()
            print(f"    + Отзывов: {len(reviews)} | Рейтинг: {final_rating:.2f}")
    finally:
        driver.quit()
        conn.close()

    print("\nПарсинг отзывов через Selenium завершён!")


if __name__ == "__main__":
    main()