"""Choose the AI provider and record the outcome of every call (for the AI service status, REQ_F126)."""
import logging
import time

from django.conf import settings

from ..models import AIRequestLog
from ..schemas import AIResponseError

logger = logging.getLogger(__name__)


class AIServiceError(Exception):
    """The AI provider could not be reached or replied with an error."""


class AIUnavailable(Exception):
    """Shown to the user: the AI request failed, nothing was saved, and they can try again later."""


def get_provider():
    if settings.AI_PROVIDER == "offline":
        from .offline import OfflineProvider

        return OfflineProvider()
    from .gemini import GeminiProvider

    return GeminiProvider(api_key=settings.GEMINI_API_KEY, model=settings.GEMINI_MODEL,
                          timeout=settings.GEMINI_TIMEOUT_SECONDS)


def call_ai(feature, task, *args):
    """Run provider.<task>(*args), log it, and return (result, provider_name).

    Raises AIUnavailable with a friendly message if the provider fails or replies with the wrong shape.
    """
    provider = get_provider()
    started = time.monotonic()
    try:
        result = getattr(provider, task)(*args)
    except (AIServiceError, AIResponseError) as error:
        logger.warning("AI %s via %s failed: %s", task, provider.name, error)
        AIRequestLog.objects.create(feature=feature, provider=provider.name, succeeded=False, error=str(error)[:255],
                                    duration_ms=int((time.monotonic() - started) * 1000))
        raise AIUnavailable("The AI service is not available right now. Nothing was saved. "
                            "Please try again in a few minutes.") from error
    AIRequestLog.objects.create(feature=feature, provider=provider.name, succeeded=True,
                                duration_ms=int((time.monotonic() - started) * 1000))
    return result, provider.name


def ai_service_status():
    """'available', 'unavailable' or 'unknown' (no AI requests yet), from the most recent request."""
    latest = AIRequestLog.objects.first()
    if latest is None:
        return "unknown"
    return "available" if latest.succeeded else "unavailable"
