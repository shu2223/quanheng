"""From a problem file to a decision draft, and from a filled draft to a decision."""

import copy
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import BaseModel, ValidationError

from quanheng.choice.draft import DecisionDraft, missing, to_model
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.errors import (
    DraftIncompleteError,
    InstantiateError,
    ModelFileError,
    UnconfirmedInputError,
)
from quanheng.io import dump_text, load_model, save_model
from quanheng.problem import limits
from quanheng.problem.check import check_bytes, load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import MAX_OPTIONS, OPTION_NAME, instantiate
from quanheng.problem.model import LevelsInput, NumberInput, ProblemFile
from quanheng.server.store import MAX_BYTES

ROOT = Path(__file__).parent.parent
VALID = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
EXAMPLES = sorted(VALID.glob("*.problem.json"))
# 只有提醒的示例也是合规的文件
COMPLIANT = [*EXAMPLES, *sorted((VALID.parent / "warnings").glob("*.problem.json"))]


def load(data: bytes) -> ProblemFile:
    problem, report = load_bytes(data)
    assert problem is not None, report.findings
    return problem


def draft_of(path: Path, names: list[str] | None = None) -> tuple[ProblemFile, DecisionDraft]:
    problem = load(path.read_bytes())
    return problem, instantiate(problem, content_hash(problem), names or ["甲", "乙", "丙"])


def test_there_are_three_valid_examples() -> None:
    assert len(EXAMPLES) == 3


# ---- 每样内容的去向（设计 6.4）----


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_nothing_that_affects_the_result_arrives_unmarked(path: Path) -> None:
    problem, draft = draft_of(path)
    sources = {s.id: s for s in problem.sources}

    assert draft.schema_version == 2 and draft.title == problem.title
    assert draft.problem is not None
    assert draft.problem.model_dump() == {
        "id": problem.id,
        "version": problem.version,
        "hash": content_hash(problem),
        "title": problem.title,
    }
    assert [(o.id, o.name) for o in draft.options] == [("o1", "甲"), ("o2", "乙"), ("o3", "丙")]

    # 没有硬约束：文件里的只是建议，不复制
    assert draft.constraints == []
    # 权重每条 50，没有哪条更重；不是使用者设定的
    assert draft.weights.values == {c.id: 50.0 for c in problem.criteria}
    assert draft.weights.set_by_user is False
    assert draft.weights.consistency_ratio is None and draft.weights.pairwise is None
    assert draft.weights.certainty == "medium"
    # 关联照抄
    assert [d.model_dump() for d in draft.dependencies] == [
        {"criteria": d.criteria, "note": d.note} for d in problem.dependencies
    ]

    assert [c.id for c in draft.criteria] == [c.id for c in problem.criteria]
    for source, made in zip(problem.criteria, draft.criteria, strict=True):
        assert made.name == source.name and made.from_problem == source.id
        assert made.cap_at_good is False  # 文件不能替使用者打开这个开关
        if isinstance(source.input, NumberInput):
            assert made.unit == source.input.unit
            assert made.levels is None and made.level_order is None and made.anchors is not None
            for side in ("bad", "good"):
                suggested = getattr(source.input, side)
                origin = getattr(made.anchors, side).model_dump()
                assert getattr(made, side) == suggested.value
                assert origin["origin"] == "problem" and origin["state"] == "unconfirmed"
                assert origin["suggested"] == suggested.value
                assert origin["basis"]["reason"] == suggested.basis.reason
                assert origin["basis"]["quotes"] == [
                    {
                        "text": q.text,
                        "source": {
                            "title": sources[q.source].title,
                            "url": sources[q.source].url,
                            "publisher": sources[q.source].publisher,
                            "accessed": sources[q.source].accessed,
                        },
                    }
                    for q in suggested.basis.quotes
                ]
        else:
            assert isinstance(source.input, LevelsInput)
            assert made.anchors is None and made.levels is not None
            assert (made.bad, made.good, made.unit) == (0.0, 10.0, "")
            ids = [level.id for level in source.input.levels]
            assert [(x.id, x.label) for x in made.levels] == [
                (level.id, level.label) for level in source.input.levels
            ]
            n = len(ids)
            assert [x.score for x in made.levels] == [10 * i / (n - 1) for i in range(n)]
            assert made.level_order is not None
            assert made.level_order.model_dump() == {
                "origin": "problem",
                "suggested": ids,
                "state": "unconfirmed",
            }

    # 每个格子为空；通常拿不准的数值，初始写法是范围
    for option in draft.options:
        for source in problem.criteria:
            cell = draft.scores[option.id][source.id].model_dump()
            uncertain = isinstance(source.input, NumberInput) and source.input.usually_uncertain
            expected_value = (
                {"kind": "range", "low": None, "high": None}
                if uncertain
                else {"kind": "exact", "value": None}
            )
            assert cell == {
                "value": expected_value,
                "unit": source.input.unit if isinstance(source.input, NumberInput) else "",
                "source": {"type": "user_input"},
                "confirmed": False,
                "level": None,
            }


