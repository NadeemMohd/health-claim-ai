"""
Call the Health Claim API the way an originating system would (standard library only).

  1. Reads a sample claim JSON (customer + claim details) and the matching GP letter PDF
  2. POSTs them to /api/claims (PDF as base64)
  3. If the API answers 200, prints the result. If it answers 202 (still processing),
     polls the Durable Functions status URL until the orchestration completes.

Usage:
  python client/call_claim_api.py --claim sample_data/claims/cust-1001.json
  python client/call_claim_api.py --claim sample_data/claims/cust-1003.json \
      --url https://<func-app>.azurewebsites.net/api/claims --key <function-key>
"""
from __future__ import annotations

import argparse
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def http(method: str, url: str, body: dict | None = None, key: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    if key:
        req.add_header("x-functions-key", key)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--claim", required=True, type=Path)
    p.add_argument("--url", default="http://localhost:7071/api/claims")
    p.add_argument("--key", help="function key (not needed when running locally)")
    args = p.parse_args()

    claim_file = json.loads(args.claim.read_text())
    pdf_path = ROOT / claim_file["gp_letter_file"]
    body = {
        "customer": claim_file["customer"],
        "claim": claim_file["claim"],
        "gp_letter": {"filename": pdf_path.name,
                      "content_base64": base64.b64encode(pdf_path.read_bytes()).decode()},
    }

    print(f"POST {args.url}  (claim {body['claim']['claim_reference']}, letter {pdf_path.name})")
    started = time.time()
    status, payload = http("POST", args.url, body, args.key)

    if status == 202:
        status_url = payload["statusQueryGetUri"]
        print(f"202 Accepted - orchestration {payload['id']} still running, polling status...")
        while True:
            time.sleep(3)
            _, state = http("GET", status_url)
            print(f"  runtimeStatus={state.get('runtimeStatus')} custom={state.get('customStatus')}")
            if state.get("runtimeStatus") in ("Completed", "Failed", "Terminated"):
                status, payload = 200, state.get("output") or state
                break
    elif status >= 400:
        print(f"HTTP {status}")

    print(f"\n--- result after {time.time() - started:.1f}s ---")
    print(json.dumps(payload, indent=2))
    if isinstance(payload, dict) and "recommendation" in payload:
        print(f"\nRECOMMENDATION: {payload['recommendation']}  "
              f"(human review: {payload.get('requires_human_review')}, confidence: {payload.get('confidence')})")


if __name__ == "__main__":
    main()
