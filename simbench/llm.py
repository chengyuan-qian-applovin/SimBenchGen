"""Minimal OpenAI client for SimBench's judgment-based steps.

Reads OPENAI_API_KEY / OPENAI_MODEL from the repo .env. Each call sends one
skill file (markdown instructions + examples) as the system prompt and one
JSON payload as the user message, and expects a JSON object back.
"""

from __future__ import annotations

import json
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).parent.parent
SKILLS_DIR = ROOT / "skills"

load_dotenv(ROOT / ".env")
import os  # noqa: E402  (after load_dotenv so env vars are set)

MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.6-luna")
_client = OpenAI()


def call_skill(skill_name: str, payload: dict) -> dict:
    """Run one skill on one payload; returns the model's JSON object."""
    skill_text = (SKILLS_DIR / f"{skill_name}.md").read_text()
    resp = _client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": skill_text},
            {"role": "user", "content": json.dumps(payload)},
        ],
    )
    return json.loads(resp.choices[0].message.content)
