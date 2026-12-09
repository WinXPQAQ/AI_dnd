"""Read a single structured model reply, with an optional Markdown fence."""
import json
import re


def model_object(text: str) -> dict:
    text = text.strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        fenced = re.findall(r"```(?:json)?\s*(.*?)```", text, re.IGNORECASE | re.DOTALL)
        if len(fenced) == 1:
            value = json.loads(fenced[0])
        elif not fenced and "{" in text and "[" not in text[:text.index("{")]:
            value, end = json.JSONDecoder().raw_decode(text, text.index("{"))
            if re.search(r"[{}\[\]]", text[end:]):
                raise ValueError("Expected one model object")
        else:
            raise ValueError("Expected one model object") from None
    if not isinstance(value, dict):
        raise ValueError("Expected a model object")
    return value