def test_some_example_has_an_input_that_starts_as_a_range() -> None:
    kinds = {
        cell.value.kind
        for path in EXAMPLES
        for row in draft_of(path)[1].scores.values()
        for cell in row.values()
    }
    assert kinds == {"exact", "range"}


# 决策文件里影响计算的字段。新加字段时必须归到其中一类，不然下面的测试失败。
COMPUTED = {
    "Criterion.bad",  # 问题文件的建议值：等待确认
    "Criterion.good",
    "Criterion.cap_at_good",  # 文件不能设：一律为否
    "Criterion.levels",  # 档位的顺序来自文件：等待确认
    "Level.score",  # 约定的等距，不是文件给的
    "ChoiceModel.constraints",  # 文件里的只是建议：不复制
    "Constraint.criterion",
    "Constraint.op",
    "Constraint.threshold",
    "ChoiceModel.scores",  # 每个格子为空
    "Quantity.value",
    "Exact.value",
    "Range.low",
    "Range.high",
    "ThreePoint.low",
    "ThreePoint.mode",
    "ThreePoint.high",
    "ChoiceModel.weights",  # 每条 50
    "WeightSpec.values",
    "WeightSpec.certainty",  # 默认值
    "WeightSpec.consistency_ratio",  # 空
}
# 决定引擎肯不肯计算的标记。
GATES = {
    "Criterion.anchors",
    "AnchorOrigins.bad",
    "AnchorOrigins.good",
    "ByUser.origin",
    "SuggestedAnchor.origin",
    "SuggestedAnchor.state",
    "Criterion.level_order",
    "SuggestedOrder.origin",
    "SuggestedOrder.state",
    "Quantity.source",
    "UserInput.type",
    "Quoted.type",
    "Imported.type",
    "LlmInferred.type",
    "Quantity.confirmed",
}
# 结构：有哪些候选和准则。标识还决定每个输入的随机流。
STRUCTURE = {
    "ChoiceModel.kind",
    "ChoiceModel.schema_version",
    "ChoiceModel.options",
    "ChoiceModel.criteria",
    "Option.id",
    "Criterion.id",
    "Level.id",
    "Quantity.level",  # 必须和取值一致，取值才是进入计算的
    "Exact.kind",
    "Range.kind",
    "ThreePoint.kind",
}
# 只显示或只作记录，不改变任何数字。
RECORD = {
    "ChoiceModel.title",
    "ChoiceModel.description",
    "ChoiceModel.problem",
    "ProblemRef.id",
    "ProblemRef.version",
    "ProblemRef.hash",
    "ProblemRef.title",
    "ChoiceModel.dependencies",
    "Dependency.criteria",
    "Dependency.note",
    "Option.name",
    "Option.note",
    "Criterion.name",
    "Criterion.unit",
    "Criterion.from_problem",
    "Level.label",
    "SuggestedAnchor.suggested",
    "SuggestedAnchor.basis",
    "BasisSnapshot.reason",
    "BasisSnapshot.quotes",
    "BasisQuote.text",
    "BasisQuote.source",
    "QuoteSource.title",
    "QuoteSource.url",
    "QuoteSource.publisher",
    "QuoteSource.accessed",
    "SuggestedOrder.suggested",
    "Quantity.unit",
    "Quoted.quote",
    "Imported.file",
    "Imported.location",
    "LlmInferred.reason",
    "WeightSpec.pairwise",
    "PairwiseJudgment.a",
    "PairwiseJudgment.b",
    "PairwiseJudgment.ratio",
    "WeightSpec.set_by_user",
}


