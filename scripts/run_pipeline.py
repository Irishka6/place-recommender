if __package__:
    from . import ai_builder, parser, selenium_parser
else:
    import ai_builder
    import parser
    import selenium_parser


def main():
    print("=== ЭТАП 1: СБОР ЛОКАЦИЙ ЧЕРЕЗ API 2GIS ===")
    parser.main()

    print("\n=== ЭТАП 2: ПАРСИНГ ОТЗЫВОВ И РЕЙТИНГОВ (SELENIUM) ===")
    selenium_parser.main()

    print("\n=== ЭТАП 3: ИИ-ГЕНЕРАЦИЯ ВЫЖИМОК И НАЗНАЧЕНИЕ ТЕГОВ ИЗ СПРАВОЧНИКА (GIGACHAT) ===")
    ai_builder.main()

    print("\n=== ОФЛАЙН-ФАЗА ПОДГОТОВКИ БАЗЫ ПОЛНОСТЬЮ ЗАВЕРШЕНА ===")


if __name__ == "__main__":
    main()