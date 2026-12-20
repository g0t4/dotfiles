"""Model connection profiles shared by shell, trace viewers and standalone tools."""

from dataclasses import dataclass, replace
import math


@dataclass(frozen=True, kw_only=True)
class Profile:
    name: str
    base_url: str
    model: str | None = None
    api_key_env: str | None = None
    return_timings: bool = False
    effort_levels: tuple[str, ...] = ()
    numeric_effort_range: tuple[float, float] | None = None
    effort_in_template: bool = False
    template_effort_key: str = "reasoning_effort"
    reasoning_effort: str | float | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    request_timeout: float = 120
    max_rounds: int = 1000

    def __post_init__(self):
        effort = self.reasoning_effort
        if isinstance(effort, str):
            if effort not in self.effort_levels:
                raise ValueError(
                    f"{self.name} reasoning_effort choices: {self.effort_levels}"
                )
        elif effort is not None:
            bounds = self.numeric_effort_range
            if (
                not bounds
                or type(effort) not in (int, float)
                or not bounds[0] <= effort <= bounds[1]
            ):
                raise ValueError(
                    f"{self.name} does not support numeric reasoning_effort {effort!r}"
                )
        if self.temperature is not None and (
            type(self.temperature) not in (int, float) or not 0 <= self.temperature <= 2
        ):
            raise ValueError("temperature must be between 0 and 2")
        if (
            type(self.request_timeout) not in (int, float)
            or not math.isfinite(self.request_timeout)
            or self.request_timeout <= 0
        ):
            raise ValueError("request_timeout must be positive and finite")
        if self.max_output_tokens is not None and (
            type(self.max_output_tokens) is not int or self.max_output_tokens < 1
        ):
            raise ValueError("max_output_tokens must be a positive integer")
        if type(self.max_rounds) is not int or self.max_rounds < 1:
            raise ValueError("max_rounds must be a positive integer")

    def client_options(self):
        options = {"timeout": self.request_timeout, "stream_usage": True}
        extra = {}
        if self.return_timings:
            extra["return_timings"] = True
        if isinstance(self.reasoning_effort, str):
            if self.effort_in_template:
                extra["chat_template_kwargs"] = {
                    self.template_effort_key: self.reasoning_effort
                }
            else:
                options["reasoning_effort"] = self.reasoning_effort
        elif self.reasoning_effort is not None:
            extra["chat_template_kwargs"] = {"reasoning_effort": self.reasoning_effort}
        if extra:
            options["extra_body"] = extra
        if self.temperature is not None:
            options["temperature"] = self.temperature
        if self.max_output_tokens is not None:
            options["max_tokens"] = self.max_output_tokens
        return options


DEEPSEEK = Profile(
    name="deepseek",
    base_url="http://ask.lan:8014/v1",
    return_timings=True,
    api_key_env="CLANKER_API_KEY",
    effort_levels=("none", "low", "high", "max"),
)
INKLING = Profile(
    name="inkling-2-mini",
    base_url="http://build21:8017/v1",
    model="inkling-2-mini",
    effort_levels=("none", "minimal", "low", "medium", "high", "xhigh", "max"),
    numeric_effort_range=(0, 0.99),
)
QWEN4 = Profile(
    name="qwen4-35b-a3b",
    base_url="http://build21:8032/v1",
    model="qwen4-35b-a3b",
    # The Hugging Face page lists xhigh/high/low for thinking and off to
    # disable it. This endpoint applies these through the chat template, so
    # named efforts go via chat_template_kwargs rather than the OpenAI field
    # (which instead validates none/minimal/medium/max and rejects off).
    effort_levels=("off", "low", "high", "xhigh"),
    effort_in_template=True,
)
GLIMMER = Profile(
    name="glimmer",
    base_url="http://build21.lan:18016/v1",
    model="glimmer",
    effort_levels=("low", "medium", "high", "xhigh"),
    effort_in_template=True,
    template_effort_key="reasoning_strength",
    reasoning_effort="low",
)
OPENAI_MINI = Profile(
    name="openai-mini",
    base_url="https://api.openai.com/v1",
    model="gpt-5.4-mini",
    api_key_env="OPENAI_API_KEY",
    effort_levels=("none", "low", "medium", "high", "xhigh"),
    reasoning_effort="low",
    max_rounds=20,
)
DEFAULT_PROFILE = DEEPSEEK.name
DEEPSEEK_LOW = replace(DEEPSEEK, name="deepseek-low", reasoning_effort="low")
DEEPSEEK_NONE = replace(DEEPSEEK, name="deepseek-none", reasoning_effort="none")
INKLING_LOW = replace(INKLING, name="inkling-low", reasoning_effort="low")
DEEPSEEK_PROFILES = (DEEPSEEK, DEEPSEEK_LOW, DEEPSEEK_NONE)
QWEN4_OFF = replace(QWEN4, name="qwen4-off", reasoning_effort="off")
QWEN4_LOW = replace(QWEN4, name="qwen4-low", reasoning_effort="low")
QWEN4_HIGH = replace(QWEN4, name="qwen4-high", reasoning_effort="high")
QWEN4_XHIGH = replace(QWEN4, name="qwen4-xhigh", reasoning_effort="xhigh")
QWEN4_PROFILES = (QWEN4, QWEN4_OFF, QWEN4_LOW, QWEN4_HIGH, QWEN4_XHIGH)

# Private transcripts can go only to explicitly selected LAN endpoints.
LOCAL_PROFILES = {
    p.name: p for p in (INKLING, INKLING_LOW, *QWEN4_PROFILES, GLIMMER)
}
PROFILES = {**{p.name: p for p in DEEPSEEK_PROFILES}, **LOCAL_PROFILES, OPENAI_MINI.name: OPENAI_MINI}
