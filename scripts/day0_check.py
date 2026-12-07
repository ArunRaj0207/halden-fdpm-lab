#!/usr/bin/env python3

import os
import re
from pathlib import Path


SECRET_SUFFIXES = ("_KEY", "_TOKEN", "PASSWORD", "_DB_URL")


def redact(text: str) -> str:
    for name, value in os.environ.items():
        value = value.strip()
        if name.endswith(SECRET_SUFFIXES) and len(value) >= 6:
            text = text.replace(value, f"<{name}>")
    return re.sub(r"(postgres(?:ql)?://[^:/\s]+:)[^@\s]+@", r"\1<redacted>@", text)


def one_line(value: object) -> str:
    return redact(" ".join(str(value).splitlines()).strip()) or "unknown error"


def check(name: str, passed: bool, reason: str) -> str:
    status = "PASS" if passed else "FAIL"
    print(f"{status} {name}: {reason}")
    return status


def main() -> int:
    try:
        from dotenv import load_dotenv

        project_root = Path(__file__).resolve().parent.parent
        load_dotenv(project_root / ".env", override=True)
    except Exception:
        pass

    passed = 0
    failed = 0
    skipped = 0

    try:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is empty")

        from google import genai

        model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.6-flash"
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents='Reply with only "OK".',
        )
        text = (response.text or "").strip()
        if text.upper() != "OK":
            raise RuntimeError(f"unexpected response: {text or '<empty>'}")
        status = check("Gemini", True, f"model {model} replied OK")
    except Exception as exc:
        status = check("Gemini", False, one_line(exc))

    passed += status == "PASS"
    failed += status == "FAIL"

    try:
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is empty")

        from openai import OpenAI

        model = os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"
        client = OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
        )
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": 'Reply with only "OK".'}],
        )
        text = (response.choices[0].message.content or "").strip().strip(".")
        if text.upper() != "OK":
            raise RuntimeError(f"unexpected response: {text or '<empty>'}")
        status = check("Groq", True, f"model {model} replied OK")
    except Exception as exc:
        status = check("Groq", False, one_line(exc))

    passed += status == "PASS"
    failed += status == "FAIL"

    try:
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY is empty")

        from openai import OpenAI

        model = os.getenv("OPENROUTER_MODEL", "").strip() or "openrouter/free"
        client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
        )
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": 'Reply with only "OK".'}],
        )
        text = (response.choices[0].message.content or "").strip()
        if text.upper() != "OK":
            raise RuntimeError(f"unexpected response: {text or '<empty>'}")
        status = check("OpenRouter", True, f"model {model} replied OK")
    except Exception as exc:
        status = check("OpenRouter", False, one_line(exc))

    passed += status == "PASS"
    failed += status == "FAIL"

    try:
        import duckdb

        connection = duckdb.connect(":memory:")
        try:
            value = connection.execute("SELECT 42").fetchone()[0]
        finally:
            connection.close()
        if value != 42:
            raise RuntimeError(f"expected 42, got {value!r}")
        status = check("DuckDB", True, "in-memory SELECT 42 returned 42")
    except Exception as exc:
        status = check("DuckDB", False, one_line(exc))

    passed += status == "PASS"
    failed += status == "FAIL"

    db_url = os.getenv("SUPABASE_DB_URL", "").strip()
    if not db_url:
        print("SKIP Supabase: SUPABASE_DB_URL is empty")
        skipped += 1
    else:
        try:
            import psycopg

            with psycopg.connect(db_url) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT now()")
                    now = cursor.fetchone()[0]
            status = check("Supabase", True, f"SELECT now() returned {now}")
        except Exception as exc:
            status = check("Supabase", False, one_line(exc))

        passed += status == "PASS"
        failed += status == "FAIL"

    print(f"{passed} passed, {failed} failed, {skipped} skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())