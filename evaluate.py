#!/usr/bin/env python3
"""Score a single OpenAI-compatible reviewer on AIRBench using Python 3.9+."""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import lzma
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
PAPERS = 117
DATA_HASHES = {
    "001-039.jsonl.xz": "44478c8cf4a3a59f4a1c9fe8ff80c8b65b06ff3be90195ca3e575cf13b10e445",
    "040-078.jsonl.xz": "e63cb25097b69983fbeb44ce06d9b82c32b0f2d9d96b519730c0929a7a21442b",
    "079-117.jsonl.xz": "59b76714bbcbbac06fa7bf28c4972032c07014138e9a45af8f2b48e0bbef2369",
}
PROMPT_HASH = "907f3386ecce1e4949617bad728e9a401ee1ae8228d1dd0cc151ecb472349491"


def load_inputs():
    """Load the review prompt and manuscripts indexed by paper and version."""
    prompt = (DATA / "prompt.txt").read_bytes()
    if hashlib.sha256(prompt).hexdigest() != PROMPT_HASH:
        raise ValueError("Prompt checksum mismatch. Restore data/prompt.txt.")
    rows = []
    for filename, digest in DATA_HASHES.items():
        data = (DATA / filename).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Dataset checksum mismatch. Restore data/{filename}.")
        rows.extend(json.loads(line) for line in lzma.decompress(data).splitlines())
    tasks = {}
    for row in sorted(rows, key=lambda r: r["order"]):
        key = row["paper"], row["version"]
        if key in tasks or not row["text"].strip():
            raise ValueError("Duplicate or empty manuscript.")
        tasks[key] = row["text"]
    if tasks.keys() != {(p, v) for p in range(1, PAPERS + 1) for v in "HAC"}:
        raise ValueError("Expected 117 complete H/A/C triples.")
    return prompt.decode("utf-8"), tasks


FIELDS = (
    "summary",
    "soundness",
    "presentation",
    "contribution",
    "strengths",
    "weaknesses",
    "questions",
    "rating",
    "confidence",
)

ALLOWED_SCORES = {
    "soundness": {1, 2, 3, 4},
    "presentation": {1, 2, 3, 4},
    "contribution": {1, 2, 3, 4},
    "rating": {0, 2, 4, 6, 8, 10},
    "confidence": {1, 2, 3, 4, 5},
}

HEADING_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}[ \t]*)?(?:\*{1,3}[ \t]*)?"
    r"(Summary|Soundness|Presentation|Contribution|Strengths|Weaknesses|Questions|"
    r"Overall\s+Rating|Rating|Confidence)"
    r"(?:[ \t]*\*{1,3})?[ \t]*(?::[ \t]*(.*)|$)"
)


def normalized_field(label: str) -> str:
    value = re.sub(r"\s+", " ", label.strip().lower())
    return "rating" if value == "overall rating" else value


def raw_leading_score(value: str) -> int | None:
    """Read the score from a review field."""
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    candidates = []
    if lines:
        candidates.append(lines[0])
    candidates.append(value[:500])
    patterns = (
        r"^(?:[-*]\s*)?(?:\*\*)?\s*(\d{1,2})(?:\.0)?(?!\.\d)\s*(?:/\s*\d{1,2})?\b",
        r"(?i)(?:\*\*)?\s*(?:score|rating|soundness|presentation|contribution|confidence)"
        r"\s*[:=]\s*(?:\*\*)?\s*(\d{1,2})(?:\.0)?(?!\.\d)\b",
    )
    for candidate in candidates:
        for pattern in patterns:
            match = re.search(pattern, candidate)
            if match:
                return int(match.group(1))
    explicit_self_rating = re.search(
        r"(?i)\bI\s+(?:would\s+)?rate\s+"
        r"(?:this|the\s+(?:paper|work|soundness|presentation|contribution))?"
        r"\s*(?:section\s*)?(?:as|at)\s*(?:\*\*)?\s*(\d{1,2})(?:\.0)?(?!\.\d)\b",
        value,
    )
    if explicit_self_rating:
        return int(explicit_self_rating.group(1))
    return None


def field_score(name, value):
    # A response may repeat all options and mark one, or answer below the list.
    options = list(re.finditer(
        r"(?m)^[ \t]*[-*][ \t]+(\*\*)?[ \t]*(\d{1,2})(?:\.0)?"
        r"(?=[ \t]*(?:[:(/]|$))", value,
    ))
    if len(options) > 1:
        marked = [int(m[2]) for m in options if m[1]]
        answer = value[options[-1].end():].partition("\n")[2].strip()
        selected = raw_leading_score(answer) if answer else None
        if len(marked) == 1:
            if selected is not None and selected != marked[0]:
                return None
            selected = marked[0]
        elif 0 < len(marked) < len(options):
            return None
        return selected if selected in ALLOWED_SCORES[name] else None

    number = int(options[0][2]) if options else raw_leading_score(value)
    if number in ALLOWED_SCORES[name]:
        return number
    if name != "rating":
        return None
    # Match off-scale ratings to a single verbal anchor on the first line.
    lowered = next(
        (line.strip().lower() for line in value.splitlines() if line.strip()),
        "",
    )
    anchors = (
        ("strong reject", 0),
        ("marginally below", 4),
        ("slightly below", 4),
        ("marginally above", 6),
        ("slightly above", 6),
        ("strong accept", 10),
        ("reject, not good enough", 2),
        ("accept, good paper", 8),
    )
    matches = {score for anchor, score in anchors if anchor in lowered}
    return matches.pop() if len(matches) == 1 else None


