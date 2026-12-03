import json
import os


def load_config():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config_path = os.path.join(base_dir, "config.json")

    try:
        with open(config_path, encoding="utf-8") as config_file:
            config = json.load(config_file)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"Не найден {config_path}. Создайте config.json по образцу config.example.json."
        ) from error

    if not isinstance(config, dict):
        raise ValueError("config.json должен содержать JSON-объект.")

    required_keys = ("2gis_api_key", "gigachat_credentials")
    missing_keys = [
        key for key in required_keys
        if not isinstance(config.get(key), str) or not config[key].strip()
    ]
    if missing_keys:
        raise ValueError(
            f"Заполните обязательные поля в config.json: {', '.join(missing_keys)}."
        )

    return config
