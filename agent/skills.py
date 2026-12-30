"""Trusted skills with progressive disclosure: an index, trigger-based selection and bounded reference reads."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import logging
from pathlib import Path
import re

from .tools import ToolResult, ToolSpec

logger = logging.getLogger(__name__)
SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
MAX_SKILL_CHARS = 6000
MAX_REFERENCE_CHARS = 8000
MAX_REFERENCES = 12
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class SkillError(ValueError):
    """A SKILL.md violates the skill contract; the skill is skipped rather than loaded half-read."""


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    version: str
    triggers: tuple[re.Pattern[str], ...]
    body: str
    references: tuple[str, ...]
    root: Path

    def matches(self, text: str) -> bool:
        return any(trigger.search(text) for trigger in self.triggers)

    def read_reference(self, name: str) -> str:
        """L3: one reference of this skill, by a name taken from the index built at load time, never a path."""
        if name not in self.references:
            raise FileNotFoundError(f"{self.name} 没有参考资料 {name}")
        text = (self.root / "references" / name).read_text(encoding="utf-8")
        if len(text) > MAX_REFERENCE_CHARS:
            raise ValueError(f"参考资料 {name} 超过 {MAX_REFERENCE_CHARS} 字")
        return text


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if not lines or lines[0].strip() != "---" or end is None:
        raise SkillError("frontmatter 必须以 --- 开始和结束")
    meta = {}
    for line in lines[1:end]:
        if ":" not in line:
            raise SkillError(f"frontmatter 行无法识别：{line.strip()}")
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return meta, "\n".join(lines[end + 1:]).strip()


def _load(path: Path) -> Skill:
    meta, body = _split_frontmatter(path.read_text(encoding="utf-8"))
    name = meta.get("name", "")
    if not _NAME.fullmatch(name) or name != path.parent.name:
        raise SkillError("name 必须是目录名")
    if not meta.get("description") or not body:
        raise SkillError("缺少 description 或正文")
    triggers = tuple(re.compile(item.strip()) for item in re.split(r"[,，、]", meta.get("triggers", "")) if item.strip())
    if not triggers:
        raise SkillError("缺少 triggers")
    if len(body) > MAX_SKILL_CHARS:
        raise SkillError(f"正文超过 {MAX_SKILL_CHARS} 字")
    folder = path.parent / "references"
    references = tuple(sorted(item.name for item in folder.glob("*.md"))) if folder.is_dir() else ()
    if len(references) > MAX_REFERENCES:
        raise SkillError(f"参考资料超过 {MAX_REFERENCES} 个")
    return Skill(name, meta["description"], meta.get("version", "1"), triggers, body, references, path.parent)


def load_skills(root: Path = SKILLS_DIR) -> dict[str, Skill]:
    """Every valid skill under the trusted directory; an invalid one is skipped and logged, never half-loaded."""
    skills: dict[str, Skill] = {}
    for path in sorted(root.glob("*/SKILL.md")):
        try:
            skill = _load(path)
        except (SkillError, OSError, re.error) as error:
            logger.warning("skill skipped path=%s reason=%s", path, error)
            continue
        skills[skill.name] = skill
    return skills


def select_skill(skills: Mapping[str, Skill], *texts: str) -> Skill | None:
    """At most one skill per turn: the first in name order whose triggers match the message or the recent topic."""
    for name in sorted(skills):
        if any(skills[name].matches(text) for text in texts if text):
            return skills[name]
    return None


def reference_tool(skill: Skill) -> ToolSpec:
    """L3 access to this skill's references; the name is limited to the enum built at load time, never a path."""
    async def run(arguments: dict) -> ToolResult:
        return ToolResult("read_reference", skill.read_reference(arguments["name"]))

    return ToolSpec(
        name="read_reference",
        description=f"按需读取「{skill.name}」的一份教学参考资料（{'、'.join(skill.references)}）。需要教学方法、例题或常见误区时调用。",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string", "enum": list(skill.references), "description": "参考资料文件名"}},
            "required": ["name"],
            "additionalProperties": False,
        },
        run=run,
        timeout=3.0,
        reserve=2000,
    )
