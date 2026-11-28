import logging
import os
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal

import strawberry
from graphql import GraphQLError
from strawberry.dataloader import DataLoader
from strawberry.types import Info

from app import db, events, services

log = logging.getLogger(__name__)

# По умолчанию DataLoader включён (Задача 4.2).
# Для воспроизведения проблемы N+1 (Задача 4.1) можно задать USE_DATALOADERS=false.
USE_DATALOADERS = os.getenv("USE_DATALOADERS", "true").lower() in ("1", "true", "yes")

OrderStatus = strawberry.enum(db.OrderStatus)

FINAL_STATES = {db.OrderStatus.DELIVERED, db.OrderStatus.CANCELLED}

ERROR_CODES = {
    services.NotFound: "NOT_FOUND",
    services.TransitionNotAllowed: "TRANSITION_NOT_ALLOWED",
    services.OrderValidationError: "VALIDATION_ERROR",
}


async def call(operation):
    try:
        return await operation
    except tuple(ERROR_CODES) as exc:
        raise GraphQLError(str(exc), extensions={"code": ERROR_CODES[type(exc)]})
    except Exception:
        log.exception("Ошибка при выполнении операции")
        raise GraphQLError("Internal error", extensions={"code": "INTERNAL_ERROR"})


def _parse_int_id(raw_id: strawberry.ID, entity_name: str = "Объект") -> int:
    try:
        return int(raw_id)
    except (TypeError, ValueError):
        raise GraphQLError(
            f"{entity_name} {raw_id} не найден",
            extensions={"code": "NOT_FOUND"},
        )


# --- Пакетные функции для DataLoader ---


async def load_restaurants(ids: list[int]) -> list[db.RestaurantRow | None]:
    found = await db.get_restaurants(ids)
    return [found.get(i) for i in ids]


async def load_dishes(ids: list[int]) -> list[db.DishRow | None]:
    found = await db.get_dishes(ids)
    return [found.get(i) for i in ids]


async def load_order_items(order_ids: list[int]) -> list[list[db.OrderItemRow]]:
    found = await db.get_items_by_orders(order_ids)
    return [found.get(i, []) for i in order_ids]


async def get_context() -> dict:
    # Вызывается заново для каждого GraphQL-запроса
    return {
        "restaurants": DataLoader(load_fn=load_restaurants),
        "dishes": DataLoader(load_fn=load_dishes),
        "order_items": DataLoader(load_fn=load_order_items),
    }


# --- Типы схемы ---


@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> "Restaurant":
        if USE_DATALOADERS:
            row = await info.context["restaurants"].load(self.restaurant_id)
        else:
            row = await db.get_restaurant(self.restaurant_id)
        return to_restaurant(row)


@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self) -> list[Dish]:
        rows = await db.list_dishes(int(self.id))
        return [to_dish(r) for r in rows]


@strawberry.type
class OrderItem:
    dish_id: strawberry.Private[int]
    quantity: int
    price: Decimal
    amount: Decimal

    @strawberry.field
    async def dish(self, info: Info) -> Dish:
        if USE_DATALOADERS:
            row = await info.context["dishes"].load(self.dish_id)
        else:
            row = await db.get_dish(self.dish_id)
        return to_dish(row)


@strawberry.type
class Order:
    id: strawberry.ID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        if USE_DATALOADERS:
            row = await info.context["restaurants"].load(self.restaurant_id)
        else:
            row = await db.get_restaurant(self.restaurant_id)
        return to_restaurant(row)

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:
        if USE_DATALOADERS:
            rows = await info.context["order_items"].load(int(self.id))
        else:
            rows = await db.get_items(int(self.id))
        return [to_order_item(r) for r in rows]


# --- Преобразование строк БД в типы GraphQL ---


def to_restaurant(row: db.RestaurantRow) -> Restaurant:
    return Restaurant(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        address=row.address,
    )


def to_dish(row: db.DishRow) -> Dish:
    return Dish(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        price=row.price,
        restaurant_id=row.restaurant_id,
    )


def to_order_item(row: db.OrderItemRow) -> OrderItem:
    return OrderItem(
        dish_id=row.dish_id,
        quantity=row.quantity,
        price=row.price,
        amount=row.price * row.quantity,
    )


def to_order(row: db.OrderRow) -> Order:
    return Order(
        id=strawberry.ID(str(row.id)),
        status=row.status,
        total=row.total,
        created_at=row.created_at,
        customer_name=row.customer_name,
        delivery_address=row.delivery_address,
        cancel_reason=row.cancel_reason,
        restaurant_id=row.restaurant_id,
    )


# --- Входные типы ---


@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int


@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]


# --- Корневые типы ---


@strawberry.type
class Query:
    @strawberry.field
    async def order(self, id: strawberry.ID) -> Order | None:
        try:
            oid = int(id)
        except (TypeError, ValueError):
            return None
        row = await db.get_order(oid)
        return to_order(row) if row else None

    @strawberry.field
    async def orders(self, status: OrderStatus | None = None) -> list[Order]:
        rows = await db.list_orders(status)
        return [to_order(r) for r in rows]

    @strawberry.field
    async def restaurants(self) -> list[Restaurant]:
        rows = await db.list_restaurants()
        return [to_restaurant(r) for r in rows]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, input: CreateOrderInput) -> Order | None:
        restaurant_id = _parse_int_id(input.restaurant_id, "Ресторан")
        items = [
            services.OrderItemInputData(
                dish_id=_parse_int_id(item.dish_id, "Блюдо"),
                quantity=item.quantity,
            )
            for item in input.items
        ]
        row = await call(
            services.create_order(
                restaurant_id=restaurant_id,
                customer_name=input.customer_name,
                delivery_address=input.delivery_address,
                items=items,
            )
        )
        return to_order(row)

    @strawberry.mutation
    async def accept_order(self, id: strawberry.ID) -> Order | None:
        oid = _parse_int_id(id, "Заказ")
        return to_order(await call(services.accept(oid)))

    @strawberry.mutation
    async def mark_order_ready(self, id: strawberry.ID) -> Order | None:
        oid = _parse_int_id(id, "Заказ")
        return to_order(await call(services.mark_ready(oid)))

    @strawberry.mutation
    async def mark_order_delivered(self, id: strawberry.ID) -> Order | None:
        oid = _parse_int_id(id, "Заказ")
        return to_order(await call(services.mark_delivered(oid)))

    @strawberry.mutation
    async def cancel_order(self, id: strawberry.ID, reason: str) -> Order | None:
        oid = _parse_int_id(id, "Заказ")
        return to_order(await call(services.cancel(oid, reason)))


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(
        self, order_id: strawberry.ID
    ) -> AsyncGenerator[Order, None]:
        oid = _parse_int_id(order_id, "Заказ")
        queue = events.subscribe(oid)
        try:
            row = await db.get_order(oid)
            if row is None:
                raise GraphQLError(
                    f"Заказ {oid} не найден",
                    extensions={"code": "NOT_FOUND"},
                )
            yield to_order(row)
            status = row.status
            while status not in FINAL_STATES:
                event = await queue.get()
                status = event.status
                fresh_row = await db.get_order(oid)
                if fresh_row is None:
                    break
                order = to_order(fresh_row)
                order.status = status
                yield order
        finally:
            events.unsubscribe(oid, queue)


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
)
