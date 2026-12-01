"""Guardrails around the model calls: structured output, an untrusted-data wrapper for the
transcript, grounding flags, input checks, prompt injection scoring and a token budget.
Each one is switched by a setting in app.config."""
