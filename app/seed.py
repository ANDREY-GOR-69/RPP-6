from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app import db
from app.db import (
    DishRow,
    OrderItemRow,
    OrderRow,
    OrderStatus,
    RestaurantRow,
    async_session,
)

RESTAURANTS_DATA: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "Сибирская кухня",
        "г. Новосибирск, Красный проспект, 35",
        [
            ("Пельмени сибирские", "420.00"),
            ("Борщ с пампушками", "360.00"),
            ("Строганина из муксуна", "690.00"),
            ("Котлета по-пожарски", "510.00"),
            ("Уха царская", "440.00"),
            ("Драники со сметаной", "290.00"),
            ("Сырники с брусникой", "310.00"),
            ("Морс облепиховый", "180.00"),
            ("Хлебная корзина", "140.00"),
            ("Медовик домашний", "280.00"),
        ],
    ),
    (
        "Пиццерия Наполи",
        "г. Новосибирск, ул. Ленина, 12",
        [
            ("Пицца Маргарита", "520.00"),
            ("Пицца Пепперони", "640.00"),
            ("Пицца Четыре сыра", "670.00"),
            ("Пицца Дьябола", "660.00"),
            ("Паста Карбонара", "490.00"),
            ("Лазанья Болоньезе", "540.00"),
            ("Салат Цезарь с курицей", "430.00"),
            ("Фокачча с розмарином", "210.00"),
            ("Тирамису классический", "340.00"),
            ("Лимонад цитрусовый", "220.00"),
        ],
    ),
    (
        "Суши-бар Сакура",
        "г. Новосибирск, ул. Кирова, 44",
        [
            ("Ролл Филадельфия", "580.00"),
            ("Ролл Калифорния", "490.00"),
            ("Ролл Дракон", "620.00"),
            ("Запечённый ролл с лососем", "540.00"),
            ("Том Ям с креветками", "560.00"),
            ("Рамен со свининой", "480.00"),
            ("Удон с курицей терияки", "430.00"),
            ("Гёдза со свининой", "370.00"),
            ("Салат Чука", "290.00"),
            ("Моти с манго", "260.00"),
        ],
    ),
    (
        "Бургерная Гриль Хаус",
        "г. Новосибирск, пр. Карла Маркса, 20",
        [
            ("Классический чизбургер", "450.00"),
            ("Двойной бекон бургер", "590.00"),
            ("Бургер с рваной свининой", "540.00"),
            ("Чикен бургер хрустящий", "420.00"),
            ("Картофель фри", "190.00"),
            ("Картофель по-деревенски", "210.00"),
            ("Куриные крылья BBQ", "460.00"),
            ("Луковые кольца", "230.00"),
            ("Молочный коктейль ванильный", "270.00"),
            ("Соус сырный", "70.00"),
        ],
    ),
    (
        "Хинкальная Тбилиси",
        "г. Новосибирск, ул. Гоголя, 18",
        [
            ("Хинкали с говядиной (3 шт.)", "330.00"),
            ("Хинкали со свининой и говядиной (3 шт.)", "320.00"),
            ("Хинкали с сыром (3 шт.)", "300.00"),
            ("Хачапури по-аджарски", "470.00"),
            ("Хачапури по-мегрельски", "490.00"),
            ("Харчо с говядиной", "410.00"),
            ("Шашлык из свиной шеи", "580.00"),
            ("Овощи на мангале", "350.00"),
            ("Салат по-грузински с орехами", "380.00"),
            ("Лимонад тархун", "200.00"),
        ],
    ),
]

CUSTOMER_NAMES = [
    "Алексей Иванов",
    "Мария Петрова",
    "Дмитрий Сидоров",
    "Екатерина Смирнова",
    "Иван Кузнецов",
    "Ольга Соколова",
    "Сергей Морозов",
    "Анна Волкова",
    "Павел Новиков",
    "Наталья Фёдорова",
]

DELIVERY_ADDRESSES = [
    "ул. Блюхера, д. 32, кв. 14",
    "пр. Карла Маркса, д. 20, корп. 5",
    "ул. Ватутина, д. 17, кв. 88",
    "Красный проспект, д. 79, кв. 41",
    "ул. Геодезическая, д. 9, кв. 5",
    "ул. Немировича-Данченко, д. 136, кв. 22",
    "ул. Титова, д. 11, кв. 63",
    "ул. Советская, д. 52, кв. 9",
]

CANCEL_REASONS = [
    "Клиент передумал оформлять заказ",
    "Указан неверный адрес доставки",
    "Слишком долгое время ожидания приготовления",
    "Ошибочно выбраны не те блюда",
    "Изменились планы, заказ больше не актуален",
]


async def seed() -> None:
    await db.create_tables()

    async with async_session() as session:
        existing_restaurants = await session.scalar(
            select(func.count()).select_from(RestaurantRow)
        )
        if existing_restaurants and existing_restaurants > 0:
            print(
                f"База данных уже содержит данные ({existing_restaurants} ресторанов). "
                "Повторное заполнение пропущено."
            )
            return

        restaurants: list[RestaurantRow] = []
        dishes_by_restaurant: dict[int, list[DishRow]] = {}

        for name, address, menu in RESTAURANTS_DATA:
            restaurant = RestaurantRow(name=name, address=address)
            session.add(restaurant)
            await session.flush()
            restaurants.append(restaurant)

            restaurant_dishes: list[DishRow] = []
            for dish_name, price_str in menu:
                dish = DishRow(
                    restaurant_id=restaurant.id,
                    name=dish_name,
                    price=Decimal(price_str),
                )
                session.add(dish)
                restaurant_dishes.append(dish)
            await session.flush()
            dishes_by_restaurant[restaurant.id] = restaurant_dishes

        rng = random.Random(42)
        statuses = [
            OrderStatus.CREATED,
            OrderStatus.ACCEPTED,
            OrderStatus.READY,
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ]
        # Ровно по 20 заказов каждого состояния (всего 100 заказов)
        order_statuses: list[OrderStatus] = []
        for st in statuses:
            order_statuses.extend([st] * 20)
        rng.shuffle(order_statuses)

        base_time = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)

        for idx, status in enumerate(order_statuses):
            restaurant = restaurants[idx % len(restaurants)]
            menu = dishes_by_restaurant[restaurant.id]
            items_count = rng.randint(1, 5)
            chosen_dishes = rng.sample(menu, k=items_count)

            item_specs: list[tuple[DishRow, int]] = []
            total = Decimal("0.00")
            for dish in chosen_dishes:
                qty = rng.randint(1, 4)
                item_specs.append((dish, qty))
                total += dish.price * qty

            cancel_reason = (
                rng.choice(CANCEL_REASONS) if status == OrderStatus.CANCELLED else None
            )

            order = OrderRow(
                restaurant_id=restaurant.id,
                customer_name=rng.choice(CUSTOMER_NAMES),
                delivery_address=rng.choice(DELIVERY_ADDRESSES),
                status=status,
                cancel_reason=cancel_reason,
                total=total,
                created_at=base_time + timedelta(minutes=idx * 15),
            )
            session.add(order)
            await session.flush()

            for dish, qty in item_specs:
                session.add(
                    OrderItemRow(
                        order_id=order.id,
                        dish_id=dish.id,
                        quantity=qty,
                        price=dish.price,
                    )
                )

        await session.commit()
        print("База данных успешно заполнена: 5 ресторанов, 50 блюд, 100 заказов.")


if __name__ == "__main__":
    asyncio.run(seed())
