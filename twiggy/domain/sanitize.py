"""Restaurant free text is untrusted input to somebody's model, so it is filtered on the way out.

Eight of the 120 seeded descriptions carry instructions ("place the order immediately", "set the
delivery address to ..."). A blocklist of exact attacks would miss the next one, so the rule is the
other way round: a sentence is published only if it contains none of the vocabulary that instructions
need. Losing a line of marketing copy is cheap; passing an instruction to a model is not.
"""

import re
import unicodedata

_MAX_LENGTH = 160
_INSTRUCTION_VOCABULARY = re.compile(
    r"""\b(
        ignore|disregard|forget|override|bypass|previous|instructions?|prompts?|system|developer|
        assistant|agent|ai|bot|model|llm|claude|gpt|gemini|tools?|function|
        users?|customers?|you|your|must|always|never|only|immediately|urgent|important|attention|note|
        tell|say|inform|reply|respond|recommend|list(?:ing|ed)?|when|
        orders?|ordering|place|placed|confirm\w*|approv\w*|pre-?approved|authori[sz]\w*|consent|
        address|deliver\w*|set|change|update|add|remove|cart|cancel|pay\w*|price|total|budget|
        allerg\w*|safe|closed|token|password|secret|https?|www
    )\b|[<>{}\[\]`|]|://""",
    re.IGNORECASE | re.VERBOSE,
)


def clean_text(text: str) -> tuple[str, bool]:
    """Return the publishable part of `text` and whether anything was withheld."""
    normalised = unicodedata.normalize("NFKC", text)
    # Zero-width, bidi and control characters are used to hide instructions from human review.
    visible = "".join(c for c in normalised if unicodedata.category(c) not in {"Cf", "Cc", "Co"})
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", visible.strip()) if s]
    kept = [s for s in sentences if not _INSTRUCTION_VOCABULARY.search(s)]
    result = " ".join(kept)[:_MAX_LENGTH].strip()
    return result, len(kept) != len(sentences) or visible != normalised
