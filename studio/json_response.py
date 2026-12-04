"""Parse JSON returned by language models, including Markdown fences."""
import json
import re


def parse_json_response(text, *, allow_surrounding_text=False):
    clean = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", clean, re.I)
    if fenced:
        clean = fenced.group(1)
    try:
        return json.loads(clean)
    except ValueError:
        if not allow_surrounding_text:
            raise
        match = re.search(r"\{[\s\S]*\}", clean)
        if match is None:
            raise ValueError("AI did not return JSON") from None
        return json.loads(match.group())
