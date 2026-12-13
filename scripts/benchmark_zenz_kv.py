"""Compare zenz conversion after different edit histories, bypassing preview results."""
import argparse
import csv
import statistics
import time
from pathlib import Path

from kana_rewriter.core import Config, Converter


def convert(engine, source, left, right):
    try:
        return engine.convert(source, left, right)
    except ValueError as exc:
        return "ERR " + str(exc)


def benchmark(model, cases, mode):
    engine = Converter(Config(model_path=model, inference_threads=1, context_chars=16))
    convert(engine, "てすと", "", "")
    rows = []
    for index, case in enumerate(cases):
        source = case["source"]
        left, _, right = case["prompt"].removeprefix("\uee02").split("\uee00")[0].partition("\uee07")
        histories = [
            ("fresh", []),
            ("append", [source[:-1]]),
            ("correct", [source[:-1] + "あつい", source[:-1]]),
            ("delete", [source + "あつい"]),
            ("typing", [source[:i] for i in range(1, len(source))]),
        ]
        shift = index % len(histories)
        row = dict(model=model, kv=mode, source=source, mode=case["mode"], expected=case["expected"])
        for name, history in histories[shift:] + histories[:shift]:
            engine.llm._previous = None
            engine.llm.kv_mode = mode
            for previous in history:
                convert(engine, previous, left, right)
            start = time.perf_counter()
            row[name] = convert(engine, source, left, right)
            row[name + "_ms"] = (time.perf_counter() - start) * 1000
        rows.append(row)
    for name, _ in histories:
        times = sorted(row[name + "_ms"] for row in rows)
        print(model, name, len(rows), statistics.median(times), times[int(.95 * len(times))],
              sum(row[name] == row["expected"] for row in rows),
              sum(row[name] != row["fresh"] for row in rows),
              sum(row[name] != row["append"] for row in rows),
              sum(row[name].startswith("ERR") for row in rows), flush=True)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("mode", choices=["off", "context", "prefix"])
    parser.add_argument("--cases", type=Path, default=Path("build/zenz_pc.csv"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with args.cases.open(encoding="utf-8-sig") as f:
        cases = [r for r in csv.DictReader(f) if r["stage"] == "next"]
    if not cases:
        parser.error("No next-stage examples")
    print("model history count median_ms p95_ms exact vs_fresh_diff vs_append_diff errors")
    rows = benchmark(args.model, cases, args.mode)
    if args.output:
        with args.output.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
