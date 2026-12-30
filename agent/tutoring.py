"""Exact fraction drills. Only server-issued questions count towards progress."""
import math
import re
from datetime import timedelta
from fractions import Fraction
from secrets import choice
from uuid import uuid4

from .courses import card, cards, check


def questions():
    # Keep the common grid legible on a phone and avoid equivalent duplicate tasks.
    values = [Fraction(a, b) for b in range(2, 13) for a in range(1, b) if math.gcd(a, b) == 1]
    return [(a.numerator, a.denominator, b.numerator, b.denominator)
            for i, a in enumerate(values) for b in values[i + 1:]
            if a.denominator != b.denominator and math.lcm(a.denominator, b.denominator) <= 24
            and (a + b <= 1 or a.denominator * b.denominator <= 24)
            and (a, b) != (Fraction(2, 3), Fraction(1, 4))]


POOL = questions()


def parse_answer(text):
    match = re.fullmatch(r"([+-]?[0-9]{1,6})(?:\s*[/／]\s*([0-9]{1,6}))?", text.strip())
    if not match or int(match[2] or 1) == 0:
        raise ValueError("请填整数或分数，分母不能为零。")
    return Fraction(int(match[1]), int(match[2] or 1))


# Check an explicit equivalent-fraction step without changing unrelated prose.
# For instance, 2/5 = 6/15 requires multiplying both parts by three.
_SCALING = re.compile(
    r"(?<![\d/])(\d{1,4})\s*/\s*([1-9]\d{0,3})\s*[=＝]\s*(\d{1,5})\s*/\s*([1-9]\d{0,4})"
    r"(\s*[(（]\s*(?:分子(?:和|、)?分母|分母(?:和|、)?分子)(?:同时|都|一起)?乘(?:以|上)?\s*)"
    r"(\d{1,5})(?=\s*[)）])"
)


