"""AI second opinion for a hangtag/barcode row that failed automated POS
masterlist validation — shared by all three flows (bags, apparel PDF
uploads, and the live barcode scanner).

The deterministic checks in :mod:`page_validation` / :mod:`apparel_validation`
stay authoritative for pass/fail; this module never changes that verdict. It
only adds a short, plain-English *diagnosis* of why a failed row likely
failed — a genuine data/printing mismatch, a probable OCR or camera-scan
misread of one specific field, or the wrong tag on the wrong item — using
Claude to read the same scanned values, matched masterlist fields, and
mismatch list the deterministic check already produced. That diagnosis is
exposed as each row's ``reasoning`` (see ``schemas.py``), shown in the UI as
a "Reasoning" column, always blank for a passed row.

This is deliberately best-effort and non-blocking: with AI review disabled,
no Anthropic credentials configured, or the API call itself failing for any
reason, :func:`review_failure` just returns ``None`` — the deterministic
result the rest of the app already computed is complete and correct on its
own; nothing here is a hard dependency of a scan actually working.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from .barcode_validation import masterlist_public_fields
from .config import settings

logger = logging.getLogger(__name__)

try:
    import anthropic
except ImportError:  # pragma: no cover — optional dependency at runtime
    anthropic = None  # type: ignore[assignment]

_SYSTEM_PROMPT = (
    "You are a second-opinion reviewer for a retail apparel/bag hangtag and "
    "barcode checker. A tag was scanned and automatically checked against "
    "the POS masterlist; the check failed on one or more fields. In 1-2 "
    "short sentences, plain English, for a warehouse worker (not a "
    "developer): diagnose *why* it likely failed — a genuine data/printing "
    "mismatch, a likely OCR-or-camera-scan misread of a specific field, or "
    "the wrong tag on the wrong item. Name the specific field(s) "
    "responsible. Do not just restate the raw values back at the reader — "
    "interpret them. Plain prose only, no markdown, no lists."
)

_client: Optional["anthropic.AsyncAnthropic"] = None
_warned = False


def _warn_once(message: str) -> None:
    global _warned
    if not _warned:
        logger.warning(message)
        _warned = True


def _get_client() -> Optional["anthropic.AsyncAnthropic"]:
    """Lazily build the async Anthropic client. Returns ``None`` (logging a
    warning once) if the SDK isn't installed or AI review is turned off.

    A missing/invalid credential is deliberately *not* checked here — this
    SDK version doesn't validate credentials at construction time, only when
    a request is actually built (a plain ``TypeError``, not an
    ``anthropic.AnthropicError``) — so that case is instead caught in
    :func:`review_failure` around the real API call, where it actually
    surfaces."""
    global _client
    if not settings.ai_review_enabled:
        return None
    if anthropic is None:
        _warn_once(
            "HT_AI_REVIEW_ENABLED is on but the 'anthropic' package isn't "
            "installed — pip install -r requirements.txt. The Reasoning "
            "column will stay blank until it is."
        )
        return None
    if _client is not None:
        return _client
    try:
        _client = anthropic.AsyncAnthropic()
    except anthropic.AnthropicError:
        _warn_once(
            "AI review is enabled (HT_AI_REVIEW_ENABLED) but the Anthropic "
            "client could not be constructed — the Reasoning column will "
            "stay blank until it can be."
        )
        return None
    return _client


def _format_fields(label: str, fields: Optional[Dict[str, Any]]) -> str:
    if not fields:
        return f"{label}: (none read)"
    lines = [f"{k}: {v}" for k, v in fields.items() if v not in (None, "")]
    return f"{label}:\n" + ("\n".join(lines) if lines else "(none read)")


async def review_failure(
    *,
    tag_family: str,
    scanned: Dict[str, Any],
    masterlist: Optional[Dict[str, Any]],
    issues: List[str],
    method: str,
    warnings: List[str],
) -> Optional[str]:
    """Ask Claude for a short plain-English diagnosis of why a failed check
    likely failed. Returns ``None`` (never raises) if AI review is
    unavailable or the API call fails — the caller already has the complete
    deterministic result; this is strictly additive."""
    client = _get_client()
    if client is None:
        return None

    parts = [
        f"Tag family: {tag_family}",
        f"How this tag's data was captured: {method}",
        _format_fields("Scanned from the tag", scanned),
        _format_fields("Expected per POS masterlist", masterlist)
        if masterlist is not None
        else "Expected per POS masterlist: BRD_CODE was not found in the masterlist at all.",
    ]
    if issues:
        parts.append("Automated check found these mismatches:\n" + "\n".join(f"- {i}" for i in issues))
    if warnings:
        parts.append("Warnings while reading the tag:\n" + "\n".join(f"- {w}" for w in warnings))
    user_message = "\n\n".join(parts)

    try:
        response = await client.messages.create(
            model=settings.ai_model,
            max_tokens=300,
            system=_SYSTEM_PROMPT,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": user_message}],
        )
    except TypeError as exc:
        # The SDK raises a plain TypeError (not an AnthropicError) when it
        # can't resolve any credential (no ANTHROPIC_API_KEY, no auth token,
        # no `ant auth login` profile) — this is the common "not configured
        # yet" case, so it gets the same quiet one-time warning as a missing
        # package, not a stack trace on every single failed row.
        if "authentication" in str(exc).lower() or "api_key" in str(exc).lower():
            _warn_once(
                "AI review is enabled (HT_AI_REVIEW_ENABLED) but no Anthropic "
                "credentials were found (ANTHROPIC_API_KEY) — the Reasoning "
                "column will stay blank until one is configured."
            )
            return None
        logger.exception("AI review call failed unexpectedly")
        return None
    except anthropic.AnthropicError as exc:
        logger.warning("AI review call failed: %s", exc)
        return None
    except Exception:  # pragma: no cover — never let a review break a scan
        logger.exception("AI review call failed unexpectedly")
        return None

    text = "".join(block.text for block in response.content if block.type == "text").strip()
    return text or None


async def review_failures(specs: List[Dict[str, Any]]) -> List[Optional[str]]:
    """Run :func:`review_failure` concurrently for a batch of failed rows
    (e.g. every failed page in one PDF upload), capped at
    ``HT_AI_REVIEW_MAX_CONCURRENCY`` so one large batch doesn't hammer the
    Anthropic API. Order of results matches the order of ``specs``."""
    if not specs:
        return []
    semaphore = asyncio.Semaphore(max(1, settings.ai_review_max_concurrency))

    async def _one(spec: Dict[str, Any]) -> Optional[str]:
        async with semaphore:
            return await review_failure(**spec)

    return await asyncio.gather(*(_one(spec) for spec in specs))


async def review_rows(rows_and_validations: List[Tuple[Any, Any]], tag_family: str) -> List[Any]:
    """Run AI review for every row in ``rows_and_validations`` (pairs of
    ``(PageRow | ApparelPageRow, PageValidationResult | ApparelPageValidationResult)``)
    that failed automated validation, and fold the resulting reasoning back
    into a copy of each validation result. Passed rows are left untouched
    (``reasoning`` stays ``None``) — this both matches the product
    requirement (blank when passed) and skips the API call entirely for the
    common case.

    Works for both bag (``PageRow``) and apparel (``ApparelPageRow``) rows —
    duck-typed on the fields they share; ``size`` (apparel-only) is read via
    ``getattr`` and simply omitted for bags.

    Returns a new list of validation results, same order/length as the
    input, ready to zip back with the original rows.
    """
    specs: List[Dict[str, Any]] = []
    positions: List[int] = []
    for i, (row, validation) in enumerate(rows_and_validations):
        if validation.all_checks_passed:
            continue
        scanned = {
            "DEP_DESC": row.dep_desc,
            "SRP": row.srp,
            "ITEM NAME": row.item_name,
            "SIZE": getattr(row, "size", None),
            "COLOR": row.color,
            "BRD_CODE": row.brd_code,
            "SUP_CODE": row.sup_code,
        }
        masterlist_fields = (
            masterlist_public_fields(validation.masterlist_match.row)
            if validation.masterlist_match
            else None
        )
        specs.append(
            {
                "tag_family": tag_family,
                "scanned": {k: v for k, v in scanned.items() if v},
                "masterlist": masterlist_fields,
                "issues": validation.issues,
                "method": row.method,
                "warnings": row.warnings,
            }
        )
        positions.append(i)

    reasonings = await review_failures(specs)

    updated = [v for _, v in rows_and_validations]
    for pos, reasoning in zip(positions, reasonings):
        if reasoning:
            updated[pos] = updated[pos].model_copy(update={"reasoning": reasoning})
    return updated