def parse_rating(content: str) -> int | None:
    """Return the overall rating from a complete review form."""
    think_block_re = re.compile(
        r"<(?P<tag>(?:[A-Za-z0-9_.-]+:)?think)>.*?</(?P=tag)>\s*",
        flags=re.I | re.S,
    )
    parse_content = think_block_re.sub("", content)
    parse_content = re.sub(
        r"^\s*</(?:[A-Za-z0-9_.-]+:)?think>\s*",
        "",
        parse_content,
        flags=re.I,
    )
    raw_matches = list(HEADING_RE.finditer(parse_content))

    # Subscore sections may contain their own Rating headings.
    named_matches = [
        (match, normalized_field(match.group(1))) for match in raw_matches
    ]
    anchors = [
        match.start()
        for match, name in named_matches
        if name in {"strengths", "weaknesses", "questions"}
    ]
    anchor = max(anchors) if anchors else None
    confidence_starts = [
        match.start()
        for match, name in named_matches
        if name == "confidence" and (anchor is None or match.start() > anchor)
    ]
    confidence_start = min(confidence_starts) if confidence_starts else None
    rating_matches = [match for match, name in named_matches if name == "rating"]
    if anchor is not None:
        overall_candidates = [
            match
            for match in rating_matches
            if match.start() > anchor
            and (confidence_start is None or match.start() < confidence_start)
        ]
        overall_rating_start = (
            overall_candidates[-1].start() if overall_candidates else None
        )
    else:
        markdown_heading_candidates = [
            match
            for match in rating_matches
            if match.group(0).lstrip().startswith("#")
            and (confidence_start is None or match.start() < confidence_start)
        ]
        fallback_candidates = markdown_heading_candidates or rating_matches
        overall_rating_start = (
            fallback_candidates[-1].start() if fallback_candidates else None
        )
    matches = [
        match
        for match in raw_matches
        if normalized_field(match.group(1)) != "rating"
        or match.start() == overall_rating_start
    ]

    sections: dict[str, str] = {}
    for index, match in enumerate(matches):
        name = normalized_field(match.group(1))
        start = match.end()
        finish = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(parse_content)
        )
        same_line = (match.group(2) or "").strip()
        following = parse_content[start:finish].strip()
        value = "\n".join(part for part in (same_line, following) if part).strip()
        # An echoed prompt may precede a shorter, filled-in score section.
        if name in ALLOWED_SCORES or name not in sections or len(value) > len(sections[name]):
            sections[name] = value

    if not all(field in sections for field in FIELDS):
        return None
    scores = {name: field_score(name, sections[name]) for name in ALLOWED_SCORES}
    return scores["rating"] if None not in scores.values() else None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(url, key, timeout, attempts, payload=None):
    """Send a JSON request directly to the specified endpoint."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    if key:
        req.add_unredirected_header("Authorization", "Bearer " + key)
    for attempt in range(attempts):
        try:
            with opener.open(req, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code}"
            if exc.code not in (408, 409, 425, 429, 500, 502, 503, 504):
                break
        except (OSError, ValueError):
            reason = "network error or invalid JSON"
        if attempt + 1 < attempts:
            time.sleep(min(30, 2**attempt))
    endpoint = "GET /models" if body is None else "POST /chat/completions"
    hint = " Specify --model MODEL_ID if discovery is unavailable." if body is None else ""
    raise RuntimeError(f"{endpoint} failed ({reason}). Check the URL and access.{hint}")


def normalize_url(url: str) -> str:
    try:
        parts = urllib.parse.urlsplit(url)
        valid = (
            parts.scheme in {"http", "https"} and parts.hostname
            and parts.port != 0 and parts.username is None
            and not parts.query and not parts.fragment
        )
    except ValueError:
        valid = False
    if not valid or not url.isprintable() or any(c.isspace() for c in url):
        raise ValueError("Use an HTTP(S) API URL without credentials, query or fragment.")
    path = parts.path.rstrip("/").removesuffix("/chat/completions")
    return parts._replace(path=path or "/v1").geturl()


def discover_model(base_url: str, api_key: str, timeout: int) -> str:
    data = api(base_url + "/models", api_key, min(timeout, 30), 1)
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or data.get("has_more"):
        raise ValueError("No complete model list available. Specify --model MODEL_ID.")
    models = []
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            raise ValueError("Invalid model list. Specify --model MODEL_ID.")
        if name not in models:
            models.append(name)
    if len(models) == 1:
        return models[0]
    if not sys.stdin.isatty():
        raise ValueError(f"Found {len(models)} models. Specify --model MODEL_ID.")
    for index, name in enumerate(models, 1):
        print(f"  {index}. {name}")
    choice = input("Choose the reviewer by number: ").strip()
    if not choice.isdecimal() or not 1 <= int(choice) <= len(models):
        raise ValueError("Invalid choice. No manuscripts sent.")
    return models[int(choice) - 1]


def review(manuscript, prompt, args, key):
    payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": prompt + manuscript}],
        "max_tokens": args.max_tokens,
        "stream": False,
    }
    for _ in range(args.max_format_attempts):
        result = api(args.base + "/chat/completions", key, args.timeout, args.retries, payload)
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") == "length":
                continue
        except (KeyError, AttributeError, IndexError, TypeError):
            raise RuntimeError("Expected an OpenAI Chat Completions response.") from None
        if isinstance(content, list):
            content = "".join(part if isinstance(part, str) else part.get("text", "")
                              for part in content if isinstance(part, (str, dict)))
        if isinstance(content, str):
            rating = parse_rating(content)
            if rating is not None:
                return rating
    raise RuntimeError("Incomplete ICLR form after retries. Check model output and context length.")


def evaluate(tasks, prompt, args, key):
    ratings = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(review, body, prompt, args, key): pair for pair, body in tasks.items()}
        try:
            for job in as_completed(jobs):
                ratings[jobs[job]] = job.result()
                count = len(ratings)
                if count % 25 == 0 or count == len(tasks):
                    print(f"{count}/{len(tasks)} reviews complete", file=sys.stderr, flush=True)
        finally:
            for job in jobs:
                job.cancel()
    return ratings


def win_rate(ratings, version):
    """Count ties as half wins and bootstrap by paper."""
    values = []
    for paper in range(1, PAPERS + 1):
        delta = ratings[paper, version] - ratings[paper, "H"]
        values.append(1.0 if delta > 0 else 0.5 if delta == 0 else 0.0)
    rng = random.Random({"A": 20270724, "C": 20271724}[version])
    draws = sorted(sum(rng.choices(values, k=PAPERS)) / PAPERS for _ in range(10_000))
    return sum(values) / PAPERS, draws[250], draws[9750]


def reference_panel():
    """Load the reference scores and ranking rules if available."""
    if not (DATA / "scores.csv").is_file() or not (DATA.parent / "reproduce.py").is_file():
        return None
    # Load the bundled ranking rules even when Python runs in isolated mode.
    sys.path.insert(0, str(DATA.parent))
    try:
        import reproduce
    finally:
        sys.path.pop(0)
    return reproduce, reproduce.load()


def report(ratings, reference):
    for version in ("A", "C"):
        score, low, high = win_rate(ratings, version)
        deltas = [ratings[p, version] - ratings[p, "H"] for p in range(1, PAPERS + 1)]
        if version == "A":
            secondary = f"Mean |A-H|: {sum(abs(d) for d in deltas) / PAPERS:.3f}"
        else:
            secondary = f"Mean C-H: {sum(deltas) / PAPERS:+.3f}"
        result = f"{version}/H: {score:.1%} (95% CI {low:.1%} to {high:.1%}) | {secondary}"
        if reference is not None:
            board, scores = reference
            keys = board.reviewer_keys(scores, version)
            place = board.rank(board.rank_key(version, deltas), keys.values())
            result += f" | Rank vs {len(keys)} references: {place}"
        print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    url = parser.add_mutually_exclusive_group(required=True)
    url.add_argument("url", nargs="?", help="API base URL or full Chat Completions URL")
    url.add_argument("--base-url", help="Alias for the positional URL")
    parser.add_argument("--model", help="Reviewer ID. Omit for automatic discovery.")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--retries", type=int, default=5)
    parser.add_argument("--max-format-attempts", type=int, default=3)
    args = parser.parse_args()
    if min(args.workers, args.max_tokens, args.timeout, args.retries, args.max_format_attempts) < 1:
        parser.error("All numeric options must be positive.")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.api_key_env):
        parser.error("--api-key-env expects an environment variable name.")
    args.base = normalize_url(args.url or args.base_url or "")
    prompt, tasks = load_inputs()
    reference = reference_panel()
    key = os.environ.get(args.api_key_env)
    if key is None and sys.stdin.isatty():
        key = getpass.getpass("API key (hidden, Enter for none): ").strip()
    if key and any(not 33 <= ord(c) <= 126 for c in key):
        parser.error("Invalid API key. Check whitespace and non-ASCII characters.")
    args.model = args.model or discover_model(args.base, key, args.timeout)
    if not args.model.isprintable() or not args.model.strip():
        parser.error("Invalid model ID.")
    print(f"AIRBench | {args.model} | {PAPERS} matched papers", file=sys.stderr, flush=True)
    ratings = evaluate(tasks, prompt, args, key)
    report(ratings, reference)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    try:
        main()
    except (ValueError, RuntimeError, OSError, EOFError, lzma.LZMAError) as exc:
        raise SystemExit(f"AIRBench: {exc}") from None
    except KeyboardInterrupt:
        raise SystemExit("Cancelled. No scores saved.") from None
