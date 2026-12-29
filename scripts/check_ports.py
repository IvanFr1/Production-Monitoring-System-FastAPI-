import argparse
from ipaddress import IPv4Address

import httpx


def check_port(
    ip: IPv4Address,
    port: int,
    timeout: float,
) -> str:
    """Получает состояние указанного порта контроллера."""

    response = httpx.get(
        f"http://{ip}/sec/",
        params={"pt": port},
        timeout=timeout,
        trust_env=False,
    )

    response.raise_for_status()

    return response.text


def main() -> None:
    """Запускает диагностику порта контроллера."""

    parser = argparse.ArgumentParser(
        description="Проверка порта контроллера ТПА",
    )

    parser.add_argument(
        "ip",
        type=IPv4Address,
        help="IP-адрес контроллера",
    )

    parser.add_argument(
        "port",
        type=int,
        help="Номер порта контроллера",
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=2.0,
        help="Таймаут запроса в секундах",
    )

    args = parser.parse_args()

    if args.port < 0:
        parser.error("Номер порта не может быть отрицательным")

    if args.timeout <= 0:
        parser.error("Таймаут должен быть положительным")

    try:
        result = check_port(
            ip=args.ip,
            port=args.port,
            timeout=args.timeout,
        )

    except httpx.HTTPError as exc:
        parser.exit(
            status=1,
            message=f"Ошибка подключения: {exc}\n",
        )

    print(result)


if __name__ == "__main__":
    main()
