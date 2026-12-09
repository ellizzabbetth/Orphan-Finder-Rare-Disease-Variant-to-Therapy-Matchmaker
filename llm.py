import logging
import time

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(".env")

_client = OpenAI(base_url="https://openai.vocareum.com/v1", timeout=30)

MODEL = "gpt-4o-mini"
SEED = 42
FALLBACK = "[LLM unavailable: summary not generated]"


def ask(prompt, system="You are a concise biomedical assistant.", retries=2, fallback=FALLBACK):
    """Call the LLM. Never raises: retries on failure, then returns `fallback`."""
    for attempt in range(retries + 1):
        try:
            resp = _client.chat.completions.create(
                model=MODEL,
                temperature=0,
                seed=SEED,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                return text
        except Exception as e:
            logging.warning(
                "LLM call failed (attempt %d/%d): %s",
                attempt + 1,
                retries + 1,
                e,
            )
        time.sleep(2 ** attempt)
    return fallback