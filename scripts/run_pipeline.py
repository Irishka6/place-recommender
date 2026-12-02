import parser
import selenium_parser
import ai_builder


def main():
    print("=== ЭТАП 1: СБОР ЛОКАЦИЙ ЧЕРЕЗ API 2GIS ===")
    parser.main()

    print("\n=== ЭТАП 2: ПАРСИНГ ОТЗЫВОВ И РЕЙТИНГОВ (SELENIUM) ===")
    selenium_parser.main()

    print("\n=== ЭТАП 3: ИИ-ГЕНЕРАЦИЯ ВЫЖИМОК И ТЕГОВ (GIGACHAT) ===")
    ai_builder.main()

    print("\n=== ОФЛАЙН-ФАЗА ПОДГОТОВКИ БАЗЫ ПОЛНОСТЬЮ ЗАВЕРШЕНА ===")


if __name__ == "__main__":
    main()