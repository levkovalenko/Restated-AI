"""Run with: docker compose exec backend python -m app.check_llm."""

import sys

from dotenv import load_dotenv
from pydantic import BaseModel

from .llm import generate_structured


class ConnectionCheck(BaseModel):
    ok: bool


def main() -> int:
    load_dotenv()
    try:
        result = generate_structured(
            contents=['Return the JSON object {"ok": true}.'],
            system_instruction="You are testing an API connection. Respond with JSON.",
            response_schema=ConnectionCheck,
        )
        if not result.ok:
            raise ValueError("The service responded, but the model did not confirm the check.")
    except Exception as exc:
        print(f"LLM connection check failed: {exc}", file=sys.stderr)
        return 1
    print("LLM connection OK: authenticated request and structured JSON response succeeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
