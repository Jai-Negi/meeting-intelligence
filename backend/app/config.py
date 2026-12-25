from functools import lru_cache
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


GROQ_MAX_UPLOAD_MB = 25  # the largest audio file Groq's free tier accepts


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App
    app_name: str = "Meeting Intelligence Engine"
    environment: str = "development"
    debug: bool = True

    # Logging
    log_level: str = "INFO"
    # Per module levels, comma separated, such as app.agents=DEBUG,app.tools=WARNING
    log_levels: str = ""
    # Empty means console only. Set a path such as logs/app.log to also write a rotating file.
    log_file: str = ""
    log_file_max_bytes: int = 5_000_000
    log_file_backup_count: int = 5

    # Tracing with OpenTelemetry. Off by default. When on, spans are sent over OTLP
    # HTTP to a collector such as Arize Phoenix running locally.
    tracing_enabled: bool = False
    otlp_traces_endpoint: str = "http://127.0.0.1:6006/v1/traces"
    tracing_service_name: str = "meeting-intelligence"
    # How long one export may take, retries included, before the batch is dropped.
    # Short, so a stopped collector cannot delay shutdown for long.
    otlp_export_timeout_seconds: float = 2.0
    # Record prompt and reply text on LLM spans. Off by default because transcripts
    # hold personal details. Turn on only for local debugging.
    tracing_capture_content: bool = False

    # Database
    database_url: str = "sqlite:///./meeting_intelligence.db"

    # LLM
    groq_api_key: str = ""
    anthropic_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    llm_provider: str = "groq"
    # Comma separated providers to try, in order, when the main one fails
    llm_fallback_providers: str = ""
    # Model used by each provider. Provider model ids change over time, so they
    # live in settings rather than code.
    groq_llm_model: str = "openai/gpt-oss-20b"
    anthropic_model: str = "claude-sonnet-4-6"
    ollama_model: str = "llama3"

    # ESTIMATES ONLY. List prices in US dollars per million tokens, as (input, output),
    # used to estimate the cost of each call. Prices checked on 1 December 2026 on the
    # Groq model pages and the Anthropic pricing page. They change over time, so
    # check them again before quoting any cost. Groq's free tier charges nothing,
    # so for Groq this is what the same traffic would cost on a paid plan.
    # A model missing from this table gets no cost estimate.
    llm_prices_usd_per_million_tokens: dict[str, tuple[float, float]] = {
        "openai/gpt-oss-20b": (0.075, 0.30),
        "openai/gpt-oss-120b": (0.15, 0.60),
        "qwen/qwen3.8-27b": (0.80, 4.00),
        "claude-sonnet-4-6": (3.00, 15.00),
    }

    # Guardrails. Each can be switched off, and with all of them off the agents send
    # exactly the prompts they sent before the guardrails existed, which is how the
    # evaluation measures the app with and without them.
    #
    # Ask the model for output in a strict JSON schema (Groq only) and validate every
    # reply with Pydantic, dropping entries that fail
    guardrail_structured_output: bool = True
    # Wrap the transcript in clear delimiters and tell the model it is untrusted data
    guardrail_delimit_transcript: bool = True
    # Flag owners, dates and numbers in the results that are not in the transcript.
    # Flags only: nothing is dropped.
    guardrail_grounding_flags: bool = True
    # Reject an empty or very short transcript, or one over the length limit, and flag
    # a transcript that ends in Whisper's repeated phrases
    guardrail_input_checks: bool = True
    transcript_min_words: int = 3
    transcript_max_chars: int = 100_000
    # Llama Prompt Guard 2 on Groq scores the transcript for prompt injection and
    # flags the meeting. It never blocks. Off by default because it makes extra calls
    # to Groq; switch it on with GUARDRAIL_PROMPT_GUARD=true.
    guardrail_prompt_guard: bool = False
    prompt_guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    # Chosen from data by evals/prompt_guard_calibration.py. The first calibration run set it
    # midway between the highest benign chunk score (0.0015) and the lowest score of an
    # attack Prompt Guard recognised (0.9951). The latest run, with more cases
    # (evals/prompt_guard_calibration.json), kept it: 4 of 6 attack chunks caught, 0 of 25
    # benign chunks flagged, highest benign score 0.002. The two chunks it missed (0.0006 and
    # 0.0009) are both from one injection, an instruction to give every task to one person,
    # a kind Prompt Guard does not recognise at any threshold.
    prompt_guard_threshold: float = 0.4983
    # Tell the decision agent that one person's task is an action item, not a decision.
    # Added after the evaluation found tasks filed as decisions; off sends the old prompt.
    decision_task_rule: bool = True
    # Most tokens all the model calls for one meeting may use. 0 turns the budget off.
    # A long meeting gets more (see the next setting), never less.
    guardrail_token_budget: int = 40_000
    # Raise a long meeting's budget so each agent can make this many full calls
    # (transcript in, the output cap out), leaving room for retries.
    # 0 keeps the budget fixed at GUARDRAIL_TOKEN_BUDGET.
    guardrail_token_budget_attempts: int = Field(default=2, ge=0)
    # Cap each reply and keep the model's hidden reasoning short (Groq only).
    # An empty value leaves the provider's default.
    llm_max_output_tokens: int = 4000
    llm_reasoning_effort: str = "low"
    # A low fixed sampling temperature (Groq only), so the same meeting gives more
    # consistent results from run to run. Empty leaves the provider's default.
    llm_temperature: str = "0.2"

    # Whisper
    whisper_model_size: str = "base"

    # Transcription: local runs Whisper on this machine, groq uses Groq's hosted Whisper
    transcription_provider: Literal["local", "groq"] = "local"
    groq_whisper_model: str = "whisper-large-v3-turbo"

    # File storage
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 500

    # CORS - comma separated list of allowed frontend origins
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_provider_chain(self) -> list[str]:
        """The main LLM provider followed by its fallbacks, each listed once."""
        chain: list[str] = []
        for name in [self.llm_provider, *self.llm_fallback_providers.split(",")]:
            name = name.strip().lower()
            if name and name not in chain:
                chain.append(name)
        return chain

    @property
    def effective_max_upload_mb(self) -> int:
        """The upload limit that actually applies, given which transcriber is in use."""
        if self.transcription_provider == "groq":
            return min(self.max_upload_size_mb, GROQ_MAX_UPLOAD_MB)
        return self.max_upload_size_mb


@lru_cache
def get_settings() -> Settings:
    return Settings()
