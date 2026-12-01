"""Command line: ``quanheng solve``, ``whatif``, ``serve`` and ``problem``.

This module is an outer layer like the server: it may start the server, the engine may not
import it. The server is imported only inside ``serve`` so that solving never loads FastAPI.
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Literal, cast

from quanheng import __version__, zh
from quanheng.choice.evaluate import MAX_SAMPLES, MIN_SAMPLES
from quanheng.choice.explain import explain_choice, explain_whatif
from quanheng.choice.solve import solve_choice
from quanheng.errors import QuanhengError, UnconfirmedInputError
from quanheng.io import load_model
from quanheng.whatif import PatchOp, compare


def _samples(value: str) -> int:
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(zh.SAMPLES_NOT_INT.format(value=value)) from None
    if not MIN_SAMPLES <= n <= MAX_SAMPLES:
        raise argparse.ArgumentTypeError(
            zh.SAMPLES_OUT_OF_RANGE.format(low=MIN_SAMPLES, high=MAX_SAMPLES, value=value)
        )
    return n


def _seed(value: str) -> int:
    try:
        seed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(zh.SEED_NOT_INT.format(value=value)) from None
    if seed < 0:
        raise argparse.ArgumentTypeError(zh.SEED_NEGATIVE.format(value=value))
    return seed


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(zh.SERVE_PORT_OUT_OF_RANGE.format(value=value)) from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(zh.SERVE_PORT_OUT_OF_RANGE.format(value=value))
    return port


def _patch_value(text: str) -> tuple[str, float]:
    target, sep, number = text.partition("=")
    if not sep or not target:
        raise argparse.ArgumentTypeError(zh.PATCH_MISSING_EQUALS.format(value=text))
    try:
        parsed = float(number)
    except ValueError:
        raise argparse.ArgumentTypeError(zh.PATCH_NOT_NUMBER.format(value=text)) from None
    if not math.isfinite(parsed):
        raise argparse.ArgumentTypeError(zh.PATCH_NOT_NUMBER.format(value=text))
    return target, parsed


class _AppendOp(argparse.Action):
    """Append a PatchOp to one shared list, keeping command-line order."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> None:
        target, value = values
        op = cast("Literal['set', 'scale', 'shift']", self.const)
        ops: list[PatchOp] = list(getattr(namespace, self.dest, None) or [])
        ops.append(PatchOp(target=target, op=op, value=value))
        setattr(namespace, self.dest, ops)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quanheng")
    parser.add_argument("--version", action="version", version=f"quanheng {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("file", type=Path, metavar="FILE")
        p.add_argument("--samples", type=_samples, default=10_000, metavar="N")
        p.add_argument("--seed", type=_seed, default=0, metavar="S")
        p.add_argument("--json", action="store_true", dest="as_json")

    common(sub.add_parser("solve"))

    whatif = sub.add_parser("whatif")
    common(whatif)
    for flag, op in (("--set", "set"), ("--scale", "scale"), ("--shift", "shift")):
        whatif.add_argument(
            flag,
            action=_AppendOp,
            const=op,
            dest="ops",
            type=_patch_value,
            metavar="TARGET=VALUE",
        )

    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=_port, default=None, metavar="PORT")
    serve.add_argument("--no-browser", action="store_false", dest="open_browser")
    serve.add_argument("--dev", action="store_true")

    problem = sub.add_parser("problem").add_subparsers(dest="problem_command", required=True)
    check = problem.add_parser("check")
    check.add_argument("file", type=Path, metavar="FILE")
    check.add_argument("--json", action="store_true", dest="as_json")
    problem.add_parser("schema")
    kit = problem.add_parser("kit")
    kit.add_argument("directory", type=Path, metavar="DIR")
    kit.add_argument("--force", action="store_true")
    draft = problem.add_parser("draft")
    draft.add_argument("file", type=Path, metavar="FILE")
    draft.add_argument("--option", action="append", dest="options", default=[], metavar="NAME")
    draft.add_argument("-o", "--output", type=Path, default=None, metavar="OUTPUT")
    return parser


def _run(args: argparse.Namespace) -> str:
    model = load_model(args.file)
    if args.command == "solve":
        result = solve_choice(model, samples=args.samples, seed=args.seed)
        return result.model_dump_json(indent=2) if args.as_json else explain_choice(model, result)
    ops: list[PatchOp] = args.ops
    comparison = compare(model, ops, samples=args.samples, seed=args.seed)
    if args.as_json:
        return comparison.model_dump_json(indent=2)
    return explain_whatif(model, comparison)


def _problem(args: argparse.Namespace) -> int:
    """``quanheng problem check``, ``schema``, ``kit`` and ``draft``."""
    if args.problem_command == "check":
        from quanheng.problem.check import check_path, render_text

        report = check_path(args.file)
        print(report.model_dump_json(indent=2) if args.as_json else render_text(report))
        return 0 if report.ok else 2  # reminders alone do not fail a file

    if args.problem_command == "draft":
        return _problem_draft(args)

    from quanheng.problem.kit import schema, write_kit

    if args.problem_command == "schema":
        print(json.dumps(schema(), ensure_ascii=False, indent=2))
        return 0
    try:
        written = write_kit(args.directory, force=args.force)
    except (QuanhengError, OSError) as exc:
        print(f"{zh.ERROR_PREFIX}{exc}", file=sys.stderr)
        return 2
    print(zh.KIT_WRITTEN.format(directory=args.directory, count=len(written)))
    return 0


def _problem_draft(args: argparse.Namespace) -> int:
    """``quanheng problem draft``: a decision draft from a problem file and option names."""
    from quanheng.io import dump_text, save_model
    from quanheng.problem.check import load_path, render_text
    from quanheng.problem.identity import content_hash
    from quanheng.problem.instantiate import instantiate

    problem, report = load_path(args.file)
    if report.findings:  # reminders are shown too; only errors stop the draft
        print(render_text(report), file=sys.stderr)
    if problem is None:
        return 2
    try:
        draft = instantiate(problem, content_hash(problem), args.options)
        if args.output is None:
            print(dump_text(draft), end="")
            return 0
        save_model(draft, args.output, overwrite=False)
    except QuanhengError as exc:
        print(f"{zh.ERROR_PREFIX}{exc}", file=sys.stderr)
        return 2
    print(zh.DRAFT_WRITTEN.format(path=args.output))
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "serve":
        from quanheng.server.run import serve

        return serve(port=args.port, open_browser=args.open_browser, dev=args.dev)
    if args.command == "problem":
        return _problem(args)
    if args.command == "whatif" and not args.ops:
        parser.error(zh.WHATIF_NO_OPS)  # exits 2, before any solve
    try:
        output = _run(args)
    except UnconfirmedInputError as exc:
        only_cells = all(target.startswith("scores.") for target in exc.targets)
        header = zh.UNCONFIRMED_HEADER if only_cells else zh.UNCONFIRMED_SUGGESTIONS_HEADER
        print(header, file=sys.stderr)
        for target in exc.targets:
            print(target, file=sys.stderr)
        return 3
    except QuanhengError as exc:
        print(f"{zh.ERROR_PREFIX}{exc}", file=sys.stderr)
        return 2
    print(output)
    return 0
