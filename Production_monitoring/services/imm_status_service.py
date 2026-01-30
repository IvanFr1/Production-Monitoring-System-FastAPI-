import requests


def check_imm_status(ip: str, port: int) -> str:
    """
    Проверяет статус ТПА по IP и порту.
    Возвращает:
    - running  → ТПА работает
    - stopped  → ТПА отвечает, но не работает
    - offline  → нет ответа / ошибка
    """
    try:
        url = f"http://{ip}/sec/?pt={port}"
        response = requests.get(url, timeout=2)

        text = response.text.upper()

        if "ON" in text:
            return "running"

        return "stopped"

    except Exception:
        return "offline"
