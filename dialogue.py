"""Локальный разговорный модуль Jarvis с короткой памятью."""
from __future__ import annotations

from collections import deque
import json
import logging
import threading
from urllib.request import Request, urlopen


OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "qwen2.5:1.5b"
SYSTEM_PROMPT = (
    "Ты Джарвис, карманный помощник пользователя. Отвечай на русском языке, "
    "естественно, дружелюбно и по делу. Учитывай предыдущие реплики. "
    "Не выдумывай доступ к компьютеру, играм, файлам или интернету: команды "
    "выполняются отдельным модулем Jarvis. Если вопрос требует свежих данных, "
    "скажи, что для этого нужна команда поиска. Ответ обычно занимает 1–4 "
    "коротких предложения."
)


class Dialogue:
    """Thread-safe history, sent only to Ollama on localhost."""

    def __init__(self, model: str = DEFAULT_MODEL, limit: int = 3, timeout: float = 15.0):
        self.model = model
        self.timeout = timeout
        self._messages = deque(maxlen=max(2, limit * 2))
        self._lock = threading.RLock()

    def clear(self) -> None:
        with self._lock:
            self._messages.clear()

    def messages(self) -> list[dict[str, str]]:
        with self._lock:
            return list(self._messages)

    def ask(self, text: str) -> str | None:
        text = " ".join((text or "").split()).strip()
        if not text:
            return None
        with self._lock:
            messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            messages.extend(self._messages)
            messages.append({"role": "user", "content": text})
            payload = {"model": self.model, "messages": messages, "stream": False,
                       "keep_alive": "30m", "options": {"temperature": 0.35, "num_predict": 128,
                                                            "num_ctx": 2048}}
            try:
                request = Request(OLLAMA_URL, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                  headers={"Content-Type": "application/json"}, method="POST")
                with urlopen(request, timeout=self.timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
                answer = str(data.get("message", {}).get("content", "")).strip()
            except Exception:
                logging.exception("Local Ollama request failed")
                return None
            if not answer:
                return None
            self._messages.append({"role": "user", "content": text})
            self._messages.append({"role": "assistant", "content": answer})
            return answer

    def warm(self) -> bool:
        """Load the model into memory without changing conversation history."""
        payload = {"model": self.model,
                   "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": "Ответь одним словом: готов."}],
                   "stream": False, "keep_alive": "30m",
                   "options": {"temperature": 0, "num_predict": 4, "num_ctx": 1024}}
        try:
            request = Request(OLLAMA_URL, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                              headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            return bool(data.get("message", {}).get("content", "").strip())
        except Exception:
            return False
