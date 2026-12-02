"""Logging: one line per event, JSON in production, every line tagged with the request id.
A filter masks PAN / TAN / long account-like numbers, so personal data never reaches the log files."""
import contextvars
import json
import logging
import re
import sys
import time

import config

request_id = contextvars.ContextVar("request_id", default="-")

_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_TAN = re.compile(r"\b[A-Z]{4}[0-9]{5}[A-Z]\b")
_LONGNUM = re.compile(r"\b\d{9,18}\b")


def redact(text: str) -> str:
    text = _PAN.sub("[PAN]", text)
    text = _TAN.sub("[TAN]", text)
    return _LONGNUM.sub("[NUMBER]", text)


class RedactFilter(logging.Filter):
    def filter(self, record):
        record.msg = redact(str(record.getMessage()))
        record.args = ()
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record):
        out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z",
               "level": record.levelname, "logger": record.name, "request_id": getattr(record, "request_id", "-"),
               "msg": record.getMessage()}
        for k in ("path", "method", "status", "ms", "user", "job"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["error"] = redact(self.formatException(record.exc_info))
        return json.dumps(out)


def setup_logging():
    root = logging.getLogger()
    if getattr(root, "_taxsync", False):
        return
    h = logging.StreamHandler(sys.stdout)
    h.addFilter(RedactFilter())
    h.setFormatter(JsonFormatter() if config.LOG_FORMAT == "json"
                   else logging.Formatter("%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s", "%H:%M:%S"))
    root.handlers = [h]
    root.setLevel(config.LOG_LEVEL)
    for noisy in ("werkzeug", "urllib3", "PIL", "h5py", "tensorflow", "absl"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    root._taxsync = True
