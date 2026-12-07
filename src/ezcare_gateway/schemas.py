"""Draft 2020-12 output validation with document-local references only."""

import json

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import JsonValue
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

from .errors import ErrorCode
from .provider import ProviderFailure

_DIALECT = "https://json-schema.org/draft/2020-12/schema"


def output_validator(schema: dict[str, JsonValue]) -> Draft202012Validator:
    try:
        json.dumps(schema, allow_nan=False)
        Draft202012Validator.check_schema(schema)
        declared_type = schema.get("type", "object")
        if declared_type != "object" and not (
            isinstance(declared_type, list) and "object" in declared_type
        ):
            raise ValueError

        resource = DRAFT202012.create_resource(schema)
        registry = Registry().with_resource(resource.id() or "", resource).crawl()
        pending = [(resource, registry.resolver(base_uri=resource.id() or ""))]
        visited = set()
        while pending:
            current, resolver = pending.pop()
            node = current.contents
            if id(node) in visited:
                continue
            visited.add(id(node))
            if isinstance(node, dict):
                if node.get("$schema", _DIALECT) not in (_DIALECT, _DIALECT + "#"):
                    raise ValueError
                for key in ("$ref", "$dynamicRef"):
                    if key in node:
                        reference = node[key]
                        if reference and not reference.startswith("#"):
                            raise ValueError
                        resolved = resolver.lookup(reference)
                        target = resolved.contents
                        if not isinstance(target, (dict, bool)):
                            raise ValueError
                        if id(target) not in visited:
                            Draft202012Validator.check_schema(target)
                            pending.append((DRAFT202012.create_resource(target), resolved.resolver))
            pending.extend(
                (child, resolver.in_subresource(child)) for child in current.subresources()
            )
    except (SchemaError, Unresolvable, ValueError, RecursionError, TypeError):
        raise ProviderFailure(ErrorCode.INVALID_REQUEST) from None
    return Draft202012Validator(schema, registry=registry)