def verify_scaling(draft):
    def check(match):
        a, b, c, d = map(int, match.groups()[:4])
        if d <= b or d % b or a * d != b * c:
            return match[0]
        return match[0][:match.start(6) - match.start()] + str(d // b)
    return _SCALING.sub(check, draft)


def new_progress():
    return dict(streak=0, independent=0, assisted=0, mistakes=[], seen=[], review=None,
                version=str(uuid4()), task=None, reviewed=False)


def issue(state, question=None, course="fractions", blocked=()):
    if question is None:
        pool = POOL if course == "fractions" else cards(course)
        seen = {tuple(item) for item in state["seen"]}
        seen.update(map(tuple, blocked))
        unseen = [q for q in pool if tuple(q) not in seen]
        question = (1, 2, 1, 3) if course == "fractions" and not seen else choice(unseen or pool)
    repeated = list(question) in state["seen"]
    if not repeated:
        state["seen"].append(list(question))
    state["task"] = dict(numbers=list(question), hints=0, attempts=0, done=False,
                         repeated=repeated, feedback="", result="", converted=[], coaching="")


def apply_action(state, action, answer, today, index=None, course="fractions", blocked=()):
    task = state["task"]
    if action in ("next", "retry", "remove"):
        if action == "next":
            if course == "words":
                due = sorted((day, int(word)) for word, day in state.get("schedule", {}).items()
                             if day <= today.isoformat())
                issue(state, [due[0][1]] if due else None, course)
                state["task"]["revision"] = bool(due)
            else:
                issue(state, course=course, blocked=blocked)
            if state["task"]["numbers"] in blocked:
                state["task"]["repeated"] = True
        else:
            if index is None or not 0 <= index < len(state["mistakes"]):
                raise ValueError("错题已变动，请刷新。")
            if action == "retry":
                issue(state, state["mistakes"][index])
            else:
                state["mistakes"].pop(index)
    elif not task or task["done"]:
        raise ValueError("请先打开一道新题。")
    elif action == "hint":
        task["hints"] = min(2, task["hints"] + 1)
        if not task["repeated"]:
            state.update(streak=0, review=None, reviewed=False)
    elif action == "convert":
        if course != "fractions":
            raise ValueError("此题不需要通分。")
        converted = task.setdefault("converted", [])
        if task["hints"] != 1 or len(converted) >= 2:
            raise ValueError("先打开纸带提示，再逐个填写分子。")
        if not re.fullmatch(r"[0-9]{1,3}", answer.strip()):
            raise ValueError("请用一个整数填写涂色的格数。")
        a, b, c, d = task["numbers"]
        top, bottom = (c, d) if converted else (a, b)
        grid = math.lcm(b, d)
        factor = grid // bottom
        if int(answer) == top * factor:
            converted.append(top * factor)
            task["coaching"] = ("第一条数对了！再看看第二条。" if len(converted) == 1 else
                                "两条都数对了！现在把涂色的格数相加，分母不变。")
        else:
            task["coaching"] = f"把 {bottom} 份变成 {grid} 份，每份要分成 {factor} 格。涂色的 {top} 份一共有几格？"
    elif action == "answer":
        if course == "fractions":
            value = parse_answer(answer)
            a, b, c, d = task["numbers"]
            expected = Fraction(a, b) + Fraction(c, d)
            correct = value == expected
            explanation = ("你是不是把分母也加起来了？先把每一份分得一样大，再加分子。"
                           if value == Fraction(a + c, b + d) else "再检查一下，通分时分子和分母要乘同一个数。")
            praise = f"答对了！最简结果是 {expected}。"
        else:
            correct, explanation = check(course, task["numbers"], answer)
            expected = card(course, task["numbers"])[1].replace("|", " 或 ")
            praise = f"答对了！{'x = ' if course == 'equations' else ''}{expected}。"
            if course == "equations":
                a,b,c,d = task["numbers"]
                x = Fraction(expected)
                praise += f"代回原式，左边和右边都等于 {a*x+b}。" 
        task["attempts"] += 1
        if course == "words":
            index = str(task["numbers"][0])
            schedule = state.setdefault("schedule", {})
            passed = correct and task.get("revision") and not task["hints"] and task["attempts"] == 1
            schedule[index] = (today + timedelta(days=3 if passed else 1)).isoformat()
        if not correct:
            state.update(streak=0, review=None, reviewed=False)
            if task["numbers"] not in state["mistakes"]:
                state["mistakes"].append(task["numbers"])
            task["result"] = "wrong"
            task["feedback"] = explanation
        else:
            task["done"] = True
            task["solution"] = str(expected)
            task["feedback"] = praise
            if task["attempts"] > 1 or task["hints"]:
                task["result"] = "assisted"
                state["assisted"] += 1
                state.update(streak=0, review=None, reviewed=False)
            elif task["repeated"]:
                task["result"] = "retry"
            else:
                task["result"] = "independent"
                state["independent"] += 1
                state["streak"] += 1
                if state["streak"] >= 2:
                    if state["review"] and today.isoformat() >= state["review"]:
                        state["reviewed"] = True
                    state["review"] = (today + timedelta(days=1)).isoformat()
        if course == "words":
            state.update(review=min(schedule.values()), reviewed=bool(passed))
    else:
        raise ValueError("无效的练习操作。")
    state["version"] = str(uuid4())


def present(state, today, course="fractions"):
    result = {k: v for k, v in state.items() if k not in ("seen", "last_id", "last_input","schedule")}
    if course=="words" and state.get("schedule"):
        result["review"]=min(state["schedule"].values())
    result["due"] = bool(result["review"] and result["review"] <= today.isoformat())
    task = state["task"]
    if course != "fractions":
        result["mistakes"] = [card(course, item)[0] for item in state["mistakes"]]
        if task:
            prompt, _, hints = card(course, task["numbers"])
            result["task"] = {k:v for k,v in task.items() if k != "numbers"}
            result["task"].update(prompt=prompt, tips=hints[:task["hints"]])
    elif task and (task["hints"] or task["done"]):
        a, b, c, d = task["numbers"]
        unit = math.lcm(b, d)
        result["task"] = dict(task, grid=unit)
        if task["hints"] == 2 or task["done"]:
            result["task"].update(left=a * (unit // b), right=c * (unit // d))
    return result
