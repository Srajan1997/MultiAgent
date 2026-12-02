import json
import logging
import re

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("supportflow")
_PII = re.compile(r"(?i)([\w.+-]+@[\w-]+\.[\w.-]+|\b\d{11,}\b)")

def mask_pii(value: str) -> str:
    return _PII.sub("[REDACTED]", value)

def trace(event: dict) -> None:
    safe = dict(event)
    if "message" in safe:
        safe["message"] = mask_pii(str(safe["message"]))
    log.info(json.dumps(safe, sort_keys=True, default=str))
