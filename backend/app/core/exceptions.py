class ProviderUnavailable(Exception):
    """Raised when an external AI provider (e.g. Groq, Gemini) is temporarily unavailable or rate-limited."""
    pass
