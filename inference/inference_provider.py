"""Provider-neutral base class for pull-request inference providers."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from typing import Any

if __package__:
    from .utils import BugReport, validate_llm_response
    from .prompt_builder import build_system_prompt, build_user_prompt
else:
    from inference.utils import BugReport, validate_llm_response
    from prompt_builder import build_system_prompt, build_user_prompt


class InferenceProvider(ABC):
    """Build prompts, call a provider-specific LLM service, and validate output.

    ``llm_service_factory`` is injected so concrete providers can construct
    their own SDK client without coupling this base class to a particular SDK.
    """

    def __init__(self, llm_service_factory: Callable[[], Any]) -> None:
        self.llm_service = llm_service_factory()

    def generate_response(self, case: Mapping[str, Any]) -> list[BugReport]:
        """Generate and validate a bug report for a pull-request test case."""
        system_prompt = build_system_prompt()
        user_prompt = self._augment_user_prompt(case, build_user_prompt(case))
        raw_response = self._request_completion(system_prompt, user_prompt)
        return validate_llm_response(raw_response)

    def _augment_user_prompt(
        self, _case: Mapping[str, Any], user_prompt: str
    ) -> str:
        """Allow providers to add case-specific context to the user prompt."""
        return user_prompt

    @abstractmethod
    def _request_completion(self, system_prompt: str, user_prompt: str) -> str:
        """Send prompts through the configured service and return response text."""
        raise NotImplementedError