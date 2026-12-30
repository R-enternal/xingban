"""Small, locally checkable lesson sets. Keep answer keys out of browser responses."""
from fractions import Fraction
import re
import unicodedata
from typing import Literal

Course = Literal["fractions", "equations", "grammar", "words"]
COURSES = ("fractions", "equations", "grammar", "words")


# Each prompt has a time cue and a required lexeme to avoid grading free translations.
VERBS = [
    ("play", "plays", "played", "tennis"), ("visit", "visits", "visited", "the library"),
    ("read", "reads", "read", "a book"), ("eat", "eats", "ate", "an apple"),
    ("write", "writes", "wrote", "a letter"), ("drink", "drinks", "drank", "milk"),
    ("ride", "rides", "rode", "a bike"), ("make", "makes", "made", "a cake"),
    ("watch", "watches", "watched", "a film"), ("see", "sees", "saw", "a friend"),
    ("buy", "buys", "bought", "some fruit"), ("take", "takes", "took", "a photo"),
    ("study", "studies", "studied", "English"), ("do", "does", "did", "homework"),
    ("go", "goes", "went", "to school"), ("bring", "brings", "brought", "a notebook"),
    ("draw", "draws", "drew", "a map"), ("find", "finds", "found", "a shell"),
    ("give", "gives", "gave", "a talk"), ("have", "has", "had", "breakfast"),
]
WORDS = [
    ("苹果", "apple"), ("香蕉", "banana"), ("蓝色", "blue"), ("黄色", "yellow"),
    ("铅笔", "pencil"), ("图书馆", "library"), ("窗户", "window"), ("花园", "garden"),
    ("星期一", "Monday"), ("星期三", "Wednesday"), ("昨天", "yesterday"), ("明天", "tomorrow"),
    ("漂亮的，以 b 开头", "beautiful"), ("朋友", "friend"), ("学校", "school"), ("科学", "science"),
    ("练习（名词）", "practice"), ("问题，以 q 开头", "question"), ("答案，以 a 开头", "answer"),
    ("动物", "animal"), ("重要的", "important"), ("因为", "because"), ("不同的", "different"),
    ("最喜欢的", "favorite|favourite"), ("颜色", "color|colour"), ("邻居", "neighbor|neighbour"),
    ("旅行（名词，以 t 开头，6 个字母）", "travel"), ("数学", "math|maths|mathematics"),
    ("早餐", "breakfast"), ("蔬菜（单数）", "vegetable"),
]


def equation(a, b, c, d):
    """ax+b=cx+d over the rationals, including degenerate equations."""
    if a == c:
        return "任意实数" if b == d else "无解"
    return str(Fraction(d - b, a - c))


def linear_side(a, b):
    if not a:
        return str(b)
    variable = {1: "x", -1: "-x"}.get(a, f"{a}x")
    return variable + (f" + {b}" if b > 0 else f" − {-b}" if b < 0 else "")


def cards(course):
    if course == "equations":
        return [[a, b, c, d] for a in (1, 2, 3, -2, 4, -3) for b in (3, -4, 7)
                for c in (0, 1, -1) if a != c for d in (9, 11, -5, 1)]
    if course == "grammar":
        return [[i, tense] for i in range(len(VERBS)) for tense in range(2)]
    return [[i] for i in range(len(WORDS))]


def card(course, parts):
    if course == "equations":
        a, b, c, d = parts
        grouped = abs(a)>1 and b%a==0
        left = f"{a}({linear_side(1,b//a)})" if grouped else linear_side(a,b)
        question = f"{left} = {linear_side(c,d)}"
        result = equation(a, b, c, d)
        hints = ["等号两边同时减去右边的未知数项，再减去左边的常数项。",
                 f"合并后得到 {linear_side(a-c,0)} = {d-b}。再把两边都除以 {a-c}。"]
        if grouped:
            hints[0] = f"把 {a} 分别乘进括号，左边变成 {linear_side(a,b)}。" + hints[0]
        return question, result, hints
    if course == "grammar":
        i, past = parts
        verb, present_form, past_form, complement = VERBS[i]
        cue = "yesterday" if past else "every Friday"
        return (f"She ___ {complement} {cue}.  ({verb})", past_form if past else present_form,
                ["先看句末的时间词，事情发生在过去，还是经常发生？",
                 "yesterday 表示昨天，动词用过去式。" if past else "every Friday 表示习惯。主语 She 是第三人称单数。"])
    meaning, word = WORDS[parts[0]]
    first = word.split("|")[0]
    return meaning, word, ["试着先说出这个单词，再写下来。", f"首字母是 {first[0]}，一种写法有 {len(first)} 个字母。"]


def check(course, parts, text):
    from .tutoring import parse_answer

    _, answer, _ = card(course, parts)
    if course == "equations":
        guess = parse_answer(re.sub(r"^[xX]\s*=\s*", "", text.strip()))
        a,b,c,d = parts
        return a*guess+b == c*guess+d, "把你的 x 分别代回等号两边，看看两边是不是一样大。"
    guess = text.strip().rstrip(".。").casefold()
    if not re.fullmatch("[a-z]{1,20}", guess):
        raise ValueError("请在这里填写一个英文单词。")
    return guess in answer.lower().split("|"), ("看看时间词和主语，再想想动词形式。" if course == "grammar"
                                                 else "再读一遍词义，检查字母顺序。")


_SUM = re.compile(r"(?<![\d/.-])(\d{1,2})\s*/\s*(\d{1,2})\s*(?:\+|加上?)\s*(\d{1,2})\s*/\s*(\d{1,2})(?![\d/.])")


def sums(text):
    for match in _SUM.finditer(unicodedata.normalize("NFKC", text)):
        a,b,c,d = map(int, match.groups())
        if 0 < a < b <= 12 and 0 < c < d <= 12:
            l, r = Fraction(a,b), Fraction(c,d)
            if l.denominator != r.denominator:
                yield [l.numerator,l.denominator,r.numerator,r.denominator]


def course_for(text):
    if re.search(r"分母|通分|分数加法|异分母|分之.{1,3}加", text) or next(sums(text), None):
        return "fractions"
    if re.search(r"一元一次方程|移项|[xX].{0,20}[=＝]", text):
        return "equations"
    if re.search(r"一般现在时|一般过去时|英语时态|动词过去式", text):
        return "grammar"
    if re.search(r"单词|英语拼写|英文拼写", text):
        return "words"
    return None
