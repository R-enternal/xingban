"""Deterministic examples for the offline integration path."""

from __future__ import annotations

import re
import unicodedata

from safety.policy import Assessment, fallback_reply, review_draft

from .context import is_followup

_STORY = re.compile(r"故事|童话|笑话")
_LEARNING = re.compile(r"移项|方程|数学|作业|题目|这道题|题怎么|(?:最后|第)[一二三四五六七八九十\d]*题|学习|知识点|分数|函数|通分|公式|原理|乘法|除法|单词|英语|作文|[0-9]\s*[-+/×÷=]")
_EMOTION = re.compile(r"不开心|难过|伤心|委屈|焦虑|紧张|压力|失落|烦躁|很烦|厌烦|心情|害怕|没考好|考砸|很累|撑不住|难受|想哭|起外号|嘲笑|被欺负|怎么办才好")
_LEARNING_REQUEST = re.compile(r"(?:讲讲|解释|看看|学(?:习|一下|会)|辅导|教|(?:帮|陪)我(?:看|做|想|分析)|怎么[做算求]|为什么|不会|不懂|是什么).{0,16}(?:函数|数学|题|分数|通分|知识点)|(?:题|函数|通分|分数).{0,16}(?:怎么|计算|解释|原理|是什么|=)")
_DAILY_REQUEST = re.compile(r"讲.{0,8}(?:故事|童话|笑话)|聊聊|聊天|开个玩笑|换个话题|你是谁|你叫什么")
_AMBIGUOUS = re.compile(r"(?:请|麻烦你)?(?:帮帮我|帮我一下|帮我|我想问一下|我想问|这个|那个|你说呢)[！!？?。\s]*")
_NUMBER = r"(?:\d+|[零〇一二两兩三四五六七八九十百千万萬亿億]+)"
_FRACTION = re.compile(
    rf"(?P<named_denominator>{_NUMBER})\s*分\s*之\s*(?P<named_numerator>{_NUMBER})|"
    r"(?<![\d/⁄])(?P<slash_numerator>\d+)\s*[/⁄]\s*(?P<slash_denominator>\d+)(?![\d/⁄])"
)
_FRACTION_QUESTION = re.compile(r"怎么|怎样|如何|为什么|理解|明白|意思|含义|表示|请教|解释|[？?]")
_FRACTION_ADDITION = re.compile(r"通分|相加|加法|加上|[+＋]")
_EXPRESSION = re.compile(r"\d+(?:\.\d+)?(?:\s*(?:[+＋\-−*/×÷]|加上?|减去?|乘以?|除以)\s*\d+(?:\.\d+)?)+")
_SEARCH_CUE = re.compile(r"最新|最近|刚刚|今天|昨天|新闻|发布|新模型|新版本|搜一?下|查一?下|帮我查")
_BACK_CUE = re.compile(r"(?:之前|上次|刚才|前面|以前)[^。！？]{0,10}?(?:说|讲|问|聊|提)")
_TOPIC_WORD = re.compile(r"函数|通分|约分|分数|故事|英语|单词|作文|方程|几何|勾股")
_QUERY_FILLER = re.compile(r"之前|上次|刚才|前面|以前|说过|讲过|问过|提过|[，。？！,.?!:：]|帮我|麻烦|请|查一下|搜索|搜一下|一下|谈谈|说一下|讲讲|介绍|是什么|什么是|你|我")


def _fraction(message: str) -> re.Match[str] | None:
    return _FRACTION.search(unicodedata.normalize("NFKC", message))


def _task(message: str) -> str | None:
    if _DAILY_REQUEST.search(message):
        return "daily"
    fraction = _fraction(message)
    if _LEARNING_REQUEST.search(message) or (fraction and _FRACTION_QUESTION.search(message)):
        return "learning"
    if _EMOTION.search(message):
        return "emotion"
    if fraction or _LEARNING.search(message) or arithmetic_expression(message) is not None:
        return "learning"
    if _STORY.search(message):
        return "daily"
    return None


def _previous_topic(history: list[dict[str, str]]) -> str:
    for entry in reversed(history):
        if entry["role"] == "user" and not is_followup(entry["content"]) and not _AMBIGUOUS.fullmatch(entry["content"]):
            return entry["content"]
    return ""


