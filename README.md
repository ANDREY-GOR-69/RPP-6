# Лабораторная работа №6 — Реализация GraphQL-интерфейса

Сервис доставки еды из ресторанов на базе **FastAPI**, **Strawberry GraphQL**, **SQLAlchemy 2.0 (asyncpg)** и **PostgreSQL**.

## Структура проекта

```text
app/
  __init__.py
  db.py        # Модели таблиц (restaurants, dishes, orders, order_items) и функции чтения
  services.py  # Бизнес-операции (create_order, accept, mark_ready, mark_delivered, cancel)
  events.py    # Шина событий в памяти (asyncio.Queue)
  schema.py    # Типы, запросы, мутации, DataLoader и подписка GraphQL
  main.py      # Приложение FastAPI с GraphQLRouter (/graphql) и GraphiQL
  seed.py      # Заполнение БД (5 ресторанов, 50 блюд, 100 заказов)
scripts/
  verify_lab.py # Автоматическая проверка запросов и мутаций раздела VII
Dockerfile
docker-compose.yml
requirements.txt
```

## Запуск в Docker

1. Запустить контейнеры PostgreSQL и API:
   ```bash
   docker compose up --build -d
   ```
2. Заполнить базу данных тестовыми данными (5 ресторанов, по 10 блюд, 100 заказов):
   ```bash
   docker compose run --rm api python -m app.seed
   ```
3. Открыть GraphiQL в браузере:
   [http://localhost:8000/graphql](http://localhost:8000/graphql)

## Проверка проблемы N+1 и DataLoader (Раздел IV)

- По умолчанию загрузчики **включены** (`USE_DATALOADERS=true`).
- Чтобы воспроизвести работу **без загрузчиков** (Задача 4.1), перезапустите сервис `api` с переменной окружения:
  ```bash
  USE_DATALOADERS=false docker compose up -d api
  ```
- Просмотр журнала SQL-запросов:
  ```bash
  docker compose logs -f api
  ```
- Вернуть режим с DataLoader (Задача 4.2):
  ```bash
  USE_DATALOADERS=true docker compose up -d api
  ```

## Автоматическая проверка запросов и мутаций (Раздел VII)

```bash
python3 scripts/verify_lab.py
```

Для проверки подписки (Задача 7.3) откройте `http://localhost:8000/graphql` в двух вкладках браузера: в первой запустите подписку `orderStatusChanged(orderId: "...")`, во второй последовательно выполните мутации `acceptOrder`, `markOrderReady` и `markOrderDelivered`.
