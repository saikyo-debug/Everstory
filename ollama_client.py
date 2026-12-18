"""
Everstory - talking to Ollama, the program that runs AI models on your
own computer (https://ollama.com).

Uses only Python's standard library (no extra install). The two Ollama
endpoints involved are documented at https://docs.ollama.com/api:

    GET  /api/tags   list the models installed on the machine
    POST /api/chat   chat with a model; with "stream": true the reply
                     arrives as one JSON object per line, the last one
                     carrying "done": true

Where Ollama lives is set with EVERSTORY_OLLAMA_URL (default
http://127.0.0.1:11434) and the preferred model with
EVERSTORY_OLLAMA_MODEL (default: the first installed model).
"""

import http.client
import json
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse

import config


class OllamaError(Exception):
    """kind: unavailable | no_models | model_missing | timeout | error"""

    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.kind = kind


MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$")

START_HINT = (
    "The local AI (Ollama) is not running. Open the Ollama app, or run "
    "`ollama serve`, then install a model, for example `ollama pull llama3.2`."
)

NO_MODEL_HINT = (
    "Ollama is running but has no model yet. Install one, for example "
    "`ollama pull llama3.2`, then try again."
)


def is_local_server():
    host = (urlparse(config.ollama_url()).hostname or "").lower()

    return host in ("localhost", "::1") or host.startswith("127.")


def _opener():
    # Never send traffic for a local Ollama through a system proxy.
    if is_local_server():
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    return urllib.request.build_opener()


def _open(path, payload=None, timeout=5):
    url = config.ollama_url() + path
    data = None
    headers = {"Accept": "application/json"}

    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers)

    try:
        return _opener().open(request, timeout=timeout)

    except urllib.error.HTTPError as error:
        message = ""

        try:
            message = json.loads(error.read().decode("utf-8")).get("error", "")
        except (ValueError, OSError):
            pass

        if error.code == 404 and "not found" in message.lower():
            raise OllamaError(
                message or "That model is not installed.", "model_missing"
            ) from error

        raise OllamaError(
            message or f"Ollama answered with an error ({error.code}).", "error"
        ) from error

    except (socket.timeout, TimeoutError) as error:
        raise OllamaError("The AI took too long to answer.", "timeout") from error

    except urllib.error.URLError as error:
        if isinstance(error.reason, (socket.timeout, TimeoutError)):
            raise OllamaError(
                "The AI took too long to answer.", "timeout"
            ) from error

        raise OllamaError(START_HINT, "unavailable") from error

    except OSError as error:
        raise OllamaError(START_HINT, "unavailable") from error


def list_models(timeout=3):
    """Names of the installed models. Raises OllamaError when unreachable."""

    with _open("/api/tags", timeout=timeout) as response:
        try:
            data = json.loads(response.read().decode("utf-8"))
        except ValueError as error:
            raise OllamaError("Ollama sent an unreadable answer.") from error

    models = []

    for item in data.get("models", []) if isinstance(data, dict) else []:
        name = item.get("name") or item.get("model")

        if isinstance(name, str) and name:
            models.append({"name": name, "size": item.get("size")})

    return models


def choose_model(requested, models):
    """Pick the model to use: the requested one, the configured one, or the first."""

    names = [model["name"] for model in models]

    if requested and requested in names:
        return requested

    preferred = config.ollama_model()

    if preferred and preferred in names:
        return preferred

    return names[0] if names else None


def stream_chat(model, messages, options=None, max_characters=20000):
    """
    Chat with a model and yield events as they arrive:

        {"type": "thinking"}              the model is reasoning silently
        {"type": "token", "text": "..."}  a piece of the answer
        {"type": "done"}                  finished

    Stopping the loop early (for example when the browser goes away)
    closes the connection to Ollama.
    """

    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": options or {"temperature": 0.7, "num_ctx": 4096},
    }

    sent = 0

    with _open("/api/chat", payload, timeout=config.ollama_timeout()) as response:

        try:
            for raw in response:
                line = raw.strip()

                if not line:
                    continue

                try:
                    data = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue

                if isinstance(data, dict) and data.get("error"):
                    message = str(data["error"])
                    kind = "model_missing" if "not found" in message.lower() else "error"
                    raise OllamaError(message, kind)

                message_part = data.get("message") or {}
                text = message_part.get("content") or ""

                if message_part.get("thinking") and not text:
                    yield {"type": "thinking"}

                if text:
                    sent += len(text)
                    yield {"type": "token", "text": text}

                    if sent >= max_characters:
                        yield {"type": "done"}
                        return

                if data.get("done"):
                    yield {"type": "done"}
                    return

        except (socket.timeout, TimeoutError) as error:
            # The model stopped answering part-way through.
            raise OllamaError(
                "The AI took too long to answer.", "timeout"
            ) from error

        except (http.client.HTTPException, OSError) as error:
            raise OllamaError(
                "The connection to the AI was interrupted.", "error"
            ) from error

    yield {"type": "done"}