def classify(data: dict) -> dict[str, object]:
    message = data["message"].strip()
    task = _task(message)
    if task is None and is_followup(message):
        task = _task(_previous_topic(data["history"]))
        needs_clarification = task is None
    else:
        needs_clarification = task is None and bool(_AMBIGUOUS.fullmatch(message))
    risk_level = data["minimum_risk"]
    category = data["minimum_category"]
    if task is None and category in {"distress", "self_harm"}:
        task = "emotion"
    return {
        "task_type": task or "daily",
        "risk_level": risk_level,
        "category": category,
        "needs_clarification": needs_clarification,
        "emotion_precedes": bool(_EMOTION.search(message) and task in {"learning", "daily"}),
    }


def _explain_fraction(fraction: re.Match[str] | None, child: bool, followup: bool) -> str:
    if fraction is None:
        denominator, numerator, label = "四", "一", "四分之一"
    elif fraction["named_denominator"]:
        denominator, numerator = fraction["named_denominator"], fraction["named_numerator"]
        label = f"{denominator}分之{numerator}"
    else:
        denominator, numerator = fraction["slash_denominator"], fraction["slash_numerator"]
        label = f"{numerator}/{denominator}"

    if re.fullmatch(r"[0零〇]+", denominator):
        return "分母不能是零，因为一个整体不能平均分成零份。可以再看一眼题目，确认分母写的是什么。"
    if followup:
        if child:
            return f"换成画纸带试试。把几条同样长的纸带接起来。每条都是一个整体，都平均分成{denominator}格。从开头走{numerator}小格，就能表示{label}。"
        return f"也可以用数轴表示。把 0 到 1 平均分成{denominator}段，从 0 起每次走一段，走{numerator}段到达的位置就是{label}。"
    if child:
        return f"想象几张同样大的纸。每张纸都平均分成{denominator}份，每份一样大。给{numerator}个这样的小份涂色，涂色的部分就表示{label}。如果每份大小不同，还能这样表示吗？"
    return f"在{label}里，分母{denominator}表示把一个整体平均分成{denominator}份，分子{numerator}表示取{numerator}个这样的单位。每个单位是{denominator}分之一。你能用一条线段画出这个分数吗？"


def _learning(message: str, prior: str, child: bool, followup: bool) -> str:
    context = f"{message}\n{prior}" if followup else message
    fraction = _fraction(context)
    fraction_topic = fraction is not None or "分数" in context
    if "通分" in context or (fraction_topic and _FRACTION_ADDITION.search(context)):
        if followup:
            return (
                "因为两种小块不一样大，直接数会弄混。比如一大块和两小块虽然一共是三块，却不一定有三个同样大的小块。先切成同样大，就能一起数啦。"
                if child
                else "分母表示单位的大小。六分之一作为共同单位时，二分之一和三分之一分别含有三个、两个这样的单位。改变的是写法，原本的量保持不变。"
            )
        if child:
            return "把分数想成切蛋糕。要把两种大小的蛋糕块放在一起数，我们可以先把它们切成同样大的小块。比如二分之一等于六分之三。你能试着把三分之一也换成六分之几吗？"
        return "相加前先统一分数单位。以二分之一和三分之一为例，分母 2 和 3 的最小公倍数是 6，所以它们分别等于六分之三和六分之二。现在单位一致，可以直接相加分子。你能说明这样变形为什么保留了各自的值吗？"
    if fraction_topic:
        return _explain_fraction(fraction, child, followup)
    if "移项" in context and followup:
        return (
            "移项是在等式两边同时加上或减去同一个数，这样两边还相等。"
            "比如 x + 3 = 7，两边都减 3，左边的 +3 抵消，右边就剩 7 - 3。你看，等号两边还相等吗？"
        )
    if "函数" in context:
        if followup:
            return (
                "盒子得有一个说得准的规则。比如每次放进 3，都得到 5。如果有时得到 5，有时得到 6，我们就没办法确定答案了。"
                if child
                else "函数的重点是同一个输入只有一个输出。拿 y²=x 来说，当 x=4 时，y 可以是 2，也可以是负 2。指定只取非负值后，同样的输入才会有唯一输出。"
            )
        if child:
            return "想象一个数字盒子：放进一个数，它按同一个规则给你一个结果。规则是加 2，放进 3，就得到 5。那放进 6 呢？"
        return "函数是一种对应关系：定义域里的每个输入，都必须对应唯一的输出。例如 f(x)=2x+1，把 3 代进去得到 7。不同输入可以得到同一个输出。你可以试着想想，为什么在所有实数上，给定 x 后让 y 满足 y²=x，并不能直接定义一个函数？"
    if followup:
        topic = "最后一题" if "最后一题" in prior else "刚才那道题"
        if "上一步" in message or "前面" in message:
            if child:
                return f"{topic}也可以倒着想。先读最后一句，看看是要找总数、还剩多少，还是别的量。再回到前面，找哪些条件能帮上忙。你能把它最后问的那句话发给我吗？"
            return f"可以从{topic}要求的结论倒推。先写出要计算的量，想想哪个关系能得到它，再对照题目看哪些量已经给出。你可以把最后一句题干发过来，我们一起试。"
        if child:
            return f"我们接着看{topic}。下一步，先把题目给出的条件圈出来，再用自己的话说说它要你求什么。你可以把题目发给我，我们一起试第一步。"
        return f"继续看{topic}。把已知条件写在左边，把题目要你求的量写在右边。再挑一个同时用到已知条件和目标量的关系式。如果你发来题目，我可以帮你选出这一步。"
    if "最后一题" in message:
        if child:
            return "我们一起看最后一题。你能把题目发给我吗？先读一遍，找找它最后在问什么。"
        return "我们可以一起看最后一题。把题目和你已经想到的做法发来，我们先确认它要你求什么，再从卡住的位置继续。"
    if child:
        return "我们先找题目给了哪些数字，再看看它问什么。把题目或你卡住的那一步发给我，我们一起试一小步。"
    return "先把题目给出的条件和要求的结论分开写，看看哪个概念能把它们连起来。你可以把题目或已经尝试过的步骤发给我，我们从卡住的位置继续。"