def models_in(annotation: Any) -> list[type[BaseModel]]:
    """The model classes an annotation mentions, through unions, lists and dicts."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    return [m for arg in get_args(annotation) for m in models_in(arg)]


def all_fields(cls: type[BaseModel], seen: set[type[BaseModel]] | None = None) -> set[str]:
    seen = seen if seen is not None else set()
    if cls in seen:
        return set()
    seen.add(cls)
    names = {f"{cls.__name__}.{name}" for name in cls.model_fields}
    for field in cls.model_fields.values():
        for inner in models_in(field.annotation):
            names |= all_fields(inner, seen)
    return names


def test_every_field_of_a_decision_is_classified() -> None:
    groups = [COMPUTED, GATES, STRUCTURE, RECORD]
    classified = set().union(*groups)
    assert sum(len(g) for g in groups) == len(classified), "a field is in two groups"
    fields = all_fields(ChoiceModel)
    assert fields - classified == set(), "new field: decide whether it affects the computation"
    assert classified - fields == set(), "a classified field no longer exists"


def test_draft_and_decision_have_the_same_fields() -> None:
    # 草稿和决策是同一种形状，只是数值和门槛可以空着
    renamed = {
        "DecisionDraft": "ChoiceModel",
        "DraftQuantity": "Quantity",
        "DraftConstraint": "Constraint",
        "DraftExact": "Exact",
        "DraftRange": "Range",
        "DraftThreePoint": "ThreePoint",
    }
    as_decision = set()
    for name in all_fields(DecisionDraft):
        owner, field = name.split(".")
        as_decision.add(f"{renamed.get(owner, owner)}.{field}")
    assert as_decision == all_fields(ChoiceModel)


# ---- 从草稿到结果 ----


def fill(draft: DecisionDraft) -> dict[str, Any]:
    """The draft with every cell given a value; reference values still unconfirmed."""
    data = draft.model_dump()
    by_id = {c["id"]: c for c in data["criteria"]}
    for i, option in enumerate(data["options"]):
        for cid, cell in data["scores"][option["id"]].items():
            criterion = by_id[cid]
            if criterion["levels"] is not None:
                level = criterion["levels"][i % len(criterion["levels"])]
                cell["value"] = {"kind": "exact", "value": level["score"]}
                cell["level"] = level["id"]
                continue
            bad, good = criterion["bad"], criterion["good"]
            point = bad + (good - bad) * (i + 1) / (len(data["options"]) + 1)
            if cell["value"]["kind"] == "range":
                low, high = sorted((point, point + (good - bad) / 10))
                cell["value"] = {"kind": "range", "low": low, "high": high}
            else:
                cell["value"] = {"kind": "exact", "value": point}
    return data


def confirm(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    for criterion in data["criteria"]:
        for origin in (criterion["anchors"] or {}).values():
            origin["state"] = "confirmed"
        if criterion["level_order"] is not None:
            criterion["level_order"]["state"] = "confirmed"
    return data


def test_the_compliant_examples_include_those_with_reminders() -> None:
    assert len(COMPLIANT) > len(EXAMPLES)
    assert max(len(load(p.read_bytes()).criteria) for p in COMPLIANT) == 10


@pytest.mark.parametrize("path", COMPLIANT, ids=lambda p: p.name)
def test_from_draft_to_result(path: Path) -> None:
    problem, draft = draft_of(path)

    # 草稿直接转成决策会失败，报出空缺的位置
    gaps = [f"scores.{o}.{c.id}" for o in ("o1", "o2", "o3") for c in problem.criteria]
    assert missing(draft) == gaps
    with pytest.raises(DraftIncompleteError) as incomplete:
        to_model(draft)
    assert incomplete.value.missing == gaps
    with pytest.raises(ValidationError):
        ChoiceModel.model_validate(draft.model_dump())

    # 填好数值之后转成功，但引擎因为未确认而拒绝
    filled = fill(draft)
    model = to_model(DecisionDraft.model_validate(filled))
    waiting = []
    for c in problem.criteria:
        if isinstance(c.input, NumberInput):
            waiting += [f"criteria.{c.id}.bad", f"criteria.{c.id}.good"]
        else:
            waiting.append(f"criteria.{c.id}.level_order")
    assert model.unconfirmed_inputs() == waiting
    with pytest.raises(UnconfirmedInputError) as refused:
        solve_choice(model, samples=200)
    assert refused.value.targets == waiting

    # 全部确认后能算出结果
    confirmed = to_model(DecisionDraft.model_validate(confirm(filled)))
    assert confirmed.unconfirmed_inputs() == []
    result = solve_choice(confirmed, samples=500)
    assert set(result.win_rates) == {"o1", "o2", "o3"}
    assert sum(result.win_rates.values()) + result.none_feasible_share == pytest.approx(1.0)


def test_a_threshold_left_open_is_a_gap(levels_dict: dict[str, Any]) -> None:
    data = copy.deepcopy(levels_dict)
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": None}]
    data["scores"]["o2"]["rent"] = {"value": {"kind": "range", "low": 75000, "high": None}}
    data["scores"]["o1"]["light"] = {"value": {"kind": "exact", "value": None}, "level": "bright"}
    draft = DecisionDraft.model_validate(data)
    assert missing(draft) == ["scores.o1.light", "scores.o2.rent", "constraints.0.threshold"]
    data["constraints"][0]["threshold"] = 100000
    data["scores"]["o2"]["rent"]["value"]["high"] = 80000
    data["scores"]["o1"]["light"]["value"]["value"] = 10
    assert to_model(DecisionDraft.model_validate(data)) == ChoiceModel.model_validate(
        {**levels_dict, "constraints": [{"criterion": "rent", "op": "<=", "threshold": 100000}]}
    )


def test_a_draft_is_checked_like_a_decision(levels_dict: dict[str, Any]) -> None:
    # 草稿只是数值可以空着，其余的规则和决策文件相同
    assert to_model(DecisionDraft.model_validate(levels_dict)) == ChoiceModel.model_validate(
        levels_dict
    )
    edits: list[Callable[[dict[str, Any]], object]] = [
        lambda d: d["criteria"][0].pop("anchors"),
        lambda d: d["criteria"][1]["levels"][1].update(score=3),  # 档位和分数不一致
        lambda d: d["scores"]["o1"].pop("light"),
        lambda d: d.update(constraints=[{"criterion": "light", "op": ">=", "threshold": None}]),
        lambda d: d.pop("problem"),
        lambda d: d.update(schema_version=3),
    ]
    for edit in edits:
        data = copy.deepcopy(levels_dict)
        edit(data)
        with pytest.raises(ValidationError):
            DecisionDraft.model_validate(data)


def test_a_filled_draft_that_is_not_a_valid_decision(levels_dict: dict[str, Any]) -> None:
    data = copy.deepcopy(levels_dict)
    data["scores"]["o2"]["rent"] = {"value": {"kind": "range", "low": 9, "high": 1}}
    draft = DecisionDraft.model_validate(data)  # 没填完的范围可以先存着，填反了也只是草稿
    assert missing(draft) == []
    with pytest.raises(ValidationError):
        to_model(draft)


# ---- 候选的名称 ----


def test_option_names(problem_dict: dict[str, Any]) -> None:
    problem = load(json.dumps(problem_dict).encode("utf-8"))
    digest = content_hash(problem)
    draft = instantiate(problem, digest, ["  甲 ", "乙\n"])
    assert [o.name for o in draft.options] == ["甲", "乙"]
    twenty = [f"房子 {i}" for i in range(MAX_OPTIONS)]
    assert [o.id for o in instantiate(problem, digest, twenty).options] == [
        f"o{i}" for i in range(1, 21)
    ]
    for names in ([], ["甲"], [*twenty, "再来一个"], ["甲", "  "], ["甲", "乙", " 甲"]):
        with pytest.raises(InstantiateError):
            instantiate(problem, digest, names)


RLO = "\U0000202e"  # 从右到左强制：能把 "gnp.exe" 显示成别的样子
ZWSP = "\U0000200b"  # 零宽空格：看不见
NAME_LIMIT = OPTION_NAME.max_len


@pytest.mark.parametrize(
    ("names", "said"),
    [
        (["a\x00b", "乙"], "第 1 个候选的名称里有不允许出现的字符：U+0000（控制字符）"),
        (["甲", "c\nd"], "第 2 个候选的名称里有换行，名称只能写成一行"),
        (["甲", "乙", "c\rd"], "第 3 个候选的名称里有换行，名称只能写成一行"),
        ([RLO + "gnp.exe", "乙"], "第 1 个候选的名称里有不允许出现的字符：U+202E（双向控制符）"),
        ([ZWSP, "乙"], "第 1 个候选的名称里有不允许出现的字符：U+200B（零宽空格）"),
        (["甲", "甲" + ZWSP], "第 2 个候选的名称里有不允许出现的字符：U+200B（零宽空格）"),
        (["甲", "乙\U0000e000"], "第 2 个候选的名称里有不允许出现的字符：U+E000（私用区字符）"),
        (["甲", "乙\U00000378"], "第 2 个候选的名称里有不允许出现的字符：U+0378（没有分配的码位）"),
        (["甲", "乙", "长" * 41], "第 3 个候选的名称有 41 个字符，超过了 40 个的上限"),
        (["x" * 100_000, "乙"], "第 1 个候选的名称有 100000 个字符，超过了 40 个的上限"),
        (["甲", "乙", " 甲"], "第 3 个候选的名称和第 1 个重复：甲"),
        (["甲", "  "], "第 2 个候选的名称是空的"),
    ],
)
def test_option_names_follow_the_rules_of_a_single_line_text(
    problem_dict: dict[str, Any], names: list[str], said: str
) -> None:
    # 候选的名称和问题文件里的单行文字守同样的规则（P302、P303、P304），拒绝时说是第几个。
    problem = load(json.dumps(problem_dict).encode("utf-8"))
    with pytest.raises(InstantiateError) as refused:
        instantiate(problem, content_hash(problem), names)
    assert str(refused.value).startswith(said)
    assert str(refused.value).isprintable()  # safe to print on a terminal


def test_an_option_name_may_be_as_long_as_the_limit(problem_dict: dict[str, Any]) -> None:
    problem = load(json.dumps(problem_dict).encode("utf-8"))
    assert NAME_LIMIT == limits.TEXTS["Excluded.name"].max_len == 40
    longest = ["长" * NAME_LIMIT, WIDE * NAME_LIMIT]  # counted in characters, not bytes
    draft = instantiate(problem, content_hash(problem), longest)
    assert [o.name for o in draft.options] == longest
    with pytest.raises(InstantiateError, match="第 2 个候选"):
        instantiate(problem, content_hash(problem), ["甲", WIDE * (NAME_LIMIT + 1)])


@pytest.mark.parametrize(
    "pair",
    [
        ("甲", "甲 "),
        ("甲", "\U00003000甲"),  # 全角空格
        ("A", "a"),
        ("\U000000e9", "e\U00000301"),  # "é" 的两种写法：一个字符，或者字母加组合符号
    ],
)
def test_two_option_names_are_the_same_when_the_checker_would_say_so(
    problem_dict: dict[str, Any], pair: tuple[str, str]
) -> None:
    # 两个名称算不算重复，和校验器判断两条准则重名（P205）用的是同一种比较。
    problem = load(json.dumps(problem_dict).encode("utf-8"))
    as_criteria = copy.deepcopy(problem_dict)
    as_criteria["criteria"][0]["name"], as_criteria["criteria"][1]["name"] = pair
    report = check_bytes(json.dumps(as_criteria).encode("utf-8"))
    same_for_the_checker = "P205" in [f.rule for f in report.findings]
    try:
        instantiate(problem, content_hash(problem), list(pair))
        same_for_options = False
    except InstantiateError as refused:
        assert "重复" in str(refused)
        same_for_options = True
    assert same_for_options == same_for_the_checker


# ---- 上限 ----

WIDE = "\U00020000"  # 一个允许的可见字符，UTF-8 里占 4 个字节，是最长的一类


def ascii_at_every_limit(build: Callable[..., dict[str, Any]], kind: str) -> dict[str, Any]:
    """Every list and every text as long as the rules allow, one byte per character."""
    made: dict[str, Any] = build(kind)
    return made


def wide_where_it_is_copied(build: Callable[..., dict[str, Any]], kind: str) -> dict[str, Any]:
    """The file that makes the largest decision for its size.

    With 4-byte characters a file cannot be at every limit: it would pass the 262,144 bytes a
    file may have. So what is only shown (definitions, scope, the typical range, the excluded
    factors, suggested constraints) is cut to the minimum, and what is copied into a decision
    stays at its limit. All quotes cite one source with the longest title, address and
    publisher: a decision repeats those for every quote.
    """
    data: dict[str, Any] = build(kind, WIDE)
    data["summary"] = WIDE
    data["scope"] = {"applies_to": [WIDE]}
    data["options"]["guidance"] = WIDE
    data["sources"] = data["sources"][:1]
    data["constraints"] = []
    data["excluded"] = []
    for criterion in data["criteria"]:
        for key in ("definition", "why", "how_to_get"):
            criterion[key] = WIDE
        given = criterion["input"]
        if given["type"] == "number":
            del given["typical"]
            for side in ("bad", "good"):
                for quote in given[side]["basis"]["quotes"]:
                    quote["source"] = "s0"
        else:
            for level in given["levels"]:
                level["description"] = ""
    return data


@pytest.mark.parametrize("kind", ["number", "levels"])
@pytest.mark.parametrize("shape", [ascii_at_every_limit, wide_where_it_is_copied])
def test_a_decision_built_from_the_largest_files_fits_the_store(
    at_the_limits: Callable[..., dict[str, Any]],
    shape: Callable[[Callable[..., dict[str, Any]], str], dict[str, Any]],
    kind: str,
) -> None:
    source = json.dumps(shape(at_the_limits, kind), ensure_ascii=False).encode("utf-8")
    assert check_bytes(source).errors == []
    problem = load(source)
    # 候选的名称是使用者起的，建草稿时最长 NAME_LIMIT 个字符；这里都写满，用 4 字节的字符
    names = [f"{i:02d}".ljust(NAME_LIMIT, WIDE) for i in range(MAX_OPTIONS)]
    draft = instantiate(problem, content_hash(problem), names)
    data = confirm(draft.model_dump(mode="json"))
    longest = -1e15 / 3  # 写出来最长的一类数字
    for row in data["scores"].values():
        for cid, cell in row.items():
            criterion = next(c for c in data["criteria"] if c["id"] == cid)
            if criterion["levels"] is None:
                cell["value"] = {
                    "kind": "three_point",
                    "low": longest,
                    "mode": longest / 2,
                    "high": longest / 4,
                }
            else:
                level = criterion["levels"][-1]
                cell["value"] = {"kind": "exact", "value": level["score"]}
                cell["level"] = level["id"]
    data["weights"]["values"] = {cid: -longest for cid in data["weights"]["values"]}
    model = to_model(DecisionDraft.model_validate(data))
    assert len(model.options) == MAX_OPTIONS == 20 and len(model.criteria) == 10
    stored = dump_text(model).encode("utf-8")  # 服务层保存决策时也是这个写法
    assert len(stored) <= MAX_BYTES
    assert solve_choice(model, samples=100, analyses=False).win_rates


def test_the_wide_file_is_close_to_the_size_limit(
    at_the_limits: Callable[..., dict[str, Any]],
) -> None:
    # 上面那份"最大的决策"确实贴着文件大小的上限：再长一点就不合规了
    data = wide_where_it_is_copied(at_the_limits, "number")
    size = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    assert 0.8 * limits.MAX_BYTES <= size <= limits.MAX_BYTES


# ---- 界面读得进去 ----


def test_draft_json_has_the_shape_the_interface_reads() -> None:
    # web/src/model/draft.ts 的 normalize 读这些键；第三部分的前端测试里再验证一次。
    _, draft = draft_of(VALID / "rent-one-room-tokyo.problem.json")
    data = json.loads(json.dumps(draft.model_dump(mode="json")))
    assert data["kind"] == "choice"
    assert all(set(o) == {"id", "name", "note"} for o in data["options"])
    for c in data["criteria"]:
        assert {"id", "name", "unit", "bad", "good", "cap_at_good"} <= set(c)
    for option in data["options"]:
        for c in data["criteria"]:
            cell = data["scores"][option["id"]][c["id"]]
            assert {"value", "unit", "source", "confirmed"} <= set(cell)
            assert cell["source"] == {"type": "user_input"} and cell["confirmed"] is False
            assert cell["value"] in (
                {"kind": "exact", "value": None},
                {"kind": "range", "low": None, "high": None},
            )
    assert data["constraints"] == []
    assert {"values", "certainty", "consistency_ratio", "pairwise"} <= set(data["weights"])


# ---- 命令行 ----


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quanheng", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


RENT = str(VALID / "rent-one-room-tokyo.problem.json")


def test_draft_command_prints_the_draft() -> None:
    p = run("problem", "draft", RENT, "--option", "樱花庄", "--option", "站前公寓")
    assert p.returncode == 0 and p.stderr == ""
    _, expected = draft_of(Path(RENT), ["樱花庄", "站前公寓"])
    assert DecisionDraft.model_validate_json(p.stdout) == expected
    assert "樱花庄" in p.stdout  # 中文原样写出，不转义


def test_draft_command_writes_a_file_and_keeps_an_existing_one(tmp_path: Path) -> None:
    out = tmp_path / "decision.json"
    args = ["problem", "draft", RENT, "--option", "甲", "--option", "乙", "-o", str(out)]
    p = run(*args)
    assert p.returncode == 0 and str(out) in p.stdout
    written = out.read_bytes()
    assert written.endswith(b"\n") and b"\r" not in written
    assert DecisionDraft.model_validate_json(written) == draft_of(Path(RENT), ["甲", "乙"])[1]
    # 再运行一次不会盖掉已经在填的文件
    out.write_text("我填到一半", encoding="utf-8")
    p = run(*args)
    assert p.returncode == 2 and "Traceback" not in p.stderr and str(out) in p.stderr
    assert out.read_text(encoding="utf-8") == "我填到一半"


def test_draft_command_refuses_a_file_with_errors(tmp_path: Path) -> None:
    bad = ROOT / "src/quanheng/problem/kit/examples/invalid/P105-weights.problem.json"
    out = tmp_path / "decision.json"
    p = run("problem", "draft", str(bad), "--option", "甲", "--option", "乙", "-o", str(out))
    assert p.returncode == 2 and p.stdout == "" and not out.exists()
    assert "P105" in p.stderr and "Traceback" not in p.stderr
    p = run("problem", "draft", "no-such-file.problem.json", "--option", "甲", "--option", "乙")
    assert p.returncode == 2 and "P000" in p.stderr


def test_draft_command_shows_reminders_and_still_writes(tmp_path: Path) -> None:
    warned = ROOT / "src/quanheng/problem/kit/examples/warnings/P905-no-sources.problem.json"
    if not warned.exists():
        warned = next((ROOT / "src/quanheng/problem/kit/examples/warnings").glob("P905*"))
    p = run("problem", "draft", str(warned), "--option", "甲", "--option", "乙")
    assert p.returncode == 0 and "P905" in p.stderr
    assert DecisionDraft.model_validate_json(p.stdout).problem is not None


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["--option", "甲"],
        ["--option", "甲", "--option", "甲"],
        ["--option", "甲", "--option", " "],
        ["--option", "甲", "--option", "乙" + ZWSP],
        ["--option", "甲", "--option", RLO + "gnp.exe"],
        ["--option", "甲", "--option", "两行\n的名称"],
        ["--option", "甲", "--option", "长" * 41],
    ],
)
def test_draft_command_refuses_bad_option_names(options: list[str]) -> None:
    p = run("problem", "draft", RENT, *options)
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr
    assert p.stderr.startswith("错误：")
    # One line that can be read: nothing invisible is echoed back to the terminal.
    assert p.stderr.count("\n") == 1 and p.stderr.strip().isprintable()
    if len(options) == 4:
        assert "第 2 个候选的名称" in p.stderr


def test_solving_an_unfinished_draft_says_what_is_missing(tmp_path: Path) -> None:
    out = tmp_path / "decision.json"
    run("problem", "draft", RENT, "--option", "甲", "--option", "乙", "-o", str(out))
    with pytest.raises(ModelFileError) as exc:
        load_model(out)
    lines = str(exc.value).split("\n")
    assert "还没有填完" in lines[0]
    assert lines[1:3] == ["scores.o1.rent", "scores.o1.commute"] and len(lines) == 11
    p = run("solve", str(out))
    assert p.returncode == 2 and "scores.o2.noise" in p.stderr and "Traceback" not in p.stderr


def test_from_problem_file_to_result_on_the_command_line(tmp_path: Path) -> None:
    out = tmp_path / "decision.json"
    run("problem", "draft", RENT, "--option", "甲", "--option", "乙", "-o", str(out))
    filled = fill(DecisionDraft.model_validate_json(out.read_bytes()))
    out.write_text(json.dumps(filled, ensure_ascii=False), encoding="utf-8")
    p = run("solve", str(out), "--samples", "500")
    assert p.returncode == 3 and "criteria.rent.bad" in p.stderr
    out.write_text(json.dumps(confirm(filled), ensure_ascii=False), encoding="utf-8")
    p = run("solve", str(out), "--samples", "500")
    assert p.returncode == 0 and p.stderr == ""
    assert p.stdout.splitlines()[0] == "在东京租一居室，这几套房子选哪套？"


def test_a_name_that_cannot_be_saved_is_refused(
    problem_dict: dict[str, Any], tmp_path: Path
) -> None:
    # 命令行参数编码不对时，Python 给出的字符串里带着孤立的代理字符
    problem = load(json.dumps(problem_dict).encode("utf-8"))
    with pytest.raises(InstantiateError, match="第 2 个候选"):
        instantiate(problem, content_hash(problem), ["甲", "乙\udcff"])
    # 保存时也不留下空文件
    draft = instantiate(problem, content_hash(problem), ["甲", "乙"])
    broken = draft.model_copy(update={"title": "标题\udcff"})
    out = tmp_path / "draft.json"
    with pytest.raises(ModelFileError, match="UTF-8"):
        save_model(broken, out, overwrite=False)
    assert not out.exists()
    save_model(draft, out, overwrite=False)
    assert out.read_bytes() == dump_text(draft).encode("utf-8")
