"""Business tools the agent may call: schemas, permissions and bounded execution live here."""

from __future__ import annotations

import ast
import asyncio
from dataclasses import dataclass
from fractions import Fraction
import operator
from typing import Awaitable, Callable
import unicodedata
import warnings

from safety.policy import RISK_LEVELS

EXPRESSION_LIMIT = 200
POWER_LIMIT = 1000
_RISK_RANK = {risk_level: rank for rank, risk_level in enumerate(RISK_LEVELS)}


class ToolFailure(ValueError):
    """A tool call could not run; the text is safe to show the model so it can recover."""


@dataclass(frozen=True)
class ToolResult:
    name: str
    output: str
    ok: bool = True


ToolRunner = Callable[[dict], Awaitable[ToolResult]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict
    run: ToolRunner
    timeout: float = 5.0
    tasks: frozenset[str] = frozenset({"learning"})
    max_risk: str = "low"
    reserve: int = 600
    """Characters of context this tool's result may add; the generation budget keeps room for it."""

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


def validate_arguments(schema: dict, arguments: object) -> dict:
    """Check a JSON-schema subset: object, required, string/number/integer/boolean/array, enum, maxLength, additionalProperties."""
    if not isinstance(arguments, dict):
        raise ToolFailure("参数必须是 JSON 对象")
    properties = schema.get("properties", {})
    if unknown := sorted(set(arguments) - set(properties)):
        raise ToolFailure(f"未知的参数 {unknown}")
    if missing := sorted(set(schema.get("required", ())) - set(arguments)):
        raise ToolFailure(f"缺少参数 {missing}")
    types = {"string": str, "number": (int, float), "integer": int, "boolean": bool, "array": list, "object": dict}
    for key, value in arguments.items():
        rule = properties[key]
        expected = rule.get("type", "string")
        if type(value) is bool and expected != "boolean" or not isinstance(value, types[expected]):
            raise ToolFailure(f"参数 {key} 应为 {expected}")
        if "enum" in rule and value not in rule["enum"]:
            raise ToolFailure(f"参数 {key} 只能是 {rule['enum']} 之一")
        if expected == "string" and len(value) > rule.get("maxLength", 4000):
            raise ToolFailure(f"参数 {key} 超过 {rule['maxLength']} 字")
        if expected == "array" and len(value) > rule.get("maxItems", 20):
            raise ToolFailure(f"参数 {key} 最多 {rule['maxItems']} 项")
    return dict(arguments)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Duplicate tool {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def extended(self, *specs: ToolSpec) -> "ToolRegistry":
        """A copy with extra tools, for example the reference reader of the skill selected for this turn."""
        registry = ToolRegistry()
        registry._tools = dict(self._tools)
        for spec in specs:
            registry.register(spec)
        return registry

    def allowed(self, *, task_type: str, risk_level: str) -> list[ToolSpec]:
        """Tools the business policy permits in this context; the model can never widen this list."""
        return [
            spec for spec in self._tools.values()
            if task_type in spec.tasks and _RISK_RANK[risk_level] <= _RISK_RANK[spec.max_risk]
        ]

    async def execute(self, spec: ToolSpec, arguments: object, *, allowed: list[ToolSpec]) -> ToolResult:
        if spec not in allowed:
            return ToolResult(spec.name, "这个工具在当前场景不可用", ok=False)
        try:
            checked = validate_arguments(spec.parameters, arguments)
            return await asyncio.wait_for(spec.run(checked), timeout=spec.timeout)
        except ToolFailure as failure:
            return ToolResult(spec.name, f"调用被拒绝：{failure}", ok=False)
        except asyncio.TimeoutError:
            return ToolResult(spec.name, "工具执行超时", ok=False)
        except Exception:
            return ToolResult(spec.name, "工具执行出错", ok=False)


def _decimal(value: Fraction) -> str | None:
    """Exact decimal text when the fraction terminates within 12 places, otherwise None."""
    twos = fives = 0
    while value.denominator % 2 ** (twos + 1) == 0:
        twos += 1
    while value.denominator % 5 ** (fives + 1) == 0:
        fives += 1
    digits = max(twos, fives)
    if value.denominator != 2 ** twos * 5 ** fives or digits > 12:
        return None
    text = str(abs(value.numerator) * 10 ** digits // value.denominator).zfill(digits + 1)
    if digits:
        text = f"{text[:-digits]}.{text[-digits:]}"
    return f"-{text}" if value < 0 else text


def _evaluate(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv, ast.Pow)):
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow):
            if right.denominator != 1 or abs(right) > POWER_LIMIT:
                raise ToolFailure("指数必须是 1000 以内的整数")
            return left ** int(right)
        if isinstance(node.op, (ast.Div, ast.Mod, ast.FloorDiv)) and right == 0:
            raise ToolFailure("除数不能为零")
        return {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
                ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}[type(node.op)](left, right)
    raise ToolFailure("算式只支持数字、加减乘除、乘方和括号")


def arithmetic(expression: str) -> Fraction:
    """Evaluate an arithmetic expression exactly; nothing in the text is ever executed."""
    text = unicodedata.normalize("NFKC", expression)
    for source, target in (("×", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), (" ", ""), ("x", "*"), ("X", "*")):
        text = text.replace(source, target)
    if not text or len(text) > EXPRESSION_LIMIT or not text[0].isdigit() and text[0] not in ".-(":
        raise ToolFailure("算式应从数字、小数点、负号或括号开始")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        raise ToolFailure("算式格式无法识别") from None
    return _evaluate(tree)


def describe(value: Fraction, *, fraction_style: bool = False) -> str:
    """Decimals stay decimals; results written as fractions also show the exact fraction."""
    if value.denominator == 1:
        return str(value.numerator)
    decimal = _decimal(value)
    if decimal is not None and not fraction_style:
        return decimal
    exact = f"{value.numerator}/{value.denominator}"
    return f"{exact}（即 {decimal}）" if decimal is not None else exact


async def _calculate(arguments: dict) -> ToolResult:
    expression = unicodedata.normalize("NFKC", arguments["expression"])
    return ToolResult("calculate", describe(arithmetic(expression), fraction_style="/" in expression or "÷" in expression))


CALCULATE = ToolSpec(
    name="calculate",
    description="做精确的算术计算。回复里需要给出或核对加减乘除、乘方、分数的结果时调用，不要自己心算。",
    parameters={
        "type": "object",
        "properties": {"expression": {"type": "string", "maxLength": EXPRESSION_LIMIT, "description": "算式，例如 3/4 + 1/6 或 17*23"}},
        "required": ["expression"],
        "additionalProperties": False,
    },
    run=_calculate,
    timeout=3.0,
    reserve=100,
)


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CALCULATE)
    return registry