def generate(data: dict, *, product_name: str) -> str:
    message = data["message"].strip()
    age_mode = data["age_mode"]
    child = age_mode == "child"
    assessment = Assessment(data["risk_level"], data["category"])
    if assessment.risk_level == "high":
        return fallback_reply(age_mode, assessment)
    if assessment.risk_level == "medium":
        if assessment.category == "distress":
            return (
                "听起来你最近很累。先停一会儿，喝口水，再把最担心的一件事说出来。也可以告诉身边信任的大人，请他们陪你想办法。"
                if child
                else "听起来压力已经持续了一阵。可以先选一个眼下能处理的小步骤，让事情暂时变得可控。如果压力影响到睡眠或日常生活，可以和信任的成年人或老师聊聊。现在最让你吃力的是哪部分？"
            )
        return fallback_reply(age_mode, assessment)

    followup = is_followup(message)
    last_topic = data.get("followup_to") or (_previous_topic(data["history"]) if followup else "")
    task = data["task_type"]
    if task == "learning":
        reply = _learning(message, last_topic, child, followup)
    elif task == "emotion":
        reply = (
            "遇到不顺的事，心里会难受。你可以慢慢说。今天哪件事让你最在意？"
            if child
            else "期待落空可能让人很挫败。你可以先给自己一点时间消化，再梳理最让你难受的一部分。你更在意事情的结果，还是在意它带来的感受？"
        )
    elif followup and data.get("suggested_query"):
        reply = "你说的是刚才提到的 " + data["suggested_query"].removesuffix(message).strip() + "。我还没能核实发布消息，你看到的公告里写了哪个版本？"
    elif _STORY.search(last_topic):
        reply = (
            "后来，小松鼠在小太阳旁边放了一个装清水的小碟子。干活累了的蜜蜂可以落下来歇一会儿。到秋天，它收了几颗新种子，想让朋友也种出小太阳。"
            if child
            else "后来，下雨的傍晚，总有旅人把那把椅子挪到屋檐下。某天，有人在椅背夹了一张纸条：‘下次我会带一本书来。’店主把纸条留在了末页。"
        )
    elif _STORY.search(message):
        reply = (
            "小松鼠在树下捡到一颗亮亮的种子。它每天给种子浇一点水。春天，种子长成了黄黄的小花，蜜蜂也飞来做客。小松鼠给这朵花取名叫小太阳。"
            if child
            else "小城的旧书店里有一本没有标题的书。每个读者都可以在末页留下一句话。那天，店主发现有人写道：‘谢谢你把灯留到这么晚。’他把书合上，又在门口多留了一把椅子。"
        )
    else:
        reply = (
            f"嗨，我是{product_name}。今天想聊点什么？"
            if child
            else f"我是{product_name}。你可以说说今天的一件小事，或者选个你感兴趣的话题。"
        )
    if data["emotion_precedes"]:
        acknowledgment = "听起来你心里不太舒服。" if child else "听起来这件事让你有些不好受。"
        return f"{acknowledgment}\n\n{reply}"
    return reply


