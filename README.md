# Fuel Route Planner

Django REST API for planning fuel stops on US driving routes. The initial
setup includes a health check. Station import and route planning are pending.

## Local setup

Use Python 3.12 and uv. From a fresh checkout, install the dependencies
and create a local settings file.

```sh
uv sync
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Set `DJANGO_SECRET_KEY` in `.env` to the generated value. Keep debug mode
enabled only for local development.

```sh
uv run python manage.py migrate
uv run python manage.py runserver
```

## Verify the API

Send a GET request from Postman or use curl.

```sh
curl http://127.0.0.1:8000/api/v1/health/
```

Expect HTTP 200 and `{"status":"ok"}`. This checks that Django can serve
requests without contacting a database or a routing service.

Run the tests with `uv run python manage.py test`.
