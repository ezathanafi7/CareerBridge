"""Gemini API provider (REQ_F089). Uses only the Python standard library to call the REST API."""
import json
import logging
import time
import urllib.error
import urllib.request

from .. import prompts, schemas
from .providers import AIServiceError

logger = logging.getLogger(__name__)

# Google is busy or has a short problem: the same request usually works a moment later
TEMPORARY_ERRORS = (500, 502, 503, 504)
RETRY_WAITS = (2, 5)  # seconds to wait before the second and the third try

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class TemporaryError(AIServiceError):
    """Worth trying again straight away."""


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key, model, timeout=60):
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def generate_json(self, prompt):
        """Send one prompt and return the reply parsed as JSON. Temporary problems are tried again."""
        if not self.api_key:
            raise AIServiceError("GEMINI_API_KEY is not set.")
        for wait in RETRY_WAITS:
            try:
                return self._send(prompt)
            except (TemporaryError, schemas.AIResponseError) as error:
                logger.warning("Gemini: %s Trying again in %s seconds.", error, wait)
                time.sleep(wait)
        return self._send(prompt)

    def _send(self, prompt):
        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }).encode()
        request = urllib.request.Request(
            API_URL.format(model=self.model), data=body, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            kind = TemporaryError if error.code in TEMPORARY_ERRORS else AIServiceError
            raise kind(f"Gemini API returned HTTP {error.code}.") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            # A dropped connection is tried again; a request that already took the full time limit is not
            timed_out = isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)
            kind = AIServiceError if timed_out else TemporaryError
            raise kind(f"Could not reach the Gemini API: {error}") from error
        except json.JSONDecodeError as error:
            raise AIServiceError("The Gemini API reply was not JSON.") from error
        try:
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise schemas.AIResponseError("The Gemini reply did not contain valid JSON.") from error

    # --- the tasks used by Module 5 ---
    def analyse(self, resume_text, job):
        return schemas.clean_analysis(self.generate_json(prompts.analysis_prompt(resume_text, job)))

    def rewrite(self, resume_text, profile, job, missing_keywords):
        return schemas.clean_rewrite(self.generate_json(
            prompts.rewrite_prompt(resume_text, profile, job, missing_keywords)))

    def restore(self, content, lost_lines, resume_text):
        return schemas.clean_rewrite(self.generate_json(prompts.restore_prompt(content, lost_lines, resume_text)))

    def rank_jobs(self, candidate, jobs):
        reply = self.generate_json(prompts.ranking_prompt(candidate, jobs))
        return schemas.clean_ranking(reply, {job["id"] for job in jobs})

    def check_skills(self, skills):
        return schemas.clean_skill_check(self.generate_json(prompts.skill_check_prompt(skills)), skills)

    def import_skills(self, resume_text):
        return schemas.clean_skill_import(self.generate_json(prompts.skill_import_prompt(resume_text)), resume_text)

    def label_fair_items(self, items):
        return schemas.clean_fair_labels(self.generate_json(prompts.fair_labels_prompt(items)), items)

    def fair_advice(self, candidate, goals, booths, sessions):
        reply = self.generate_json(prompts.fair_advice_prompt(candidate, goals, booths, sessions))
        return schemas.clean_fair_advice(reply, {booth["id"] for booth in booths})
