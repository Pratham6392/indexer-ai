"""Deterministic ABI analysis tool for the indexer report pipeline.

Parses Ethereum JSON-ABI files, computes function selectors and event topic
hashes via eth_utils keccak256, classifies every item, and returns a single
structured JSON blob the LLM must treat as ground truth.

Zero network access — operates entirely on local files.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Type

from crewai.tools import BaseTool
from eth_utils import keccak
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _canonical_type(component: dict) -> str:
    """Build the canonical ABI type string, recursing into tuple components."""
    base = component.get("type", "")
    if base.startswith("tuple"):
        inner = ",".join(_canonical_type(c) for c in component.get("components", []))
        suffix = base[len("tuple"):]  # e.g. "[]" or ""
        return f"({inner}){suffix}"
    return base


def _build_signature(name: str, inputs: list[dict]) -> str:
    types = ",".join(_canonical_type(inp) for inp in inputs)
    return f"{name}({types})"


def _selector(signature: str) -> str:
    return "0x" + keccak(text=signature).hex()[:8]


def _topic_hash(signature: str) -> str:
    return "0x" + keccak(text=signature).hex()


# Heuristic keyword sets for classification
_DISCOVERY_KEYWORDS = {"getpair", "getpool", "pairfor", "poolfor", "getmarket", "getvault"}
_ENUMERATION_KEYWORDS = {"allpairs", "allpairslength", "poolcount", "poollist", "allpools",
                         "allpoolslength", "nummarkets", "marketscount"}
_CREATION_EVENT_KEYWORDS = {"created", "registered", "deployed", "newpool", "newpair",
                            "newmarket", "newvault"}
_STATE_READ_KEYWORDS = {"getreserves", "token0", "token1", "totalsupply", "balanceof",
                        "decimals", "fee", "feeto", "tickspacing", "sqrtpricex96",
                        "liquidity", "slot0", "klast", "factory",
                        "price0cumulativelast", "price1cumulativelast",
                        "minimumliquidity", "asset", "dtoken"}
_STATE_CHANGE_EVENT_KEYWORDS = {"sync", "swap", "mint", "burn", "transfer", "approval",
                                "deposit", "withdraw"}


def _classify_function(name: str, mutability: str) -> list[str]:
    tags: list[str] = []
    lower = name.lower()
    is_read = mutability in ("view", "pure")
    tags.append("read" if is_read else "write")
    if is_read:
        tags.append("zero-gas")
    if lower in _DISCOVERY_KEYWORDS or any(kw in lower for kw in _DISCOVERY_KEYWORDS):
        tags.append("discovery")
    if lower in _ENUMERATION_KEYWORDS or any(kw in lower for kw in _ENUMERATION_KEYWORDS):
        tags.append("enumeration")
    if any(kw in lower for kw in _STATE_READ_KEYWORDS):
        tags.append("state-read")
    if mutability in ("nonpayable", "payable") and ("create" in lower or "deploy" in lower
                                                     or "set" in lower):
        tags.append("admin" if "set" in lower else "creation")
    return tags


def _classify_event(name: str) -> list[str]:
    tags: list[str] = []
    lower = name.lower()
    if any(kw in lower for kw in _CREATION_EVENT_KEYWORDS):
        tags.append("creation-event")
    if any(kw in lower for kw in _STATE_CHANGE_EVENT_KEYWORDS):
        tags.append("state-change-event")
    return tags if tags else ["other-event"]


# ---------------------------------------------------------------------------
# ABI parser
# ---------------------------------------------------------------------------

def _parse_abi(abi: list[dict], label: str) -> dict[str, Any]:
    functions: list[dict] = []
    events: list[dict] = []

    for entry in abi:
        etype = entry.get("type", "")

        if etype == "function":
            name = entry["name"]
            inputs = entry.get("inputs", [])
            outputs = entry.get("outputs", [])
            mutability = entry.get("stateMutability", "nonpayable")
            sig = _build_signature(name, inputs)
            sel = _selector(sig)
            out_types = [_canonical_type(o) for o in outputs]
            functions.append({
                "name": name,
                "signature": sig,
                "selector": sel,
                "inputs": [{"name": i.get("name", ""), "type": _canonical_type(i)} for i in inputs],
                "outputs": [{"name": o.get("name", ""), "type": _canonical_type(o)} for o in outputs],
                "output_types_canonical": out_types,
                "stateMutability": mutability,
                "tags": _classify_function(name, mutability),
                "source": label,
            })

        elif etype == "event":
            name = entry["name"]
            inputs = entry.get("inputs", [])
            sig = _build_signature(name, inputs)
            topic = _topic_hash(sig)
            indexed = [{"name": i.get("name", ""), "type": _canonical_type(i)}
                       for i in inputs if i.get("indexed")]
            data_params = [{"name": i.get("name", ""), "type": _canonical_type(i)}
                           for i in inputs if not i.get("indexed")]
            events.append({
                "name": name,
                "signature": sig,
                "topic0": topic,
                "indexed_params": indexed,
                "data_params": data_params,
                "tags": _classify_event(name),
                "source": label,
            })

    return {"functions": functions, "events": events}


# ---------------------------------------------------------------------------
# CrewAI tool
# ---------------------------------------------------------------------------

class ABIAnalyzerInput(BaseModel):
    """Input schema — accepts file paths to factory and pool ABI JSONs."""
    factory_abi_path: str = Field(
        ..., description="Path to the factory contract ABI JSON file."
    )
    pool_abi_path: str = Field(
        ..., description="Path to the pool/pair contract ABI JSON file."
    )


class ABIAnalyzerTool(BaseTool):
    name: str = "ABI Analyzer"
    description: str = (
        "Deterministic ABI analysis tool. Given file paths to a factory ABI "
        "and a pool ABI (JSON), it parses every function and event, computes "
        "4-byte function selectors and keccak256 event topic hashes, classifies "
        "each item (discovery, enumeration, state-read, creation-event, "
        "state-change-event, admin, zero-gas, etc.), and returns a single "
        "structured JSON blob. The output is ground truth — never invent or "
        "override these values. No network access is required."
    )
    args_schema: Type[BaseModel] = ABIAnalyzerInput

    def _run(self, factory_abi_path: str, pool_abi_path: str) -> str:
        result: dict[str, Any] = {"factory": {}, "pool": {}, "warnings": []}

        for label, path_str in [("factory", factory_abi_path), ("pool", pool_abi_path)]:
            path = Path(path_str)
            if not path.exists():
                result["warnings"].append(f"{label} ABI not found at {path_str}")
                result[label] = {"functions": [], "events": []}
                continue
            try:
                abi_data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                result["warnings"].append(f"Failed to parse {label} ABI: {exc}")
                result[label] = {"functions": [], "events": []}
                continue
            result[label] = _parse_abi(abi_data, label)

        # Summary counts
        total_fn = len(result["factory"]["functions"]) + len(result["pool"]["functions"])
        total_ev = len(result["factory"]["events"]) + len(result["pool"]["events"])
        result["summary"] = {
            "total_functions": total_fn,
            "total_events": total_ev,
            "factory_functions": len(result["factory"]["functions"]),
            "factory_events": len(result["factory"]["events"]),
            "pool_functions": len(result["pool"]["functions"]),
            "pool_events": len(result["pool"]["events"]),
        }

        return json.dumps(result, indent=2)
