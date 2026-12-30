"""Single authority for per-turn scope expansion."""
from .history import history_tools
from .memory import recall_tool, save_tool
from .skills import reference_tool, select_skill
from .web import web_tools


LEVELS = {
    "primary1": "小学低年级。用手边物品讲，一次只做一步，先让学生数一数，不先用符号推导。",
    "primary2": "小学中年级。先用分组或画图解释，再列短算式，最多引入一个新词并解释。",
    "primary3": "小学高年级。先用数量关系或线段图，写关键等式，再用估算验算。",
    "middle": "初中。解释变量含义，给出等价变形的理由，最后代回或用反例检查。",
    "high": "高中。先说明条件和适用范围，推导关键步骤，必要时区分边界情形。"
}


def capabilities(base, skills, task_type, risk, message, topic, memory_turn, history_scope, web):
    registry, skill = base, None
    memory_allowed = (
        memory_turn is not None and task_type == "learning" and risk == "low"
        and memory_turn.scope.enabled()
    )
    if task_type == "learning" and risk == "low":
        skill = select_skill(skills, message) or select_skill(skills, topic)
        if skill is not None and skill.references:
            registry = base.extended(reference_tool(skill))
        if memory_allowed:
            registry = registry.extended(save_tool(memory_turn), recall_tool(memory_turn))
    # Looking back and looking things up are for calm turns only; the backend decides whether they exist at all.
    if risk == "low" and task_type in {"learning", "daily"}:
        if history_scope is not None:
            registry = registry.extended(*history_tools(history_scope))
        if web is not None:
            registry = registry.extended(*web_tools(web))
    return registry, skill, memory_allowed
