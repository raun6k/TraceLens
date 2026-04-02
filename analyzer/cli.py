"""TraceLens CLI — distributed trace bottleneck finder."""

import argparse
import json
import logging
import sys
from typing import Any

from analyzer.trace_fetcher import fetch_traces
from analyzer.latency_analyzer import analyze_latency
from analyzer.anomaly_detector import detect_anomalies
from analyzer.llm_summarizer import summarize

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

WINDOW_MAP = {
    "15m": 15 * 60,
    "30m": 30 * 60,
    "1h": 3600,
    "3h": 3 * 3600,
    "6h": 6 * 3600,
    "12h": 12 * 3600,
    "24h": 24 * 3600,
}


def parse_window(value: str) -> int:
    """Convert a window string (e.g. '1h', '30m') to seconds."""
    if value in WINDOW_MAP:
        return WINDOW_MAP[value]
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"Invalid window '{value}'. Use formats like 1h, 30m, or an integer (seconds)."
        )


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="tracelens",
        description="TraceLens — AI-powered distributed trace bottleneck finder",
    )
    parser.add_argument(
        "--service",
        default="gateway",
        help="Service name to query in Jaeger (default: gateway)",
    )
    parser.add_argument(
        "--window",
        default="1h",
        type=parse_window,
        help="Time window to analyse (e.g. 1h, 30m, 3600). Default: 1h",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        dest="output_format",
        help="Output format: text (default) or json",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip the LLM summary step",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Max number of traces to fetch (default: 200)",
    )
    parser.add_argument(
        "--contamination",
        type=float,
        default=0.1,
        help="Isolation Forest contamination fraction (default: 0.1)",
    )
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Execute the full analysis pipeline and return results."""
    print(f"[TraceLens] Fetching traces for service='{args.service}', window={args.window}s …", file=sys.stderr)
    traces = fetch_traces(service=args.service, window_seconds=args.window, limit=args.limit)

    if not traces:
        print("[TraceLens] No traces found. Make sure the services are running and generating traffic.", file=sys.stderr)
        return {"error": "no_traces"}

    print(f"[TraceLens] Analysing {len(traces)} traces …", file=sys.stderr)
    latency_report = analyze_latency(traces)
    anomalies = detect_anomalies(traces, contamination=args.contamination)

    ai_summary = None
    if not args.no_ai:
        print("[TraceLens] Generating AI summary …", file=sys.stderr)
        ai_summary = summarize(latency_report, anomalies, args.service)

    return {
        "service": args.service,
        "window_seconds": args.window,
        "trace_count": len(traces),
        "latency": latency_report,
        "anomaly_count": len(anomalies),
        "anomalies": [
            {
                "trace_id": a["trace_id"],
                "duration_ms": round(a["duration_us"] / 1000, 2),
                "anomaly_score": a["anomaly_score"],
                "slowest_span": f"{a['slowest_span']['service_name']}::{a['slowest_span']['operation_name']}",
                "slowest_span_ms": round(a["slowest_span"]["duration_us"] / 1000, 2),
            }
            for a in anomalies
        ],
        "ai_summary": ai_summary,
    }


def print_text_report(result: dict[str, Any]) -> None:
    """Print a human-readable report to stdout."""
    sep = "─" * 60
    print(f"\n{sep}")
    print(f"  TraceLens Report — service: {result['service']}")
    print(sep)
    print(f"  Traces analysed : {result['trace_count']}")
    print(f"  Time window     : {result['window_seconds']}s")
    print(f"  Anomalies found : {result['anomaly_count']}")
    print()

    ops = result["latency"].get("operations", {})
    flagged = result["latency"].get("flagged", [])
    critical_path = result["latency"].get("critical_path", [])

    print("  Top operations by p99 latency:")
    for op in critical_path:
        stats = ops[op]
        flag = " ⚑ HIGH VARIANCE" if op in flagged else ""
        print(
            f"    {op:<55} "
            f"p50={stats['p50_ms']:>7.1f}ms  "
            f"p95={stats['p95_ms']:>7.1f}ms  "
            f"p99={stats['p99_ms']:>7.1f}ms  "
            f"n={stats['count']}{flag}"
        )

    if result["anomalies"]:
        print(f"\n  Most anomalous traces:")
        for a in result["anomalies"][:5]:
            print(
                f"    {a['trace_id'][:20]}…  "
                f"total={a['duration_ms']:.1f}ms  "
                f"slowest={a['slowest_span']} ({a['slowest_span_ms']:.1f}ms)  "
                f"score={a['anomaly_score']:.4f}"
            )

    if result.get("ai_summary"):
        print(f"\n  AI Root-Cause Summary:")
        for line in result["ai_summary"].splitlines():
            print(f"    {line}")

    print(f"\n{sep}\n")


def main() -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    result = run(args)

    if args.output_format == "json":
        print(json.dumps(result, indent=2))
    else:
        if "error" not in result:
            print_text_report(result)


if __name__ == "__main__":
    main()
