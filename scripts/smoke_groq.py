"""Check local Groq configuration or run one synthetic gateway smoke request."""

import argparse
import asyncio
import os
from pathlib import Path
from uuid import uuid4

from ezcare_gateway import (
    ConfigurationError,
    Gateway,
    GatewayRequest,
    GatewaySettings,
    GroqProvider,
    ProviderFailure,
)

_PROMPT = 'Set "answer" to "hello".'
_OUTPUT = {"answer": "hello"}


def load_env_file(path: Path) -> None:
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, separator, value = line.partition("=")
        name = name.strip()
        if not separator or not (name == "GROQ_API_KEY" or name.startswith("EZCARE_")):
            continue
        value = value.strip()
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[0] != value[-1]:
                raise ConfigurationError()
            value = value[1:-1]
        values[name] = value
    os.environ.update(values)


async def smoke(settings: GatewaySettings, *, live: bool) -> int:
    request = GatewayRequest(
        contract_version="0.1",
        request_id=str(uuid4()),
        task="synthetic_smoke",
        messages=[{"role": "user", "content": _PROMPT}],
        output_schema={
            "type": "object",
            "properties": {"answer": {"const": "hello"}},
            "required": ["answer"],
            "additionalProperties": False,
        },
    )

    def check_request(candidate):
        return candidate == request

    def check_response(candidate, output):
        return candidate == request and output == _OUTPUT

    async with GroqProvider.from_env() as provider:
        if not live:
            provider.prepare(request, settings)
            print("Local Groq configuration OK. Provider attempts: 0.")
            return 0

        gateway = Gateway(
            settings, provider, request_hook=check_request, response_hook=check_response
        )
        result = await gateway.run(request)
    if result.status == "error":
        print(f"Gateway error [{result.error.code}] {result.error.message}")
        return 1
    print(f"{result.status} {result.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Use settings from this file.")
    parser.add_argument("--live", action="store_true", help="Send one synthetic Groq request.")
    args = parser.parse_args(argv)
    try:
        path = Path(".env") if args.env_file is None else args.env_file
        if args.env_file is not None or path.exists():
            load_env_file(path)
        os.environ["EZCARE_MAX_RETRIES"] = "0"
        return asyncio.run(smoke(GatewaySettings.from_env(), live=args.live))
    except OSError:
        print("Could not read the requested environment file.")
    except (ConfigurationError, UnicodeError):
        print("Invalid local smoke configuration. Check the key, model ID, and allowlist.")
    except ProviderFailure as error:
        print(f"Gateway preflight failed [{error.code}].")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
