"""The extraction language model: one base, optionally one LoRA adapter.

Baseline and adapted runs differ only in `adapter_path`, so every comparison
measures the adapter and nothing else. Decoding is greedy (temperature 0):
extraction has one right answer and sampling would only add variance to the
evaluation.

The model is used for two bounded jobs, never to produce a table value:
  - map_headers   given column headers, name the schema field for each column
  - extract       given a prose span, return schema records with null for absent fields
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache

from src import settings

SYSTEM = ("You are a careful information extraction system for agricultural government "
          "documents from Chhattisgarh, India. Documents are in Hindi, English or both. "
          "You output only JSON.")


@dataclass
class Generation:
    text: str
    parsed: object | None
    seconds: float
    prompt_tokens: int
    error: str | None = None
    meta: dict = field(default_factory=dict)


@lru_cache(maxsize=4)
def _load(model_name: str, adapter_path: str | None):
    from mlx_lm import load
    return load(model_name, adapter_path=adapter_path)


def parse_json(text: str):
    """First JSON object or array in the output. Small models wrap JSON in
    prose or markdown fences despite instructions; that is recorded as a
    schema validity failure upstream, but the payload is still recovered."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    pairs = sorted(((t.find(o), o, c) for o, c in (("[", "]"), ("{", "}")) if t.find(o) >= 0))
    for start, opener, closer in pairs:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(t[start:i + 1])
                    except json.JSONDecodeError:
                        break
    return None


class ExtractionModel:
    def __init__(self, model_name: str | None = None, adapter_path: str | None = None,
                 max_tokens: int = 768):
        self.model_name = model_name or settings.DEFAULT_MODEL
        self.adapter_path = adapter_path
        self.max_tokens = max_tokens
        self.calls = 0

    @property
    def label(self) -> str:
        return f"{self.model_name}{' + ' + self.adapter_path if self.adapter_path else ''}"

    def chat(self, user: str, max_tokens: int | None = None) -> Generation:
        from mlx_lm import generate
        from mlx_lm.sample_utils import make_sampler
        model, tok = _load(self.model_name, self.adapter_path)
        prompt = tok.apply_chat_template(
            [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            add_generation_prompt=True, tokenize=False)
        t0 = time.perf_counter()
        out = generate(model, tok, prompt, max_tokens=max_tokens or self.max_tokens,
                       sampler=make_sampler(temp=0.0))
        self.calls += 1
        return Generation(out, parse_json(out), round(time.perf_counter() - t0, 2),
                          len(tok.encode(prompt)))
