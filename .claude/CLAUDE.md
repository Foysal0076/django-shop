# CLAUDE.md — Django Shop Project Conventions

This file guides Claude (and any AI assistant) working in this repository.
Read it fully before writing or modifying any code.

---

## Project Overview

**DjangoShop** is a production-grade portfolio e-commerce REST API built on top of the
[`saqibur/django-project-structure`](https://github.com/saqibur/django-project-structure)
template. The repository is currently the bare template — domain apps
(`users`, `products`, `orders`, `payments`) have not been built yet. New
work should add these as separate Django apps under `apps/` while
respecting the conventions below.

**Stack actually wired today:**

- Python 3.12.3
- Django + Django REST Framework
- PostgreSQL (psycopg2-binary)
- Pillow, django-storages, django-cors-headers, django-filter
- Sentry (initialized when `DEBUG=False`), Gunicorn
- Ruff + isort + pre-commit + safety
- pytest-django

**Not yet in the project (introduce only when a feature needs them):**

- Redis, Celery
- JWT auth / `djangorestframework-simplejwt`
- `python-decouple` (settings still uses hardcoded secrets — see "Settings & Secrets")
- drf-spectacular / drf-yasg

When the user asks for a feature that needs one of these, propose the
addition explicitly rather than assuming it is already configured.

---

## Folder Structure (real, not aspirational)

```
apps/
  core/      ← bootstrap app, registered in INSTALLED_APPS, currently empty
  example/   ← template app showing the api/v1 + api/v2 + services pattern
common/      ← BaseModel, DynamicFieldsModelSerializer, shared helpers
config/      ← settings.py, urls.py, wsgi/asgi
deployments/ ← Dockerfiles + nginx + docker-compose.yml (compose file is empty)
docs/        ← swagger.yaml, deployment.md (empty), CHANGELOG.md (empty)
requirements/
  common.txt        ← shared
  local.txt         ← -r common.txt + ruff, pre-commit, pytest-django
  production.txt    ← -r common.txt
locale/  logs/  media/  static/  scripts/
```

There is **no** `requirements/development.txt` — local dev uses
`requirements/local.txt`.

---

## Creating a New App

Always create inside `apps/`:

```bash
mkdir apps/<name>
python manage.py startapp <name> apps/<name>
```

Then:

1. Edit `apps/<name>/apps.py` so the `AppConfig.name` is `"apps.<name>"`.
2. Append `"apps.<name>"` to `SELF_APPS` in [config/settings.py](config/settings.py).
3. Add `path("api/v1/", include("apps.<name>.api.v1.urls"))` to the relevant
   URL conf (today the root is wired through [apps/core/urls.py](apps/core/urls.py)).
4. Mirror the `api/v1/` layout from [apps/example/](apps/example/).

---

## Architecture Rules

### Layer responsibilities — never cross these

| Layer          | File                      | Responsibility                       |
| -------------- | ------------------------- | ------------------------------------ |
| Presentation   | `api/v<n>/views.py`       | HTTP in/out only. No business logic. |
| Serialization  | `api/v<n>/serializers.py` | Shape + validate input/output.       |
| Business logic | `services.py`             | All logic. Owns ORM writes.          |
| Data           | `models.py`               | Schema + DB-level constraints only.  |

### Services are the single source of truth for logic

```python
# OK — view stays thin
class OrderCreateView(APIView):
    def post(self, request):
        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = OrderService.create(user=request.user, data=serializer.validated_data)
        return Response(OrderSerializer(order).data, status=201)

# WRONG — business logic leaking into the view
class OrderCreateView(APIView):
    def post(self, request):
        product = Product.objects.get(id=request.data["product_id"])
        order = Order.objects.create(user=request.user, product=product, ...)
```

### Service class pattern

```python
class OrderService:
    @staticmethod
    def create(user, data: dict) -> "Order":
        ...

    @staticmethod
    def cancel(order: "Order") -> "Order":
        ...
```

A service can read/write across multiple models — that is the point. If a
piece of logic only touches one model and is purely query shaping, a model
manager method is also acceptable; anything that mutates state lives in a
service.

---

## API Versioning

Each app's API lives under `apps/<name>/api/v<n>/`:

```
apps/<name>/api/
    __init__.py
    v1/
        __init__.py
        serializers.py
        urls.py
        views.py
    v2/
        __init__.py
        serializers.py
        urls.py
        views.py
```

`models.py` and `services.py` are shared across versions — only the
presentation layer is versioned. See [apps/example/api/](apps/example/api/)
for the canonical layout.

A new version (`v2`) is justified by **representation changes**, **major
optimizations**, or **substantial reorganization**. Most additive changes
should ship inside the existing version.

---

## Models

Domain models inherit from `common.models.BaseModel`
([common/models.py](common/models.py:23)):

```python
class BaseModel(models.Model):
    uuid       = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    created_by = FK(user, related_name="%(class)s_created", null=True)
    created_at = DateTimeField(auto_now_add=True, db_index=True)
    updated_by = FK(user, related_name="%(class)s_updated", null=True)
    updated_at = DateTimeField(auto_now=True, null=True)
    deleted_by = FK(user, related_name="%(class)s_deleted", null=True)
    deleted_at = DateTimeField(null=True, default=None)
    is_deleted = BooleanField(default=False)

    objects     = IsDeletedManager()   # filters is_deleted=False by default
    objects_all = models.Manager()     # full queryset, including soft-deleted

    class Meta:
        abstract = True
```

Notes / gotchas:

- The model uses Django's default `BigAutoField` primary key plus a
  `uuid` _secondary_ unique field — **do not** redeclare `id` as a UUID.
  Expose `uuid` (not `id`) in API responses when you need a non-incrementing identifier.
- `Model.objects` is the **soft-delete-filtered** manager. Use
  `Model.objects_all` when you genuinely need deleted rows
  (admin, audit views, restore flows).
- For soft delete, set `is_deleted=True`, `deleted_at=now()`, `deleted_by=user`
  inside a service — never call `.delete()` on a `BaseModel` instance unless
  hard-delete is genuinely intended.
- `created_by`/`updated_by`/`deleted_by` are **not** auto-populated. Services
  must set them explicitly (the model has no middleware backing it).

`DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"` is set globally; do
not override it per-app.

---

## Serializers

- Use `ModelSerializer` for standard CRUD.
- Validation only — never put business logic in serializers.
- Always declare `fields` explicitly. **Never** use `fields = "__all__"`.
- For dynamic field selection, subclass
  `common.serializers.DynamicFieldsModelSerializer`
  ([common/serializers.py](common/serializers.py:7)) and pass `fields=[...]`.
- For nested reads + flat writes, use separate read/write serializers (or
  separate fields) rather than overloading one class.

---

## Settings & Secrets

`config/settings.py` currently:

- Hardcodes `SECRET_KEY` and DB credentials (template defaults).
- Hardcodes `DEBUG = True` near the bottom of the file.
- Calls `os.environ("SENTRY_DSN")` — note this is a **bug** (`os.environ`
  is a mapping, not callable; should be `os.environ["SENTRY_DSN"]` or
  `os.getenv(...)`). Fix this when you first touch Sentry config.

The intended convention going forward is `python-decouple`:

```python
from decouple import config

SECRET_KEY  = config("SECRET_KEY")
DEBUG       = config("DEBUG", default=False, cast=bool)
DATABASE_URL = config("DATABASE_URL")
```

When migrating to env-driven config, also:

- Add `python-decouple` to `requirements/common.txt`.
- Update `.env.example` with every new key (keep it committed; it is the
  contract for collaborators).
- Never commit `.env` — `.gitignore` already excludes it.

---

## Requirements Split

| File                          | Purpose                                    |
| ----------------------------- | ------------------------------------------ |
| `requirements/common.txt`     | Shared across all environments             |
| `requirements/local.txt`      | Local dev: ruff, pre-commit, pytest-django |
| `requirements/production.txt` | Production-only additions                  |

Install for local dev:

```bash
pip install -r requirements/local.txt
```

There is no `development.txt` — do not reference it.

---

## Code Style

- Formatter/linter: **Ruff** (`ruff check`, `ruff format`).
- isort runs as a pre-commit hook in addition to Ruff's import sorting.
- Line length: **79** (matches `[tool.black]` in [pyproject.toml](pyproject.toml)).
  Don't change to 88 without the user's say-so — the existing setting was
  chosen deliberately.
- Import order is enforced by Ruff's isort config in
  [pyproject.toml](pyproject.toml): `future → stdlib → first-party → django →
rest_framework → third-party → local-folder`, **single line per import**,
  case-sensitive.
- Type hints on all public function/service signatures.
- Docstrings on all service methods.

Run manually:

```bash
ruff check .
ruff format .
pre-commit run --all-files
```

---

## Pre-commit Hooks

Configured in [.pre-commit-config.yaml](.pre-commit-config.yaml):

- Standard pre-commit-hooks: yaml/xml/ast checks, EOF fixer, trailing
  whitespace, large files, debug-statement detector.
- `no-commit-to-branch` blocks direct commits to `development`, `staging`,
  `production`. Branch off `master` and open a PR.
- `python-safety-dependencies-check` runs against `common.txt` and
  `local.txt`.
- isort + Ruff + ruff-format.

Install once:

```bash
pre-commit install
```

If a hook fails, fix the underlying issue. Do **not** commit with
`--no-verify`.

---

## Testing

- Runner: `pytest` via `pytest-django`
  ([pytest.ini](pytest.ini): `DJANGO_SETTINGS_MODULE = config.settings`).
- File patterns picked up: `tests.py`, `test_*.py`, `*_tests.py`.
- Tests live under `apps/<name>/tests/`. Each `tests/` directory must have
  `__init__.py` (recent commit `89b1b00` had to fix a missing one).
- Use `factory_boy` factories rather than building objects by hand
  (factory_boy is not yet pinned — add it to `requirements/local.txt`
  the first time you write a factory).

```python
def test_create_order_reduces_stock(db, user_factory, product_factory):
    user = user_factory()
    product = product_factory(stock=10)
    OrderService.create(user=user, data={"product_id": product.id, "quantity": 2})
    product.refresh_from_db()
    assert product.stock == 8
```

Run tests:

```bash
pytest
pytest --cov=apps --cov-report=term-missing   # requires pytest-cov; not yet pinned
```

---

## Exception Handling

[apps/core/exceptions.py](apps/core/exceptions.py) is a placeholder — no
custom DRF exception handler is wired yet.

When the first endpoint ships, implement a custom handler and register it
via `REST_FRAMEWORK = {"EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler"}`.
Target shape:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Price must be positive.",
    "details": {}
  }
}
```

Raise `ValidationError` or custom domain exceptions from services. Never
let raw 500s leak.

---

## Custom User Model

There is **no** custom user model yet — the project uses
`django.contrib.auth.models.User` by default.

When introducing one (likely in `apps.users`):

- Subclass `AbstractBaseUser` + `PermissionsMixin`.
- Set `AUTH_USER_MODEL = "users.User"` in settings **before** the first
  migration on a fresh database — switching mid-project requires data
  migration.
- Always import the user via `get_user_model()` or
  `settings.AUTH_USER_MODEL`. Never `from django.contrib.auth.models import User`.
- `common.models.BaseModel` already references `settings.AUTH_USER_MODEL`,
  so it picks up the swap automatically.

```python
from django.contrib.auth import get_user_model
User = get_user_model()
```

---

## URL Wiring

Root URL conf is [config/urls.py](config/urls.py), which only includes
`apps.core.urls`. To expose a new app:

1. Add its routes to `apps/<name>/api/v1/urls.py` with `app_name = "<name>_v1"`.
2. Either include it from `apps/core/urls.py` (current pattern) or add a
   versioned `path("api/v1/...")` directly in `config/urls.py`.

---

## Common Mistakes to Avoid

- Do not put logic in views or serializers.
- Do not use `fields = "__all__"`.
- Do not import `User` directly — use `get_user_model()`.
- Do not commit `.env` or secrets.
- Do not create apps in the project root — always under `apps/`.
- Do not write raw SQL unless documented and justified.
- Do not skip `serializer.is_valid(raise_exception=True)` before reading
  `validated_data`.
- Do not call `.delete()` on a `BaseModel` instance unless you genuinely
  intend a hard delete — soft-delete via the audit fields is the default.
- Do not assume `Model.objects` returns soft-deleted rows — it doesn't.
- Do not bump the line length to 88 or change the Ruff isort sections
  without asking.
