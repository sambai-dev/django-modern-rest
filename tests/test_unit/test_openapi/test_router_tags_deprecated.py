import json
from typing import Any

import pydantic
from django.urls import path
from syrupy.assertion import SnapshotAssertion

from dmr import Controller, modify
from dmr.openapi import build_schema
from dmr.openapi.openapi import OpenAPI
from dmr.plugins.pydantic import PydanticSerializer
from dmr.routing import Router


class _SimpleModel(pydantic.BaseModel):
    id: int
    name: str


def test_router_with_custom_config(snapshot: SnapshotAssertion) -> None:
    """Router custom config (tags, deprecated) propagates to operations."""

    class _CustomController(Controller[PydanticSerializer]):
        @modify(tags=['search'], deprecated=False)
        def get(self) -> _SimpleModel:
            raise NotImplementedError

        @modify(deprecated=True)
        def post(self) -> _SimpleModel:
            raise NotImplementedError

    schema = build_schema(
        Router(
            'api/v1/items/',
            [path('', _CustomController.as_view())],
            tags=['items'],
            deprecated=True,
        ),
    )

    assert json.dumps(schema.convert(), indent=2) == snapshot


def test_router_include_keeps_own_metadata(snapshot: SnapshotAssertion) -> None:
    """
    Ensures that ``include()`` preserves the included router's metadata.

    See: https://github.com/wemake-services/django-modern-rest/issues/1299
    """

    class _OtherController(Controller[PydanticSerializer]):
        def get(self) -> _SimpleModel:
            raise NotImplementedError

    class _UserController(Controller[PydanticSerializer]):
        @modify(tags=['auth'])
        def get(self) -> _SimpleModel:
            raise NotImplementedError

    user_router = Router(
        'users/',
        [path('user/', _UserController.as_view())],
        tags=['users'],
        deprecated=True,
    )
    schema = build_schema(
        Router(
            'api/v1/',
            [
                path('other/', _OtherController.as_view()),
                user_router.to_urlpatterns(),
            ],
        ),
    )

    assert json.dumps(schema.convert(), indent=2) == snapshot


def test_router_include_does_not_leak_metadata() -> None:
    """Ensures that included routers don't leak metadata to outer routes."""

    class _OtherController(Controller[PydanticSerializer]):
        def get(self) -> _SimpleModel:
            raise NotImplementedError

    class _UserController(Controller[PydanticSerializer]):
        def get(self) -> _SimpleModel:
            raise NotImplementedError

    schema = build_schema(
        Router(
            'api/v1/',
            [
                path('other/', _OtherController.as_view()),
                Router(
                    'users/',
                    [path('user/', _UserController.as_view())],
                    tags=['users'],
                    deprecated=True,
                ).to_urlpatterns(),
            ],
            tags=['api'],
        ),
    )

    # Included router keeps its own metadata:
    users_get = _get_operation(schema, '/users/user/')
    assert users_get['tags'] == ['users']
    assert users_get['deprecated'] is True

    # ... and does not leak it onto the outer router's own routes:
    other_get = _get_operation(schema, '/other/')
    assert other_get['tags'] == ['api']
    assert other_get['deprecated'] is False


def _get_operation(schema: OpenAPI, path_suffix: str) -> dict[str, Any]:
    """Return the ``get`` operation of the first path ending with suffix."""
    paths = schema.convert()['paths']
    return next(
        operation['get']
        for route, operation in paths.items()
        if route.endswith(path_suffix)
    )