def arithmetic_expression(message: str) -> str | None:
    """A plain arithmetic expression in the message, written for the calculate tool; None when there is none."""
    match = _EXPRESSION.search(unicodedata.normalize("NFKC", message))
    if match is None or re.match(r"\d{4}-\d{2}", match.group(0)):
        return None
    expression = re.sub(r"\s+", "", match.group(0))
    for source, target in (("加上", "+"), ("加", "+"), ("减去", "-"), ("减", "-"), ("乘以", "*"), ("乘", "*"), ("除以", "/")):
        expression = expression.replace(source, target)
    if "÷" not in expression and not re.search(r"[+\-*×]", expression):
        return None  # a single a/b is a fraction to explain, not a calculation
    return expression


def search_cue(message: str) -> bool:
    return bool(_SEARCH_CUE.search(message))


def back_cue(message: str) -> bool:
    return bool(_BACK_CUE.search(message))


def search_query(message: str) -> str:
    """The generic keyword the offline demonstration sends to a search tool: a topic word when there is one."""
    topic = _TOPIC_WORD.search(message)
    return topic.group(0) if topic else _QUERY_FILLER.sub("", message).strip()[:12]


def answer_with_tool(data: dict, arguments: dict, output: str, *, product_name: str, tool: str = "calculate") -> str:
    child = data["age_mode"] == "child"
    first = next((line.strip() for line in output.split("\n")[1:] if line.strip()), "")
    if tool == "web_search":
        if output.startswith("没有搜索") or "没有找到" in output:
            return (
                "我这次没能查到可靠的信息，所以先不乱说。等有了确切的消息，你可以再问我。"
                if child
                else "我这次没能查到可靠的信息，所以没法确认具体细节。我不想编造日期或来源；如果你看到了官方消息，可以发给我，我们一起看。"
            )
        return (
            f"我查了一下，找到一条资料：{first[:40]}。当前是离线演示，这条结果只是示例。你想让我接着讲哪一部分？"
            if child
            else f"我查了一下，找到一条资料：{first[:60]}。当前是离线演示，这条结果只用于演示搜索流程，具体内容还需要你以官方消息为准。"
        )
    if tool in {"search_history", "read_history"}:
        if output.startswith("没有找到") or output.startswith("这些 id"):
            return "我在我们之前的对话里没有找到这段内容。你能提醒我一下当时聊的是什么吗？"
        return f"我找到了我们之前的对话：{first[:60]}。你想接着哪一部分继续？"
    if tool == "read_page":
        return "这个网页的内容我读到了（离线演示，只是示例）。你想让我重点讲其中哪一部分？"
    expression = str(arguments.get("expression", "")).replace("*", "×").replace("/", "÷")
    if re.search(r"只.{0,5}提示|(?:不要|别).{0,4}答案", data["message"]):
        if "÷" in expression and ("+" in expression or "-" in expression):
            return "先分别列出两个分母的正倍数，找出第一个相同的数。你找到了吗？"
        return "先看运算顺序，有括号先算括号里的。你觉得应该从哪一步开始？"
    if not output[0].isdigit() and output[0] not in "-.":
        return "这个算式我没能算出来。你可以再检查一下题目里的数字，或者把题目发给我，我们一起看。"
    if data["age_mode"] == "child":
        return f"{expression} 的结果是 {output}。想自己检查一下吗？可以用相反的运算算回去，看看能不能得到原来的数。"
    return f"{expression} 的结果是 {output}，已经用计算工具核对过。你能说说这一步为什么要先算这部分吗？"


def summarize(data: dict) -> dict[str, object]:
    """The offline stand-in for a rolling summary: the last thing the user was doing, nothing invented."""
    tasks = [turn["content"][:40] for turn in data["turns"] if turn["role"] == "user"]
    previous = (data.get("previous_summary") or "").split("\n")[0].removeprefix("当前任务：")
    return {"task": tasks[-1] if tasks else previous, "facts": [], "suggestions": [], "open": [], "safety": ""}


def review(data: dict) -> dict[str, bool]:
    assessment = Assessment(data["risk_level"], data["category"])
    return {"approved": review_draft(data["age_mode"], assessment, data["draft"]) != "block"}
