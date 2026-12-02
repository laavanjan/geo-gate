"""SARIF 2.1.0 output, so findings show up in GitHub code scanning and other SARIF viewers.

``geo-gate check --format sarif --output geo-gate.sarif content/`` then upload the file
with ``github/codeql-action/upload-sarif``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import __version__
from .rules import DOCS_URL, RULES

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
_LEVEL = {"error": "error", "warn": "warning", "info": "note"}


def _uri(target: str) -> str:
    if "://" in target:
        return target
    path = Path(target)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(Path.cwd().resolve())
        except ValueError:
            return path.as_uri()
    return path.as_posix()


def to_sarif(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """``results`` maps each checked file or URL to its ``check_content`` result."""
    index = {rule.id: i for i, rule in enumerate(RULES)}
    rules = [
        {
            "id": rule.id,
            "name": rule.id.replace(".", "/"),
            "shortDescription": {"text": rule.summary},
            "helpUri": DOCS_URL,
            "defaultConfiguration": {"level": _LEVEL[rule.severity]},
            "properties": {"tags": ["geo-gate", rule.area]},
        }
        for rule in RULES
    ]
    sarif_results = []
    for target, result in results.items():
        for finding in result["findings"]:
            text = finding["message"]
            if finding.get("fix"):
                text += f" Fix: {finding['fix']}"
            item: dict[str, Any] = {
                "ruleId": finding["check"],
                "level": _LEVEL[finding["severity"]],
                "message": {"text": text},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": _uri(target)},
                            "region": {"startLine": finding.get("line") or 1},
                        }
                    }
                ],
            }
            if finding["check"] in index:
                item["ruleIndex"] = index[finding["check"]]
            sarif_results.append(item)
    return {
        "$schema": SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "geo-gate",
                        "version": __version__,
                        "informationUri": "https://github.com/laavanjan/geo-gate",
                        "rules": rules,
                    }
                },
                "results": sarif_results,
            }
        ],
    }
