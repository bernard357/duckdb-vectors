"""Language-model calls for the curation commands.

Prompts ship as package data, engines wrap one SDK each (``bedrock``,
``anthropic``, ``openai``, and the offline ``fake``), and :class:`Model` adds
usage accounting, an answer cache and the batch queue.
"""

from duckdb_vectors.generation.engines import MissingSdkError, make_engine
from duckdb_vectors.generation.model import AnswerCache, Engine, Model, Usage
from duckdb_vectors.generation.prompts import Prompt, load_prompt, parse_json_answer

__all__ = [
    "AnswerCache",
    "Engine",
    "MissingSdkError",
    "Model",
    "Prompt",
    "Usage",
    "load_prompt",
    "make_engine",
    "parse_json_answer",
]
