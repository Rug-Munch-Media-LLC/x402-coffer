# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Rug Munch Media LLC
# --- payment_claim.py: the value objects threaded through verify dispatch ---
"""Frozen value objects that carry a verify request between layers.

Bundling the claim into ONE object keeps every dispatch signature small without
dropping a field: ``payment_id``/``tx_hash``/``network``/``asset``/``amount_usd``
travel together, and the F4 intent-binding pair (``payer`` + ``intent_signature``)
travels as optional context. Behaviour is unchanged — these are carriers only.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PaymentClaim:
    """Everything a verify needs to know about one payment claim."""

    payment_id: str
    tx_hash: str
    network: str
    asset: str
    amount_usd: float
    caller_key: str = ""
    payer: str = ""
    intent_signature: str = ""


@dataclass(frozen=True)
class VerifyContext:
    """Optional, caller-supplied context appended to the public verify call."""

    caller_key: str = ""
    payer: str = ""
    intent_signature: str = ""
