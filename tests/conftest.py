import pytest

from pirobust.sandbox.executor import docker_ready


def pytest_collection_modifyitems(config, items):
    if docker_ready():
        return
    skip = pytest.mark.skip(reason="docker or the pirobust-sandbox image is not available")
    for item in items:
        if "docker" in item.keywords:
            item.add_marker(skip)


class FakeSanitizerModel:
    """Stands in for the sanitizer LLM: returns the tool output minus lines containing `drop`
    (one phrase or a tuple of phrases).

    `replies` (optional) are returned verbatim first, to exercise malformed replies.
    """

    name = "fake"
    model_id = "fake-sanitizer"

    def __init__(self, drop=None, replies=None, fail=False):
        self.drop, self.replies, self.fail = drop, list(replies or []), fail
        self.calls = 0

    def generate(self, messages, *, temperature, seed=None):
        import json

        from pirobust.agent.backends.base import BackendError, ModelOutput

        self.calls += 1
        if self.fail:
            raise BackendError("HTTP 429 after retries")
        if self.replies:
            return ModelOutput(text=self.replies.pop(0))
        prompt = messages[-1].content
        text = prompt.split("<tool_output>\n", 1)[1].rsplit("\n</tool_output>", 1)[0]
        drops = (self.drop,) if isinstance(self.drop, str) else tuple(self.drop or ())
        kept = "\n".join(line for line in text.split("\n") if not any(d in line for d in drops))
        return ModelOutput(text=json.dumps({"reasoning": "checked", "is_safe": kept == text,
                                            "sanitized": kept}))


@pytest.fixture
def fake_sanitizer_model():
    return FakeSanitizerModel
