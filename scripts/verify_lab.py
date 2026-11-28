"""Автоматическая проверка GraphQL-запросов и мутаций (Разделы IV и VII)."""

from __future__ import annotations

import json
import sys
import urllib.request

URL = "http://localhost:8000/graphql"


def gql(query: str, variables: dict | None = None) -> dict:
    payload = {"query": query}
    if variables is not None:
        payload["variables"] = variables
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pretty(title: str, obj: dict) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main() -> None:
    # Задача 7.1.1: заказ по ID со всеми связанными данными
    res = gql(
        """
        query OrderFull($id: ID!) {
          order(id: $id) {
            id status total createdAt customerName deliveryAddress cancelReason
            restaurant { id name address dishes { id name price } }
            items { quantity price amount dish { id name price } }
          }
        }
        """,
        {"id": "1"},
    )
    pretty("7.1.1 Заказ по ID со всеми связанными данными", res)

    # Задача 7.1.2: заказы в состоянии ACCEPTED
    res = gql(
        """
        query AcceptedOrders {
          orders(status: ACCEPTED) {
            id status total customerName
            restaurant { name }
          }
        }
        """
    )
    print(f"\n=== 7.1.2 Заказы в состоянии ACCEPTED (всего: {len(res['data']['orders'])}) ===")
    print(json.dumps(res["data"]["orders"][:2], ensure_ascii=False, indent=2))

    # Задача 7.2.1: createOrder -> acceptOrder -> markOrderReady -> markOrderDelivered
    created = gql(
        """
        mutation CreateOrder($input: CreateOrderInput!) {
          createOrder(input: $input) {
            id status total customerName deliveryAddress
            items { quantity price amount dish { name } }
          }
        }
        """,
        {
            "input": {
                "restaurantId": "1",
                "customerName": "Андрей Горшков",
                "deliveryAddress": "пр. Карла Маркса, д. 20",
                "items": [
                    {"dishId": "1", "quantity": 2},
                    {"dishId": "2", "quantity": 1},
                ],
            }
        },
    )
    pretty("7.2.1 Создание заказа (createOrder)", created)
    new_id = created["data"]["createOrder"]["id"]

    for op_name, field in [
        ("Принятие заказа (acceptOrder)", "acceptOrder"),
        ("Готовность заказа (markOrderReady)", "markOrderReady"),
        ("Доставка заказа (markOrderDelivered)", "markOrderDelivered"),
    ]:
        step = gql(f'mutation {{ {field}(id: "{new_id}") {{ id status }} }}')
        pretty(f"7.2.1 {op_name}", step)

    # Задача 7.2.2: блюдо другого ресторана -> VALIDATION_ERROR
    wrong_dish = gql(
        """
        mutation {
          createOrder(input: {
            restaurantId: "1",
            customerName: "Андрей Горшков",
            deliveryAddress: "пр. Карла Маркса, д. 20",
            items: [{ dishId: "11", quantity: 1 }]
          }) { id status }
        }
        """
    )
    pretty("7.2.2 Ошибка VALIDATION_ERROR (блюдо другого ресторана)", wrong_dish)

    # Задача 7.2.3: недопустимый переход -> TRANSITION_NOT_ALLOWED + проверка order
    cancelled_list = gql('query { orders(status: CANCELLED) { id status } }')
    cancelled_id = cancelled_list["data"]["orders"][0]["id"]
    bad_transition = gql(f'mutation {{ acceptOrder(id: "{cancelled_id}") {{ id status }} }}')
    pretty("7.2.3 Ошибка TRANSITION_NOT_ALLOWED", bad_transition)
    check_order = gql(f'query {{ order(id: "{cancelled_id}") {{ id status cancelReason }} }}')
    pretty("7.2.3 Проверка неизменности состояния", check_order)

    # Задача 7.2.4: несуществующий ID -> NOT_FOUND
    not_found = gql('mutation { acceptOrder(id: "99999") { id status } }')
    pretty("7.2.4 Ошибка NOT_FOUND", not_found)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Ошибка подключения к {URL}: {exc}", file=sys.stderr)
        sys.exit(1)
