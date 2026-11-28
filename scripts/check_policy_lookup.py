"""Read-only live RAG checks for two customer-facing policy questions."""

import json
import os
from uuid import uuid4

from dotenv import load_dotenv

from src.tools.live_backend import LiveTools, _knowledge_service


def main():
    load_dotenv()
    tool = LiveTools(os.environ["DATABASE_URL"], "0990000000", str(uuid4()))
    for question in ("ngày nghỉ nội bộ của shop", "đổi hàng có tốn phí không"):
        result = tool.execute("policy_search", {"query": question})
        trace = _knowledge_service(tool.dsn).last_trace if result.get("decision") == "abstain" else {}
        print(json.dumps({"query": question, "decision": result.get("decision"),
                          "reason": result.get("reason"), "error": result.get("error"),
                          "chunk_ids": [c["id"] for c in result.get("chunks", [])],
                          "required": trace.get("required_claims"),
                          "covered": trace.get("covered_claims"),
                          "coverage_failure": trace.get("coverage_failure"),
                          "LN02_in_ranking": any(h.get("parent_chunk_id") == "LN-02"
                                                 for h in trace.get("ranking", [])),
                          "LN02_filtered": [f for f in trace.get("filtered", [])
                                            if f.get("chunk_id", "").startswith("LN-02")] if trace else []}),
              flush=True)


if __name__ == "__main__":
    main()
