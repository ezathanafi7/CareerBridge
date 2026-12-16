"""Gemini API provider (REQ_F089). Uses only the Python standard library to call the REST API."""
import json
import urllib.error
import urllib.request

from .. import prompts, schemas
from .providers import AIServiceError

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key, model, timeout=60):
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def generate_json(self, prompt):
        """Send one prompt and return the reply parsed as JSON."""
        if not self.api_key:
            raise AIServiceError("GEMINI_API_KEY is not set.")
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
            raise AIServiceError(f"Gemini API returned HTTP {error.code}.") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise AIServiceError(f"Could not reach the Gemini API: {error}") from error
        except json.JSONDecodeError as error:
            raise AIServiceError("The Gemini API reply was not JSON.") from error
        try:
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise schemas.AIResponseError("The Gemini reply did not contain valid JSON.") from error

    # --- the four tasks used by Module 5 ---
    def analyse(self, resume_text, job):
        return schemas.clean_analysis(self.generate_json(prompts.analysis_prompt(resume_text, job)))

    def rewrite(self, resume_text, profile, job, missing_keywords):
        return schemas.clean_rewrite(self.generate_json(
            prompts.rewrite_prompt(resume_text, profile, job, missing_keywords)))

    def rank_jobs(self, candidate, jobs):
        reply = self.generate_json(prompts.ranking_prompt(candidate, jobs))
        return schemas.clean_ranking(reply, {job["id"] for job in jobs})

    def fair_plan(self, candidate, goals, employers, sessions):
        reply = self.generate_json(prompts.fair_plan_prompt(candidate, goals, employers, sessions))
        return schemas.clean_fair_plan(reply, {e["id"] for e in employers}, {s["id"] for s in sessions})
