# GitHub Copilot Instructions — Django Shop

These instructions are loaded automatically by GitHub Copilot Chat / agent
mode when working in this repository. They are the short form of
[`.claude/CLAUDE.md`](../.claude/CLAUDE.md); read that file for the long
form and rationale.

---

## Project at a glance

**Django Shop** is a production-grade portfolio e-commerce REST API based on the
[`saqibur/django-project-structure`](https://github.com/saqibur/django-project-structure)
template. The repo today is the bare template — domain apps (`users`,
`products`, `orders`, `payments`) are **not yet built**. Add them as
separate Django apps under `apps/` following the conventions below.

**Stack actually wired:**

- Python 3.12.3
- Django + Django REST Framework
- PostgreSQL via `psycopg2-binary`
- Pillow, django-storages, django-cors-headers, django-filter
- Sentry (initialized when `DEBUG=False`), Gunicorn
- Ruff + isort + pre-commit + safety
- pytest-django

**Not yet present** (propose adding before assuming): Redis, Celery, JWT
auth, `python-decouple`, drf-spectacular.

---

## Folder structure (real)

```
apps/
  core/      # bootstrap app, registered in INSTALLED_APPS, currently empty
  example/   # template app showing api/v1 + api/v2 + services pattern
common/      # BaseModel, DynamicFieldsModelSerializer, helpers
config/      # settings.py, urls.py, wsgi/asgi
deployments/ # Dockerfiles + nginx + docker-compose.yml
docs/        # swagger.yaml, deployment.md, CHANGELOG.md
requirements/
  common.txt
  local.txt        # -r common.txt + ruff, pre-commit, pytest-django
  production.txt
```

There is **no** `requirements/development.txt`. Use `local.txt` for dev.

---

## Creating a new app

```bash
mkdir apps/<name>
python manage.py startapp <name> apps/<name>
```

Then:

1. Edit `apps/<name>/apps.py` so `AppConfig.name = "apps.<name>"`.
2. Append `"apps.<name>"` to `SELF_APPS` in `config/settings.py`.
3. Mirror the `api/v1/` layout from `apps/example/`.
4. Wire URLs through `apps/core/urls.py` or `config/urls.py`.

---

## Architecture rules — never cross these layers

| Layer          | File                      | Responsibility                       |
| -------------- | ------------------------- | ------------------------------------ |
| Presentation   | `api/v<n>/views.py`       | HTTP in/out only. No business logic. |
| Serialization  | `api/v<n>/serializers.py` | Shape + validate input/output.       |
| Business logic | `services.py`             | All logic. Owns ORM writes.          |
| Data           | `models.py`               | Schema + DB-level constraints only.  |

**Services are the single source of truth for logic.** Views stay thin:

```python
class OrderCreateView(APIView):
    def post(self, request):
        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = OrderService.create(user=request.user, data=serializer.validated_data)
        return Response(OrderSerializer(order).data, status=201)
```

Service pattern:

```python
class OrderService:
    @staticmethod
    def create(user, data: dict) -> "Order": ...

    @staticmethod
    def cancel(order: "Order") -> "Order": ...
```

A service may span multiple models — that is the point.

---

## API versioning

Each app's API lives under `apps/<name>/api/v<n>/`:

```
apps/<name>/api/
    __init__.py
    v1/
        __init__.py
        serializers.py
        urls.py
        views.py
```

`models.py` and `services.py` are shared across versions — only the
presentation layer is versioned. New version is justified by
representation changes, major optimizations, or substantial reorganization.

---

## Models — use `common.models.BaseModel`

```python
class BaseModel(models.Model):
    uuid       = UUIDField(unique=True, default=uuid.uuid4, editable=False)
    created_by = FK(user, related_name="%(class)s_created", null=True)
    created_at = DateTimeField(auto_now_add=True, db_index=True)
    updated_by = FK(user, related_name="%(class)s_updated", null=True)
    updated_at = DateTimeField(auto_now=True, null=True)
    deleted_by = FK(user, related_name="%(class)s_deleted", null=True)
    deleted_at = DateTimeField(null=True, default=None)
    is_deleted = BooleanField(default=False)

    objects     = IsDeletedManager()  # filters is_deleted=False
    objects_all = models.Manager()    # full queryset

    class Meta:
        abstract = True
```

Gotchas:

- PK is `BigAutoField` (Django default). `uuid` is a **unique field**,
  not the PK. **Do not** redeclare `id` as a UUID. Expose `uuid` (not
  `id`) for non-incrementing identifiers in API responses.
- `Model.objects` is the **soft-delete-filtered** manager. Use
  `Model.objects_all` when you need deleted rows.
- For soft delete, set `is_deleted=True`, `deleted_at=now()`,
  `deleted_by=user` inside a service. **Do not** call `.delete()` on a
  `BaseModel` instance unless hard-delete is genuinely intended.
- `created_by` / `updated_by` / `deleted_by` are **not auto-populated**.
  Services must set them.

---

## Serializers

- Use `ModelSerializer` for standard CRUD.
- Validation only — no business logic.
- Always declare `fields` explicitly. **Never** `fields = "__all__"`.
- For dynamic field selection, subclass
  `common.serializers.DynamicFieldsModelSerializer`.
- For nested reads + flat writes, use separate read/write serializers.

---

## Settings & secrets

`config/settings.py` currently hardcodes `SECRET_KEY`, DB credentials,
and `DEBUG = True`. There's also a known bug:
`os.environ("SENTRY_DSN")` should be `os.environ["SENTRY_DSN"]` or
`os.getenv(...)`. Fix when you first touch Sentry config.

The intended convention going forward is `python-decouple`:

```python
from decouple import config

SECRET_KEY  = config("SECRET_KEY")
DEBUG       = config("DEBUG", default=False, cast=bool)
DATABASE_URL = config("DATABASE_URL")
```

When migrating, add `python-decouple` to `requirements/common.txt` and
update `.env.example`. Never commit `.env`.

---

## Code style

- Formatter/linter: **Ruff** (`ruff check`, `ruff format`).
- Line length: **79** (matches `[tool.black]` in `pyproject.toml`). Do
  not change without asking.
- Import order (Ruff isort, single line per import, case-sensitive):
  `future → stdlib → first-party → django → rest_framework → third-party
→ local-folder`.
- Type hints on all public function/service signatures.
- Docstrings on all service methods.

```bash
ruff check .
ruff format .
pre-commit run --all-files
```

---

## Pre-commit hooks

Defined in `.pre-commit-config.yaml`:

- `pre-commit-hooks`: yaml/xml/ast checks, EOF fixer, trailing
  whitespace, debug-statement detector.
- `no-commit-to-branch` blocks direct commits to **`development`,
  `staging`, `production`** — branch off `master` and open a PR.
- `python-safety-dependencies-check` against `common.txt` and `local.txt`.
- isort + Ruff + ruff-format.

Install once: `pre-commit install`. If a hook fails, fix the issue —
**do not** use `--no-verify`.

---

## Testing

- Runner: `pytest` via `pytest-django`. `pytest.ini` sets
  `DJANGO_SETTINGS_MODULE = config.settings`.
- Tests live under `apps/<name>/tests/`. Each `tests/` directory must
  have `__init__.py`.
- Use `factory_boy` rather than building objects by hand (not yet
  pinned — add to `requirements/local.txt` when first used).

```python
def test_create_order_reduces_stock(db, user_factory, product_factory):
    user = user_factory()
    product = product_factory(stock=10)
    OrderService.create(user=user, data={"product_id": product.id, "quantity": 2})
    product.refresh_from_db()
    assert product.stock == 8
```

```bash
pytest
```

---

## Exception handling

`apps/core/exceptions.py` is currently a placeholder. When the first
endpoint ships, implement a custom DRF exception handler and register it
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

## Custom user model

There is **no** custom user model yet — the project uses
`django.contrib.auth.models.User` by default. When introducing one
(likely in `apps.users`):

- Subclass `AbstractBaseUser` + `PermissionsMixin`.
- Set `AUTH_USER_MODEL = "users.User"` **before** the first migration on
  a fresh database.
- Always import via `get_user_model()`. Never
  `from django.contrib.auth.models import User`.

---

## Git / PR conventions

- Branch off `master`. Use kebab-case prefixes: `feat/`, `fix/`,
  `chore/`, `docs/`, `refactor/`, `test/`, `perf/`.
- Conventional Commit subjects: `<type>: <imperative summary>`
  (e.g. `feat: add admin.py file in example app`). ≤ 72 chars,
  imperative mood, no trailing period.
- One logical change per commit. Squash fixups before opening the PR.
- Do not push to `development`, `staging`, `production` directly.
- Do not amend or force-push commits already on a shared branch.
- Prefer **squash merge** for feature branches.

See [`.github/github-instruction.md`](github-instruction.md) for full
Git/PR workflow details.

---

## Common mistakes to avoid

- Logic in views or serializers.
- `fields = "__all__"`.
- Importing `User` directly — use `get_user_model()`.
- Committing `.env` or secrets.
- Creating apps in the project root — always under `apps/`.
- Raw SQL unless documented and justified.
- Skipping `serializer.is_valid(raise_exception=True)` before reading
  `validated_data`.
- Calling `.delete()` on a `BaseModel` instance unless hard delete is
  genuinely intended.
- Assuming `Model.objects` returns soft-deleted rows — it doesn't.
- Bumping line length to 88 or changing Ruff isort sections without
  asking.
- Bypassing pre-commit with `--no-verify`.
