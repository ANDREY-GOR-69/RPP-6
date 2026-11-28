from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select

from app import db, events
from app.db import DishRow, OrderItemRow, OrderRow, OrderStatus, RestaurantRow, async_session


class NotFound(Exception):
    """Сущность не найдена."""


class TransitionNotAllowed(Exception):
    """Переход состояния недопустим в текущем состоянии заказа."""


class OrderValidationError(Exception):
    """Нарушено бизнес-правило оформления или отмены заказа."""


@dataclass(frozen=True)
class OrderItemInputData:
    dish_id: int
    quantity: int


ALLOWED_TRANSITIONS: dict[str, tuple[set[OrderStatus], OrderStatus]] = {
    "accept": ({OrderStatus.CREATED}, OrderStatus.ACCEPTED),
    "mark_ready": ({OrderStatus.ACCEPTED}, OrderStatus.READY),
    "mark_delivered": ({OrderStatus.READY}, OrderStatus.DELIVERED),
    "cancel": ({OrderStatus.CREATED, OrderStatus.ACCEPTED}, OrderStatus.CANCELLED),
}


async def create_order(
    restaurant_id: int,
    customer_name: str,
    delivery_address: str,
    items: list[OrderItemInputData] | list[tuple[int, int]],
) -> OrderRow:
    customer_name_clean = customer_name.strip()
    delivery_address_clean = delivery_address.strip()

    if not customer_name_clean:
        raise OrderValidationError("Имя клиента не может быть пустым")
    if not delivery_address_clean:
        raise OrderValidationError("Адрес доставки не может быть пустым")

    if not (1 <= len(items) <= 10):
        raise OrderValidationError("В заказе должно быть от 1 до 10 позиций")

    normalized_items: list[OrderItemInputData] = []
    seen_dish_ids: set[int] = set()
    for item in items:
        if isinstance(item, OrderItemInputData):
            dish_id, quantity = item.dish_id, item.quantity
        else:
            dish_id, quantity = item

        if not (1 <= quantity <= 20):
            raise OrderValidationError(
                f"Количество порций для блюда {dish_id} должно быть от 1 до 20"
            )
        if dish_id in seen_dish_ids:
            raise OrderValidationError(
                f"Блюдо {dish_id} может входить в заказ только одной позицией"
            )
        seen_dish_ids.add(dish_id)
        normalized_items.append(OrderItemInputData(dish_id=dish_id, quantity=quantity))

    async with async_session() as session:
        restaurant = await session.get(RestaurantRow, restaurant_id)
        if restaurant is None:
            raise NotFound(f"Ресторан {restaurant_id} не найден")

        dish_ids = [item.dish_id for item in normalized_items]
        result = await session.execute(select(DishRow).where(DishRow.id.in_(dish_ids)))
        dishes_by_id = {dish.id: dish for dish in result.scalars().all()}

        for item in normalized_items:
            dish = dishes_by_id.get(item.dish_id)
            if dish is None:
                raise NotFound(f"Блюдо {item.dish_id} не найдено")
            if dish.restaurant_id != restaurant_id:
                raise OrderValidationError(
                    f"Блюдо {item.dish_id} не принадлежит ресторану {restaurant_id}"
                )

        total = Decimal("0.00")
        for item in normalized_items:
            dish = dishes_by_id[item.dish_id]
            total += dish.price * item.quantity

        order = OrderRow(
            restaurant_id=restaurant_id,
            customer_name=customer_name_clean,
            delivery_address=delivery_address_clean,
            status=OrderStatus.CREATED,
            cancel_reason=None,
            total=total,
        )
        session.add(order)
        await session.flush()

        for item in normalized_items:
            dish = dishes_by_id[item.dish_id]
            session.add(
                OrderItemRow(
                    order_id=order.id,
                    dish_id=dish.id,
                    quantity=item.quantity,
                    price=dish.price,
                )
            )

        await session.commit()
        await session.refresh(order)
        return order


async def _transition(
    order_id: int,
    event_name: str,
    cancel_reason: str | None = None,
) -> OrderRow:
    allowed_from, target_status = ALLOWED_TRANSITIONS[event_name]

    async with async_session() as session:
        order = await session.get(OrderRow, order_id)
        if order is None:
            raise NotFound(f"Заказ {order_id} не найден")

        if order.status not in allowed_from:
            raise TransitionNotAllowed(
                f"Событие {event_name} недопустимо в состоянии {order.status.value}"
            )

        order.status = target_status
        if cancel_reason is not None:
            order.cancel_reason = cancel_reason

        await session.commit()
        await session.refresh(order)

    events.publish(events.OrderStatusChanged(order_id=order.id, status=order.status))
    return order


async def accept(order_id: int) -> OrderRow:
    return await _transition(order_id, "accept")


async def mark_ready(order_id: int) -> OrderRow:
    return await _transition(order_id, "mark_ready")


async def mark_delivered(order_id: int) -> OrderRow:
    return await _transition(order_id, "mark_delivered")


async def cancel(order_id: int, reason: str) -> OrderRow:
    reason_clean = reason.strip()
    if not (3 <= len(reason_clean) <= 200):
        raise OrderValidationError(
            "Причина отмены должна содержать от 3 до 200 символов"
        )
    return await _transition(order_id, "cancel", cancel_reason=reason_clean)
