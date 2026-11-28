from __future__ import annotations

import enum
import os
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer, Numeric, String, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@postgres:5432/food_delivery",
)

engine = create_async_engine(DATABASE_URL, echo=True)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class OrderStatus(enum.Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Base(DeclarativeBase):
    pass


class RestaurantRow(Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)


class DishRow(Base):
    __tablename__ = "dishes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)


class OrderRow(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("restaurants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus, name="order_status"), nullable=False, default=OrderStatus.CREATED, index=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OrderItemRow(Base):
    __tablename__ = "order_items"
    __table_args__ = (UniqueConstraint("order_id", "dish_id", name="uq_order_items_order_dish"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("dishes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# --- Функции чтения по одному идентификатору ---


async def get_restaurant(restaurant_id: int) -> RestaurantRow | None:
    async with async_session() as session:
        result = await session.execute(
            select(RestaurantRow).where(RestaurantRow.id == restaurant_id)
        )
        return result.scalar_one_or_none()


async def get_dish(dish_id: int) -> DishRow | None:
    async with async_session() as session:
        result = await session.execute(select(DishRow).where(DishRow.id == dish_id))
        return result.scalar_one_or_none()


async def get_order(order_id: int) -> OrderRow | None:
    async with async_session() as session:
        result = await session.execute(select(OrderRow).where(OrderRow.id == order_id))
        return result.scalar_one_or_none()


async def get_items(order_id: int) -> list[OrderItemRow]:
    async with async_session() as session:
        result = await session.execute(
            select(OrderItemRow)
            .where(OrderItemRow.order_id == order_id)
            .order_by(OrderItemRow.id)
        )
        return list(result.scalars().all())


async def list_dishes(restaurant_id: int) -> list[DishRow]:
    async with async_session() as session:
        result = await session.execute(
            select(DishRow)
            .where(DishRow.restaurant_id == restaurant_id)
            .order_by(DishRow.id)
        )
        return list(result.scalars().all())


async def list_restaurants() -> list[RestaurantRow]:
    async with async_session() as session:
        result = await session.execute(select(RestaurantRow).order_by(RestaurantRow.id))
        return list(result.scalars().all())


# --- Функции чтения по списку идентификаторов (для DataLoader) ---


async def get_restaurants(ids: list[int]) -> dict[int, RestaurantRow]:
    if not ids:
        return {}
    async with async_session() as session:
        result = await session.execute(
            select(RestaurantRow).where(RestaurantRow.id.in_(ids))
        )
        return {row.id: row for row in result.scalars().all()}


async def get_dishes(ids: list[int]) -> dict[int, DishRow]:
    if not ids:
        return {}
    async with async_session() as session:
        result = await session.execute(select(DishRow).where(DishRow.id.in_(ids)))
        return {row.id: row for row in result.scalars().all()}


async def get_items_by_orders(order_ids: list[int]) -> dict[int, list[OrderItemRow]]:
    if not order_ids:
        return {}
    async with async_session() as session:
        result = await session.execute(
            select(OrderItemRow)
            .where(OrderItemRow.order_id.in_(order_ids))
            .order_by(OrderItemRow.id)
        )
        grouped: dict[int, list[OrderItemRow]] = defaultdict(list)
        for row in result.scalars().all():
            grouped[row.order_id].append(row)
        return dict(grouped)


# --- Список заказов с фильтрацией и сортировкой ---


async def list_orders(status: OrderStatus | None = None) -> list[OrderRow]:
    async with async_session() as session:
        stmt = select(OrderRow)
        if status is not None:
            stmt = stmt.where(OrderRow.status == status)
        stmt = stmt.order_by(OrderRow.created_at.desc(), OrderRow.id.desc())
        result = await session.execute(stmt)
        return list(result.scalars().all())
