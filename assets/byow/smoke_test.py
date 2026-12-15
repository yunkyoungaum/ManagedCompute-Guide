"""Streaming smoke test for a Foundry Managed Compute deployment (route A: /openai/v1).

Measures TTFT (first content or reasoning delta), total latency, and approximate chunks/s.
Usage:
  python smoke_test.py --account <FOUNDRY_ACCOUNT> --deployment <DEPLOYMENT> [--thinking] [--max-tokens N]
"""
import argparse
import json
import time

import requests
from azure.identity import DefaultAzureCredential

SCOPE = "https://cognitiveservices.azure.com/.default"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--account", required=True)
    p.add_argument("--deployment", required=True)
    p.add_argument("--prompt", default="Explain in about 300 words how a hash map works.")
    p.add_argument("--max-tokens", type=int, default=1024)
    p.add_argument("--thinking", action="store_true", help="keep thinking mode ON (default: OFF)")
    p.add_argument("--timeout", type=int, default=600)
    a = p.parse_args()

    token = DefaultAzureCredential().get_token(SCOPE).token
    url = f"https://{a.account}.services.ai.azure.com/openai/v1/chat/completions"
    body = {
        "model": a.deployment,
        "messages": [{"role": "user", "content": a.prompt}],
        "max_tokens": a.max_tokens,
        "stream": True,
    }
    if not a.thinking:
        body["reasoning_effort"] = "none"

    start = time.perf_counter()
    ttft, chunks, finish, text = None, 0, None, []
    with requests.post(url, json=body, stream=True, timeout=a.timeout,
                       headers={"Authorization": f"Bearer {token}"}) as r:
        if r.status_code != 200:
            print(f"HTTP {r.status_code}: {r.text[:500]}")
            return
        for raw in r.iter_lines(decode_unicode=True):
            if not raw or not raw.startswith("data: "):
                continue
            data = raw[len("data: "):]
            if data == "[DONE]":
                break
            evt = json.loads(data)
            for ch in evt.get("choices", []):
                delta = ch.get("delta") or {}
                piece = delta.get("content") or delta.get("reasoning_content")
                if piece:
                    if ttft is None:
                        ttft = time.perf_counter() - start
                    chunks += 1
                    if delta.get("content"):
                        text.append(delta["content"])
                finish = ch.get("finish_reason") or finish

    total = time.perf_counter() - start
    gen = max(total - (ttft or 0), 1e-6)
    print(f"finish_reason={finish}  ttft={ttft or 0:.1f}s  total={total:.1f}s  "
          f"chunks={chunks}  ~{chunks / gen:.0f} chunks/s")
    if finish == "content_filter":
        print("NOTE: response was cut by content filtering.")
    print("---\n" + "".join(text)[:800])


if __name__ == "__main__":
    main()
