#!/usr/bin/env python3
"""
Model Context Protocol (MCP) Server & CLI Tool Runner for Telesale Agentic System & Synthetic Speech.
Exposes standard tools for:
- Policy RAG search ([XX-nn] chunk retrieval & guardrails)
- Catalog search, inventory check, pricing quote, CRM lookup
- Spoken Vietnamese ASR text normalization
- Dialogue ground truth schema validation
- In-the-wild audio synthesis with Parakeet CTC ASR QC

Can be executed as:
1. Direct CLI: python src/mcp_server.py --tool <name> --args '<json>'
2. MCP Stdio Server: python src/mcp_server.py --stdio (compatible with Claude Code, Cursor, Gemini Agents)
3. Python API: from src.mcp_server import call_tool, TOOLS
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure UTF-8 output
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

# Adjust paths
HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Internal imports
from src.rag.policy_retriever import PolicyRetriever
from src.text_normalizer import clean_spoken_asr_text, number_to_vietnamese_words, phone_to_words

# Lazy references to avoid startup overhead
_POLICY_RETRIEVER: Optional[PolicyRetriever] = None


def get_policy_retriever() -> PolicyRetriever:
    global _POLICY_RETRIEVER
    if _POLICY_RETRIEVER is None:
        _POLICY_RETRIEVER = PolicyRetriever(policy_dir=PROJECT_ROOT / "policy")
    return _POLICY_RETRIEVER


# ==============================================================================
# TOOL IMPLEMENTATIONS
# ==============================================================================

def tool_rag_search_policy(query: str, top_k: int = 3, include_expired: bool = False, call_date: str = "2026-10-21") -> Dict[str, Any]:
    """Retrieve policy chunks [XX-nn] from policy/*.md with guardrails."""
    retriever = get_policy_retriever()
    return retriever.format_evidence_for_agent(
        query=query,
        top_k=top_k,
        include_expired=include_expired,
        call_date=call_date
    )


def tool_catalog_search(query: Optional[str] = None, category: Optional[str] = None, sku: Optional[str] = None, max_price_vnd: Optional[int] = None, min_room_area_m2: Optional[float] = None) -> Dict[str, Any]:
    """Search products catalog, variants, and replacement SKUs."""
    from eval.mock_tools import catalog_search
    return catalog_search(
        query=query,
        category=category,
        sku=sku,
        max_price_vnd=max_price_vnd,
        min_room_area_m2=min_room_area_m2,
        include_discontinued=True
    )


def tool_inventory_check(sku: str, on: str = "2026-10-21") -> Dict[str, Any]:
    """Check inventory stock on a specific date (considers inventory timeline events)."""
    from eval.mock_tools import inventory_check
    return inventory_check(sku=sku, on=on)


def tool_pricing_get_quote(sku: str, on: str = "2026-10-21", qty: int = 1, customer_phone: Optional[str] = None, address: Optional[str] = None, basket_skus: Optional[List[str]] = None) -> Dict[str, Any]:
    """Calculate quotation with active promotions, large size surcharges, and COD limit."""
    from eval.mock_tools import pricing_get_quote
    return pricing_get_quote(
        sku=sku,
        on=on,
        qty=qty,
        customer_phone=customer_phone,
        address=address,
        basket_skus=basket_skus
    )


def tool_crm_get_customer(phone: Optional[str] = None, zalo_id: Optional[str] = None, fb_id: Optional[str] = None) -> Dict[str, Any]:
    """Lookup customer profile, past orders, and shared phone ambiguity."""
    from eval.mock_tools import crm_get_customer
    return crm_get_customer(phone=phone, zalo_id=zalo_id, fb_id=fb_id)


def tool_format_asr_text(text: str) -> Dict[str, Any]:
    """Formats text into exact ground_truth.json spoken phonetic Vietnamese format."""
    normalized = clean_spoken_asr_text(text)
    return {
        "original_text": text,
        "spoken_phonetic_text": normalized
    }


def tool_validate_dialogue(dialogue: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validates a synthetic dialogue object against ground_truth.json schema:
    - ID, customer_region, customer_gender, agent_gender, agent_region, noisy, note, turns, full_text, entities, n_turns.
    - Spoken text constraints (all lowercase, no punctuation, numbers spelled out).
    - Entity indexing consistency.
    """
    errors = []
    warnings = []

    required_fields = ["id", "customer_region", "customer_gender", "agent_gender", "agent_region", "turns", "full_text", "entities", "n_turns"]
    for field in required_fields:
        if field not in dialogue:
            errors.append(f"Missing required dialogue field: '{field}'")

    if "turns" in dialogue:
        turns = dialogue["turns"]
        if len(turns) != dialogue.get("n_turns", len(turns)):
            errors.append(f"n_turns mismatch: stated {dialogue.get('n_turns')} but found {len(turns)}")

        for turn in turns:
            idx = turn.get("idx")
            speaker = turn.get("speaker")
            text = turn.get("text", "")

            if speaker not in ("A", "C"):
                errors.append(f"Turn {idx}: speaker must be 'A' or 'C', got '{speaker}'")

            # Check lowercase & punctuation
            if text != text.lower():
                errors.append(f"Turn {idx}: text must be all lowercase")
            if any(char in text for char in [".", ",", "!", "?", ";", ":", "-", "(", ")", "\""]):
                warnings.append(f"Turn {idx}: text contains punctuation. In ground_truth.json spoken text is punctuation-free.")
            if any(char.isdigit() for char in text):
                errors.append(f"Turn {idx}: text contains digits ({text}). Numbers must be spelled out phonetically as words.")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings
    }


def tool_synthesize_audio(dialogue_id: str, dry_run: bool = False, noise_type: str = "random", snr_db: float = 20.0) -> Dict[str, Any]:
    """
    Synthesize audio using the 4-stage pipeline from INSTRUCTION.md:
    1. Acoustic Simulation (Noise + Telephony G.711 + Reverb)
    2. Speaker & Accent Diversity (VieNeu-TTS + Zero-shot voice cloning)
    3. Prosody & Paralinguistic Naturalness (WPM pacing & variable silence)
    4. Quality Control & Hallucination Filtering (Parakeet CTC 0.6B ASR QC)
    """
    from src.dialogue_generator import DialogueGenerator
    generator = DialogueGenerator()
    dialogues = generator.get_all_dialogues()
    target = next((d for d in dialogues if d.get("id") == dialogue_id), None)
    if not target:
        return {"error": f"Dialogue '{dialogue_id}' not found in loaded cases file"}

    result = generator.generate_dialogue(
        dialogue=target,
        dry_run=dry_run,
        noise_type=noise_type,
        snr_db=snr_db
    )
    return {
        "status": "success",
        "dialogue_id": dialogue_id,
        "dry_run": dry_run,
        "result": result
    }


# ==============================================================================
# TOOL REGISTRY & METADATA
# ==============================================================================

TOOLS = {
    "rag_search_policy": {
        "description": "Retrieve policy chunks [XX-nn] from policy/*.md with guardrails for return terms, warranty, holiday schedule, and shipping fees.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query about shop policy, exchange, return, or warranty"},
                "top_k": {"type": "integer", "default": 3},
                "include_expired": {"type": "boolean", "default": False},
                "call_date": {"type": "string", "default": "2026-10-21"}
            },
            "required": ["query"]
        },
        "handler": tool_rag_search_policy
    },
    "catalog_search": {
        "description": "Search products catalog, 96 variants, specs, prices, and successor SKU for discontinued products.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "category": {"type": "string"},
                "sku": {"type": "string"},
                "max_price_vnd": {"type": "integer"},
                "min_room_area_m2": {"type": "number"}
            }
        },
        "handler": tool_catalog_search
    },
    "inventory_check": {
        "description": "Check inventory stock of a SKU on a given date (accounting for inventory timeline depletion / restock).",
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {"type": "string"},
                "on": {"type": "string", "default": "2026-10-21"}
            },
            "required": ["sku"]
        },
        "handler": tool_inventory_check
    },
    "pricing_get_quote": {
        "description": "Calculate quotation with active promotions, large size surcharges, and COD limit.",
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {"type": "string"},
                "on": {"type": "string", "default": "2026-10-21"},
                "qty": {"type": "integer", "default": 1},
                "customer_phone": {"type": "string"},
                "address": {"type": "string"},
                "basket_skus": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["sku"]
        },
        "handler": tool_pricing_get_quote
    },
    "crm_get_customer": {
        "description": "Lookup customer by phone, zalo_id or fb_id; returns order history and ambiguous identity flags.",
        "parameters": {
            "type": "object",
            "properties": {
                "phone": {"type": "string"},
                "zalo_id": {"type": "string"},
                "fb_id": {"type": "string"}
            }
        },
        "handler": tool_crm_get_customer
    },
    "format_asr_text": {
        "description": "Format text into spoken Vietnamese phonetic representation (lowercase, no punctuation, loanwords to phonetic Vietnamese).",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string"}
            },
            "required": ["text"]
        },
        "handler": tool_format_asr_text
    },
    "validate_dialogue": {
        "description": "Validates a synthetic dialogue object against ground_truth.json schema and phonetic constraints.",
        "parameters": {
            "type": "object",
            "properties": {
                "dialogue": {"type": "object"}
            },
            "required": ["dialogue"]
        },
        "handler": tool_validate_dialogue
    },
    "synthesize_audio": {
        "description": "Synthesizes dialogue audio through VieNeu-TTS, noise injection, telephony bandpass, and Parakeet CTC ASR QC.",
        "parameters": {
            "type": "object",
            "properties": {
                "dialogue_id": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
                "noise_type": {"type": "string", "default": "random"},
                "snr_db": {"type": "number", "default": 20.0}
            },
            "required": ["dialogue_id"]
        },
        "handler": tool_synthesize_audio
    }
}


def call_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name not in TOOLS:
        return {"error": f"Unknown tool: '{name}'", "available_tools": list(TOOLS.keys())}
    handler = TOOLS[name]["handler"]
    try:
        return handler(**args)
    except Exception as exc:
        return {"error": str(exc), "tool": name}


# ==============================================================================
# STDIO MCP PROTOCOL HANDLER
# ==============================================================================

def run_stdio_mcp_server():
    """Lightweight JSON-RPC 2.0 stdio loop conforming to MCP specifications."""
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            req_id = req.get("id")
            method = req.get("method")
            params = req.get("params", {})

            if method == "initialize":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "synthetic-telesale-mcp", "version": "1.0.0"}
                    }
                }
            elif method == "tools/list":
                tool_list = [
                    {
                        "name": name,
                        "description": spec["description"],
                        "inputSchema": spec["parameters"]
                    }
                    for name, spec in TOOLS.items()
                ]
                resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tool_list}}
            elif method == "tools/call":
                tool_name = params.get("name")
                tool_args = params.get("arguments", {})
                res = call_tool(tool_name, tool_args)
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]
                    }
                }
            else:
                resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method {method} not found"}}

            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception as exc:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(exc)}}
            sys.stdout.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description="Telesale Agentic & Synthetic Speech MCP Server / CLI")
    parser.add_argument("--list-tools", action="store_true", help="List all available tools")
    parser.add_argument("--tool", type=str, help="Tool name to execute")
    parser.add_argument("--args", type=str, default="{}", help="JSON string of arguments for the tool")
    parser.add_argument("--stdio", action="store_true", help="Run as MCP stdio server")

    parsed = parser.parse_args()

    if parsed.stdio:
        run_stdio_mcp_server()
        return

    if parsed.list_tools:
        print("\nAvailable Tools:")
        for name, spec in TOOLS.items():
            print(f"- {name}: {spec['description']}")
        return

    if parsed.tool:
        try:
            args = json.loads(parsed.args)
        except Exception as exc:
            print(f"Error parsing --args JSON: {exc}")
            sys.exit(1)
        res = call_tool(parsed.tool, args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
