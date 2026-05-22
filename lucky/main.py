"""CLI 진입점.

사용 예:
    python -m lucky.main --input ./input --output ./output
    python -m lucky.main --input ./input --output ./output --k 5 --mode move
    python -m lucky.main --input ./input --output ./output --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .classifier import classify
from .extractor import discover, extract
from .organizer import organize


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="lucky",
        description="PDF/PPTX 파일을 주제별로 분류",
    )
    parser.add_argument("--input", "-i", type=Path, required=True, help="입력 디렉터리")
    parser.add_argument("--output", "-o", type=Path, required=True, help="출력 디렉터리")
    parser.add_argument("--k", type=int, default=None, help="클러스터 수 (생략 시 자동)")
    parser.add_argument(
        "--mode", choices=["copy", "move"], default="copy", help="파일 정리 방식"
    )
    parser.add_argument("--dry-run", action="store_true", help="실제 이동/복사 없이 리포트만")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    if not args.input.exists() or not args.input.is_dir():
        print(f"[error] input not found: {args.input}", file=sys.stderr)
        return 2

    paths = list(discover(args.input))
    if not paths:
        print(f"[warn] no PDF/PPTX files in {args.input}", file=sys.stderr)
        return 1

    print(f"[info] extracting {len(paths)} files...", file=sys.stderr)
    docs = []
    for p in paths:
        d = extract(p)
        if d is None:
            print(f"[skip] unsupported: {p}", file=sys.stderr)
            continue
        docs.append(d)
        print(f"  - {p.name} ({d.page_count}p)", file=sys.stderr)

    if not docs:
        print("[error] no extractable documents", file=sys.stderr)
        return 1

    print("[info] classifying...", file=sys.stderr)
    result = classify(docs, k=args.k)
    print(
        f"[info] backend={result.embedding_backend} method={result.method} "
        f"silhouette={result.silhouette:.3f} clusters={len(set(result.labels))}",
        file=sys.stderr,
    )

    report = organize(docs, result, args.output, mode=args.mode, dry_run=args.dry_run)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    sys.exit(run(parse_args()))


if __name__ == "__main__":
    main()
