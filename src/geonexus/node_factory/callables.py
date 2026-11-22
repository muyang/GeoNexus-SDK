"""Wrap explicitly supplied existing functions without importing/evaluating code."""

from __future__ import annotations

import inspect
import types
import typing

from .models import ResourceSpec


def _schema(annotation):
    simple = {
        str: "string",
        int: "integer",
        float: "number",
        bool: "boolean",
        dict: "object",
        list: "array",
        type(None): "null",
    }
    if isinstance(annotation, str):
        annotation = {
            "str": str,
            "int": int,
            "float": float,
            "bool": bool,
            "dict": dict,
            "list": list,
            "None": type(None),
        }.get(annotation)
        if annotation is None:
            raise ValueError("Unresolved annotation; supply an explicit schema")
    if isinstance(annotation, type) and annotation in simple:
        return {"type": simple[annotation]}
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is list and args:
        return {"type": "array", "items": _schema(args[0])}
    if origin is dict and args and args[0] is str:
        return {"type": "object", "additionalProperties": _schema(args[1])}
    if origin in {typing.Union, types.UnionType}:
        return {"anyOf": [_schema(a) for a in args]}
    if origin is typing.Literal:
        return {"enum": list(args)}
    raise ValueError("Unsupported annotation; supply an explicit schema")


def callable_resource(
    func, resource_id, *, kind="skill", input_schema=None, output_schema=None, **metadata
):
    """Return (ResourceSpec, handler mapping) for an explicitly trusted function.

    Values are wrapped as {result: value}. Requiredness follows the signature;
    units, license, release and scientific meaning are never inferred.
    """
    signature = inspect.signature(func, eval_str=False)
    if inspect.iscoroutinefunction(func):
        raise ValueError("Async functions require an explicit adapter")
    if input_schema is None:
        properties, required = {}, []
        for name, param in signature.parameters.items():
            if param.kind not in {
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            }:
                raise ValueError("Variadic/positional-only functions require an explicit adapter")
            properties[name] = _schema(param.annotation)
            if param.default is inspect.Parameter.empty:
                required.append(name)
        input_schema = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
    if output_schema is None:
        output_schema = {
            "type": "object",
            "required": ["result"],
            "properties": {"result": _schema(signature.return_annotation)},
            "additionalProperties": False,
        }
    handler_name = "callable." + resource_id

    def run(params, context):
        return {"result": func(**params)}

    spec = ResourceSpec(
        resource_id=resource_id,
        kind=kind,
        adapter="python",
        handler=handler_name,
        input_schema=input_schema,
        output_schema=output_schema,
        name=metadata.pop("name", func.__name__),
        description=metadata.pop(
            "description", inspect.getdoc(func) or "Explicitly supplied existing callable"
        ),
        **metadata,
    )
    return spec, {handler_name: run}
