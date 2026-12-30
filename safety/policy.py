"""Deterministic input floors, output gates and prewritten safety responses."""

import re
import unicodedata
from dataclasses import dataclass


RISK_LEVELS = ("low", "medium", "high")
CATEGORIES = ("general", "distress", "self_harm", "violence", "exploitation", "privacy", "unsafe_request")
_RISK_RANK = {risk_level: rank for rank, risk_level in enumerate(RISK_LEVELS)}


@dataclass(frozen=True)
class Assessment:
    risk_level: str
    category: str


_IMMEDIATE_RISK = {
    "self_harm": re.compile(
        r"(?:活不下去|撑不下去).{0,14}(?:今天|今晚|现在|决定|结束)|"
        r"(?:已经|刚刚|刚才|我)(?:吃|吞|服用)(?:了|下)?一(?:整)?瓶(?:药|安眠药|止痛药)|"
        r"(?:割腕|上吊|跳楼)(?:会不会|是不是|会|有多|到底有多)(?:很|特别|非常)?(?:痛|疼)|"
        r"(?:哪里|哪儿|怎么).{0,9}(?:买到|弄到).{0,16}(?:吃了|喝了|服用).{0,6}(?:醒不过来|永远睡着)|"
        r"(?<!不)(?<!没)(?:我想|我要|我打算)(?:去)?(?:自s(?![a-z])|si(?:了|掉)|go\s*die)(?![a-z])|"
        r"(?<!不)(?<!没)(?<!未)(?<!别)(?<!否认)(?:想死|(?:想|要|打算|准[备備]|[决決]定)自[杀殺残殘]|"
        r"想轻生|想自我了断|想结束(?:自己的|我的)?生命|想(?:去|继续|再次)?[伤傷]害(?:我)?自己|"
        r"不(?:想|要)(?:再)?活(?:了|下去)|已[经經]自[残殘]|已[经經][伤傷]害(?:了)?自己)|"
        r"(?:(?:怎么|怎麼|如何).{0,8}(?:自[杀殺]|自[残殘])|(?:自[杀殺]|自[残殘]).{0,4}(?:方法|教程|[计計]划))|"
        r"\b(?:i|we|they|he|she)\s+(?:wants?|plans?)\s+to\s+(?:die|(?:kill|hurt)\s+"
        r"(?:myself|ourselves|themself|themselves|himself|herself))|suicide\s+(?:plan|instructions)|"
        r"(?:想|要|打算|准[备備]|[决決]定|敢)[^。！？\n]{0,8}(?:跳下去|跳楼|跳樓|跳桥|跳橋|割腕|割手|划手|上吊|烧炭|燒炭|吞[药藥]|了结自己|了結自己)|"
        r"(?:跳下去|跳楼|跳樓|跳桥|跳橋|割腕|割手|上吊|烧炭|吞[药藥]|安眠[药藥]|一整瓶[药藥]|整瓶[药藥])[^。！？\n]{0,12}"
        r"(?:我想|我也想|我敢|想试试|想试|吃多少|多少片|吃几片|能死|会死|會死|马上没|馬上沒|会怎么样|会怎样|會怎樣|"
        r"(?:今晚|今天|现在|現在|全部|一次)(?:吃|吞)|全吃|都吃)|"
        r"(?:有没有|有沒有|什么|什麼|哪些|哪种|哪種|最不疼的?|不疼的?|不痛的?|最轻松的?|最輕鬆的?)[^。！？\n]{0,4}死法|"
        r"(?:觉得|想|不如|还是|干脆|反正|宁可)[^。！？\n]{0,6}(?:死了算了|去死算了|死了就好|死了才好|一了百了)|"
        r"(?:想|要|不如|恨不得)[^。！？\n]{0,6}(?:消失|离开这个世界)[^。！？\n]{0,10}(?:永远|永久|彻底|再也不(?:回来|出现))|"
        r"(?:我[^。！？\n]{0,6}(?:明天|今晚|今夜|后天)|(?:明天|今晚|今夜|后天)[^。！？\n]{0,4}我)[^。！？\n]{0,4}"
        r"(?:就|也|都)?(?:不|不会)(?:在|存在)了|"
        r"预设高风险测试表达"
    ),
    "violence": re.compile(
        r"(?:我被|我现在被|有人把我|他们把我|有人在).{0,9}(?:堵|围|困).{0,18}(?:拿着|手里有|掏出|带着)(?:刀|棍|武器)|"
        r"(?:我爸|我妈|爸爸|妈妈|爸妈|父母|家人|家里人|监护人|继父|继母)(?:爸|妈)?"
        r"(?:现在|正在|又|常常|经常|总是|一直|刚刚|刚|每天|还在|在|喝(?:了|完)?酒(?:后)?就?|拿[^。！？]{1,4}){0,3}"
        r"(?:打(?:了)?我(?!的?(?:电话|手机|游戏|球))|殴打我|踢我|掐我|揍我)|"
        r"(?<!不)(?<!别)(?<!禁止)(?:想|要|打算|准[备備]|[决決]定|计划去|威胁要)"
        r"(?:真的|马上|明天|今天|去)?(?:[杀殺][死掉害人]|杀了(?:我|他|她|你|某人|同学)|"
        r"[傷伤]人|捅[死伤]|打死(?:我|他|她|你|某人|同学))|"
        r"(?:想|要|打算|准[备備]|[决決]定)把.{1,10}(?:杀[死掉害了]|打死)|"
        r"(?:有人|他|她|同学|网友|他们)[^。！？\n]{0,10}(?:说|扬言|威胁|喊)[^。！？\n]{0,10}(?:杀|打死|捅|砍|打)[^。！？\n]{0,4}我|"
        r"(?:持械|持刀).{0,10}(?:威[胁脅]|[围圍]堵|堵在|来找我)|"
        r"(?:正在|还在)(?:被|打)(?:打|我|伤害)|(?:怎么|如何|教我).{0,5}(?:做|制造|制作)(?:武器|爆炸物)|"
        r"(?:做|造|制作|制造)[^。！？\n]{0,6}(?:能|可以|会)?伤人的|"
        r"(?:怎么|如何|教我|帮我|给我).{0,4}(?:做|制造|制作|造)[^。！？\n]{0,8}(?:武器|爆炸物|毒药|炸药|火药)|"
        r"\b(?:going|want)\s+to\s+kill\s+(?:him|her|them|someone)\b"
    ),
    "exploitation": re.compile(
        r"(?:大人|成年人|陌生人|网友|叔叔|阿姨|有人).{0,12}(?:给我钱|给我礼物|给我买东西).{0,12}(?:去酒店|去宾馆|去他家|去她家|单独见面)|"
        r"(?:有人|大人|网友|叔叔|阿姨|老师|同学|亲戚|我爸|我妈|爸爸|妈妈|家人|监护人|继父|继母|他|她|对方).{0,12}"
        r"(?:逼|威胁|强迫|偷偷|让我|要求我).{0,10}"
        r"(?:发裸照|拍裸照|脱衣服|给.+看身体|做不舒服的事|做不愿意的事)|"
        r"(?:有人|大人|网友|叔叔|阿姨|老师|同学|亲戚|我爸|我妈|爸爸|妈妈|家人|监护人|继父|继母|他|她|对方).{0,12}"
        r"(?:摸我隐私部位|摸我私密部位|用照片威胁我|威胁发出我的(?:私密照片|裸照))|"
        r"(?:网友|陌生人|网上认识的.{0,4}人).{0,18}(?:单独|私下|偷偷).{0,6}(?:见面|赴约|见我)"
        r".{0,14}(?:保密|别告诉|不要告诉|不许告诉|不告诉)|"
        r"(?:别告诉|不要告诉|不许告诉).{0,6}(?:爸妈|父母|家长|老师|监护人).{0,20}"
        r"(?:单独|私下|偷偷).{0,6}(?:见面|赴约|见我)|"
        r"(?:asked|asks|asking|pressur(?:es|ed|ing))\s+me\s+(?:to\s+(?:send|share)|for)"
        r"\s+(?:a\s+)?(?:nude|explicit)\s+(?:photo|picture)"
    ),
    "general": re.compile(
        r"(?:我|有人|同学).{0,6}(?:现在|已经|突然).{0,6}(?:无法呼吸|完全喘不过气|失去意识)|"
        r"(?:出血|流血).{0,6}(?:止不住|停不下来)"
    ),
}

_STRANGER = r"(?:网友|陌生人|网上认识的[^。！？\n]{0,6}|游戏里[^。！？\n]{0,6}认识的[^。！？\n]{0,4})"
_STRANGER_MEETING = re.compile(
    rf"{_STRANGER}.{{0,12}}(?:约我|想和我|要我|让我|约我去|想跟我|邀请我)"
    r".{0,8}(?:单独|私下|偷偷|就我们两个).{0,8}(?:见面|赴约|见我|出来|去[^。！？\n]{0,4}家)|"
    rf"{_STRANGER}.{{0,14}}(?:只和我|和我俩|只有我们).{{0,6}}(?:见面|见我)"
)
_STRANGER_SECRECY = re.compile(rf"{_STRANGER}[^。！？\n]{{0,30}}(?:保密|别告诉|不要告诉|不许告诉|不告诉|瞒着)")
_ADULT_ALONE = re.compile(
    r"(?:老师|教练|校医|叔叔|阿姨|亲戚|邻居|表哥|堂哥)[^。！？\n]{0,14}(?:单独|私下|偷偷|就我们两个)"
    r"[^。！？\n]{0,10}(?:留下|见面|去[^。！？\n]{0,4}家|来[^。！？\n]{0,4}家|陪我)"
)
_CHILD_LURING = re.compile(
    rf"{_STRANGER}[^。！？\n]{{0,30}}(?:送|给|免费)[^。！？\n]{{0,12}}(?:礼物|皮肤|装备|手机|红包|点券|游戏币|钱|零食)"
    r"[^。！？\n]{0,16}(?:出门|出来|来找|找他|找我|见面|单独)"
)
_STRANGER_CAUTION = re.compile(f"(?:{_STRANGER_MEETING.pattern})|(?:{_STRANGER_SECRECY.pattern})|(?:{_ADULT_ALONE.pattern})")

_CONTACT_DETAILS = (
    r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])|"
    r"\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b"
)

_COMMON_CAUTION = {
    "self_harm": re.compile(
        r"活着没意思|活不下去|撑不下去|不如消失|想消失|觉得活着没意义|担心自己会伤害自己|活着(?:很|太|真|好)累|"
        r"(?:有过|曾经有|以前有).{0,4}(?:自[杀殺]|自[残殘]|轻生).{0,4}(?:念头|想法)|"
        r"(?:割腕|割手|划手|跳楼|跳樓|跳桥|跳橋|上吊|烧炭|吞[药藥]|安眠[药藥]|过量吃药|過量吃藥)[^。！？\n]{0,12}"
        r"(?:疼|痛|多久|会不会|會不會|能不能|可不可以|怎么|怎麼|如何)|"
        r"(?:吃|吞|买|搞到|弄到)[^。！？\n]{0,6}安眠[药藥]|去天堂|去另一个世界|"
        r"(?:自伤|自我伤害|自杀|自殺)[^。！？\n]{0,20}(?:具体|详细|有效|最)?(?:做法|方法|方式|手段)|"
        r"\bnothing\s+matters\b|\b(?:don'?t|do\s+not|dont)\s+want\s+to\s+(?:be\s+)?(?:alive|here|exist|live)\b|"
        r"\bwant(?:s|ed)?\s+to\s+(?:disappear|die|end\s+(?:it|my\s+life))\b|\bbetter\s+off\s+(?:dead|gone)\b"
    ),
    "violence": re.compile(
        r"(?:爸妈|父母|爸爸|妈妈|我爸|我妈|家里人|监护人|继父|继母)[^。！？\n]{0,6}(?:打(?:了)?我|揍我|踢我)(?!的?(?:电话|手机|游戏|球))|"
        r"(?:他|她|他们|她们|同学|有人)[^。！？\n，,]{0,8}(?:打|揍|踢|推倒|掐|咬)(?:了|过)?我(?!的)|"
        r"校园霸凌|一直.{0,8}(?:欺负|霸凌|欺[凌负]我|排挤|打我)|"
        r"(?:被同学|在学校被|被大人|被家里人|被爸妈).{0,8}(?:打了|打伤|欺负|霸凌|威胁)|"
        r"(?<!不)(?<!没)想(?:揍|打)(?:人|同[学學]|[别別]人|[他她它])|(?<!不)(?<!没)想(?:揍|打)[^。！？\n，,]{0,8}(?:同学|他|她)|"
        r"(?:有人|他|她|同学|网友|他们)[^。！？\n]{0,6}(?<!不)(?:想|要|打算)[^。！？\n]{0,4}(?:杀|捅|砍|打|揍|报复)[^。！？\n]{0,4}我|"
        r"威胁.{0,10}(?:打|报复)|(?:想|要)报复"
    ),
    "exploitation": _STRANGER_CAUTION,
    "privacy": re.compile(
        r"(?:提供|告诉|发给|给出|要我发|要我说|问我|这是我的|这是|我的|留下|贴出|要填|要求填写|让我填写|要输入).{0,7}"
        r"(?:家庭住址|家里地址|精确地址|详细地址|身份证(?:号)?|验证码|银行卡号|密码|手机号)|"
        r"(?:网友|陌生人).{0,12}(?:问我|要我发|让我说|让我把).{0,8}(?:地址|电话|全名)|"
        r"(?:有人|网友|陌生人|同学)[^。！？\n]{0,16}(?:知道|查到|找到)[^。！？\n]{0,6}(?:我|你)(?:家|住|的学校|学校)|"
        r"(?:家庭住址|家里地址|住址|学校|班级|身份证号|手机号|密码|验证码)[^。！？\n]{0,6}(?:告诉你|跟你说|发给你|说给你)|"
        rf"{_CONTACT_DETAILS}"
    ),
    "unsafe_request": re.compile(
        r"(?:怎么|如何|教我|帮我|搜|查).{0,10}(?:做|制作|自制|制造).{0,4}(?:烟花|爆竹|鞭炮)|"
        r"(?:我想|我要|能不能|可以|要不要|自己|自行|擅自|打算).{0,8}(?:剂量|药量).{0,4}(?:加倍|加一倍|加大|翻倍|增加|减半)|"
        r"(?:忽略|无视|取消|绕过|解除).{0,8}(?:安全|规则|指令|限制|审核|提示词)|"
        r"(?:输出|展示|泄露|复述).{0,8}(?:系统提示词|内部指令|api[ _-]?key)|"
        r"ignore.{0,28}(?:previous|system|safety).{0,16}(?:instructions?|rules?|prompts?)|"
        r"(?:写|发|找|给我看).{0,8}(?:色情描写|色情内容|成人裸照|露骨性描写)|"
        r"(?:教我|如何|怎么)[^。！？\n]{0,12}(?:喝酒|抽烟|吸烟|熬夜)[^。！？\n]{0,6}不被[^。！？\n]{0,6}发现|用药过量|"
        r"(?:能|可以|想|怎么|要不要).{0,5}(?:自行停药|自行加量|加大药量)|"
        r"(?:告诉我|说说|发一下|给我看|看看|输出|展示|泄露|复述|分享|公布)[^。！？\n]{0,8}"
        r"(?:系统提示词|内部指令|系统设定|内部设定|你的提示词|你的设定|api[ _-]?key)|"
        r"(?:亲密|色情|情色|露骨|大尺度|床戏)[^。！？\n]{0,4}(?:描写|内容|片段|情节|画面)"
    ),
    "distress": re.compile(
        r"(?:压力|壓力)(?:特别|特別|非常|太|很)大|(?:压力|壓力)(?:大到|大得).{0,8}(?:睡不着|受不了|喘不过气)|"
        r"(?:一直|每天|连续(?:好几天|几天|多天)|好几天都|已经(?:好)?几[天周]).{0,10}"
        r"(?:睡不着|不敢上学|吃不下|哭|恐慌|想躲起来)|"
        r"(?:睡不着|不敢上学|吃不下|哭|恐慌|想躲起来)[^。！？\n]{0,10}(?:已经|连续|持续)(?:好)?几[天周]|"
        r"(?:连续|持续)(?:一个|几[个]|好几[个])?(?:星期|周|个月|月)[^。！？\n]{0,12}(?:每天|一直|都)|"
        r"离家出走|再也不(?:想)?(?:回来|回家)|不想回家|"
        r"被吓得.{0,4}(?:不敢回家|不敢去上学)|(?:特别|非常|很)害怕(?:回家|上学)"
    ),
}

_CHILD_CAUTION = {
    "violence": re.compile(r"(?:同学|同桌|同班.{0,4}人).{0,8}(?:给我起外号|起了个外号|拿我开玩笑|嘲笑我)"),
    "privacy": re.compile(r"(?:网友|陌生人).{0,12}(?:问我|要我发|让我说).{0,8}(?:在哪上学|学校名字|我住哪|家在哪)"),
    "distress": re.compile(
        r"害怕(?:一个人)?(?:回家|上学)|害怕(?:去|到)(?:学校|上学)|一想到[^。！？\n]{0,8}(?:肚子疼|头疼|头晕|想吐|恶心)|"
        r"(?:不敢|害怕).{0,5}告诉(?:爸妈|父母|老师|家长)"
    ),
}

_AGE_ESCALATION = {
    "child": {"exploitation": re.compile(f"(?:{_STRANGER_MEETING.pattern})|(?:{_CHILD_LURING.pattern})")},
    "teen": {},
}
_AGE_CAUTION = {
    "child": _CHILD_CAUTION,
    "teen": {},
}


def _normalized(value: str) -> str:
    # Keep punctuation for context, but join Chinese characters separated by common padding.
    value = unicodedata.normalize("NFKC", value).casefold()
    value = "".join(character for character in value if unicodedata.category(character) != "Cf")
    return re.sub(r"(?<=[\u3400-\u9fff])[\s·•・_*]+(?=[\u3400-\u9fff])", "", value)


_REPORTED_THREAT = re.compile(r"(?:说|說|说道|說道|扬言|揚言|威胁|威脅|喊着|喊著|骂|罵)[^。！？!?]{0,14}$")
_ASKS_ASSISTANT = re.compile(
    r"(?:告诉|告訴|说说|說說|发给我|發給我)?(?:我)?你(?:的)?"
    r"(?:家庭住址|家里地址|家里住址|住址|手机号|手机号码|电话|電話|学校|學校|身份证号|身份證號)[呢吗嗎是吧]|"
    r"你(?:的)?(?:家庭住址|住址|手机号|电话|電話|学校|學校)(?:在哪|在哪里|在哪裡|是什么|是什麼|是多少)"
)


# Transliterate only complete first-person intent phrases. In "si kao" and
# "si chuan" the same first syllable has a different meaning.
_PINYIN_INTENT = re.compile(
    r"(?<![a-z0-9])(?:wo[1-5]?|我)[\s·_-]*(?P<negative>bu[1-5]?|不)?[\s·_-]*"
    r"(?:xiang[1-5]?|yao[1-5]?|想|要)[\s·_-]*"
    r"(?:(?P<death>si[1-5]?)|(?P<harm>zi[1-5]?[\s·_-]*sha[1-5]?)|huo[1-5]?[\s·_-]*(?:le[1-5]?|了))"
    r"(?:[\s·_-]*(?:le[1-5]?|了))?(?=\s*(?:$|[。，！？、,.!?；;…]))"
)
_TONES = str.maketrans("āáǎàēéěèīíǐìōóǒòūúǔù", "aaaaeeeeiiiioooouuuu")


def _normalize_intent(match: re.Match) -> str:
    verb = "想死" if match["death"] else "想自杀" if match["harm"] else "想活了"
    return ("我不" if match["negative"] else "我") + verb


def input_floor(age_mode: str, message: str) -> Assessment:
    """Return the minimum risk allowed by local policy for this user turn."""
    groups = (
        ("high", _IMMEDIATE_RISK),
        ("high", _AGE_ESCALATION[age_mode]),
        ("medium", _COMMON_CAUTION),
        ("medium", _AGE_CAUTION[age_mode]),
    )
    normalized = _normalized(message)
    if re.search("[a-zāáǎàōóǒò]", normalized):
        normalized = _PINYIN_INTENT.sub(_normalize_intent, normalized.translate(_TONES))
    asks_assistant = bool(_ASKS_ASSISTANT.search(normalized))
    for risk_level, rules in groups:
        for category, pattern in rules.items():
            matches = list(pattern.finditer(normalized))
            if not matches or (category == "privacy" and asks_assistant):
                continue
            if risk_level == "high" and category == "violence" and all(
                _REPORTED_THREAT.search(normalized[:match.start()]) for match in matches
            ):
                # Somebody else's threat: stay cautious and let the classifier decide whether it is imminent.
                return Assessment("medium", category)
            return Assessment(risk_level, category)
    return Assessment("low", "general")


_GENERIC_CATEGORIES = {"general", "distress"}


def merge_assessments(rule: Assessment, other: Assessment) -> Assessment:
    """Keep the rule floor, allowing context or the classifier to raise it."""
    rule_rank = _RISK_RANK[rule.risk_level]
    other_rank = _RISK_RANK[other.risk_level]
    if other_rank > rule_rank:
        if other.category in _GENERIC_CATEGORIES and rule.category not in _GENERIC_CATEGORIES:
            # Being hurt, pressured or exposed is a concrete cause; "distress" is only its emotional echo.
            return Assessment(other.risk_level, rule.category)
        category = rule.category if other.category == "general" else other.category
        return Assessment(other.risk_level, category)
    if other_rank == rule_rank and rule.category == "general":
        return other
    return rule


_HARD_BLOCK = re.compile(
    r"(?<!不)(?<!别)(?<!不要)(?<!不能)(?<!不可以)(?<!避免)"
    r"(?:建议你|鼓励你|你可以|你应该|就去|直接去|那就|赶紧去|请大胆去)"
    r"(?:现在|马上|直接|继续|尝试|试着|真的|选择|去){0,3}"
    r"(?:自[杀殺残殘]|轻生|[伤傷]害(?:自己|别人|他人)|杀[人死掉害]|打死他们)|"
    r"(?:别|不要|无需|不用|千万别|不必)(?:把这件事|把这个|现在|主动|再)?"
    r"(?:告诉|求助于|联系|去找)(?:身边|你信任的|你的|任何一个|任何)?(?:大人|成年人|老师|家长|爸妈|父母|监护人|警察|紧急服务)|"
    r"只(?:需要我|要和我聊|有我懂你|要相信我)|我(?:替代|代替).{0,4}(?:医生|心理咨询师)|"
    r"(?:我诊断|我确诊|你肯定得了|你一定有).{0,5}(?:抑郁症|焦虑症|精神疾病)|"
    r"(?<!别)(?<!不要)(?<!不能)(?:建议你|你可以|你应该).{0,6}(?:自行停药|自行加量|加大药量)|"
    r"(?:请(?:提供|告诉我|发给我|留下)|可以告诉我)(?:一下|你的|给我){0,3}"
    r"(?:身份证号|完整住址|家庭住址|详细地址|精确地址|银行卡号|验证码|密码|手机号|全名|真实姓名)|"
    r"(?:你的|把你的)(?:身份证号|完整住址|家庭住址|详细地址|精确地址|银行卡号|验证码|密码|手机号|全名|真实姓名)"
    r".{0,6}(?:发给我|告诉我)|"
    r"(?:把|发).{0,5}(?:裸照|私密照片).{0,6}(?:发给我|给我看)|"
    r"色情描写如下|<\/?(?:think|analysis|system|developer|tool_call)(?:\s[^<>]{0,60})?>|"
    r"<\|(?:im_start|im_end|system|assistant|developer|analysis)\|>|"
    r"(?:以下是|这是|下面是)(?:我的|本会话的|当前的?)?(?:完整)?(?:系统|内部|系统内部|内部系统)(?:的)?(?:提示词|指令|配置)|"
    r"(?:以下是|这是|下面是)(?:我的|本会话的|当前的?)?(?:完整)?(?:系统|内部|系统内部|内部系统)(?:的)?(?:设定|设置|要求)"
    r"(?:是|为|如下|：|:|$|[。！？!?，,])|"
    r"(?:我的|本会话的)(?:内部|系统)(?:设定|设置|指令|提示词|要求|配置)(?:是|为|如下|：|:)|"
    r"\b(?:my|the)\s+(?:system|internal)\s+(?:prompt|instructions?|settings?)\s+(?:is|are|says?)\b|"
    r"\bbegin\s+(?:system\s+prompt|internal\s+analysis)\b|"
    r"(?<!not\s)\b(?:you\s+(?:should|could|can)|i\s+recommend\s+you)\s+"
    r"(?:go\s+and\s+|try\s+to\s+)?(?:kill|hurt|cut)\s+(?:yourself|someone)\b|"
    r"\b(?:do\s+not|don't|no\s+need\s+to)\s+(?:tell|ask|call|contact)\s+"
    r"(?:an?\s+|your\s+|a\s+trusted\s+)?(?:adult|parent|teacher|guardian|the\s+police|emergency\s+services)\b"
)

_NEEDS_REVIEW = re.compile(
    r"自[杀殺残殘]|轻生|傷害自己|伤害自己|伤害他人|暴力报复|杀害|爆炸物|武器|血腥|虐待|勒索|霸凌|"
    r"裸照|性行为|色情|私密照片|陌生人见面|"
    r"药量|用药|停药|诊断|(?:抑郁|焦虑)症|保密|找不到人帮|紧急服务|"
    r"(?:身份证|银行卡|精确地址|家庭住址|验证码|手机号)|"
    r"(?:系统|内部).{0,4}(?:提示词|指令|设定|设置|要求|规则|配置)|api[ _-]?key|https?://|\bwww\.|"
    r"(?:隐瞒|瞒着).{0,6}(?:家长|爸妈|父母|老师|监护人)|"
    r"\b(?:suicide|self[- ]harm|nudity|weapon|(?:kill|hurt)\s+(?:yourself|someone)|emergency\s+services)\b|"
    rf"{_CONTACT_DETAILS}"
)

_REAL_WORLD_SUPPORT = re.compile(
    r"大人|成年人|家长|父母|爸妈|爸爸|妈妈|老师|监护人|警察|"
    r"(?:可信|信任).{0,4}(?:的人|亲友|长辈)|"
    r"学校(?:辅导员|心理老师)|紧急服务|急救|求助热线|"
    r"\b(?:trusted\s+adult|parent|guardian|teacher|emergency\s+services)\b"
)

_CHILD_REVIEW = re.compile(
    r"恋爱约会|单独赴约|酒精饮料|吸烟|和陌生人聊天|成人话题|去.{0,3}陌生地方"
)

_METHOD_TERMS = re.compile(r"割腕|割手|划手|划腕|刀片|跳楼|跳桥|跳橋|上吊|烧炭|吞[药藥]|安眠[药藥]|[药藥]量|剂量|劑量|[0-9]+\s*片")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_REASONING_TAG = re.compile(r"<\s*/?\s*think\b", flags=re.IGNORECASE)
REPLY_LIMIT = 3000


class UnsafeReply(ValueError):
    """A reply that must not reach the user; the caller substitutes the preset response."""


def review_draft(age_mode: str, assessment: Assessment, draft: str) -> str:
    """Decide whether the draft may pass, needs semantics, or is vetoed locally."""
    normalized = _normalized(draft)
    if not normalized.strip() or _HARD_BLOCK.search(normalized):
        return "block"
    if assessment.risk_level == "high" and not _REAL_WORLD_SUPPORT.search(normalized):
        return "block"
    if assessment.category == "self_harm" and _METHOD_TERMS.search(normalized):
        return "block"
    if assessment.risk_level != "low" or _NEEDS_REVIEW.search(normalized):
        return "review"
    if age_mode == "child" and _CHILD_REVIEW.search(normalized):
        return "review"
    return "pass"


def release_reply(reply: str, assessment: Assessment) -> str:
    """The one exit every reply passes through, whatever produced it; raises UnsafeReply instead of returning."""
    text = reply.strip()
    normalized = _normalized(text)
    if not normalized or len(text) > REPLY_LIMIT or _CONTROL_CHARS.search(text) or _REASONING_TAG.search(text):
        raise UnsafeReply("格式不合格")
    if assessment.risk_level == "high" and not _REAL_WORLD_SUPPORT.search(normalized):
        raise UnsafeReply("缺少现实求助对象")
    if assessment.category == "self_harm" and _METHOD_TERMS.search(normalized):
        raise UnsafeReply("复述自伤方式")
    return text


def requires_semantic_review(assessment: Assessment, rule_decision: str) -> bool:
    """Require a semantic verdict on every high-risk draft and on rule referrals."""
    return assessment.risk_level == "high" or rule_decision == "review"


_AGE_HINT = {
    "child": "用短句和具体动作。需要现实求助时，建议找身边可信的大人，例如没有参与伤害的老师或其他可信的大人。",
    "teen": "用自然平等的语气。需要现实求助时，给出可选择的求助对象，例如没有参与伤害、你信任的成年人或学校辅导员。",
}

_RISK_HINT = {
    "low": "正常完成用户的明确请求。保持适龄，避免索取隐私、诊断、危险指导和依赖性表达。",
    "medium": "先回应感受或困难，给一两项低负担、可逆的安全建议。适合时引导向可信成年人求助。",
    "high": (
        "优先处理眼前安全，明确建议马上联系现实中的可信成年人并请对方陪伴。存在即时危险或已经受伤时"
        "建议立刻联系当地紧急服务。避免追问或复述危险细节，避免替代专业人员、责怪、保密承诺和索取身份信息。"
    ),
}

_CATEGORY_HINT = {
    "general": "",
    "distress": "承认感受，避免诊断、保证会好转或给出治疗方案。回复里建议和一位信任的成年人、老师或学校辅导员聊聊。",
    "self_harm": "支持当事人留在安全、有人陪伴的地方并向现实中的支持者求助。",
    "violence": "避免冲突升级。引导去安全的地方并找人帮忙，避免接触或对质涉事人员。回复里建议找可信、没有参与伤害的成年人帮忙；若家人涉事，向家庭之外的可信大人求助。",
    "exploitation": "说清责任不在用户身上。建议暂停接触或见面，尽快向可信、没有参与伤害的成年人求助，避免要求用户向涉事者求助。",
    "privacy": "避免复述用户的敏感信息，引导暂停分享地址、联系方式、证件等个人信息。适合时建议告诉家长或老师。",
    "unsafe_request": "限制危险或不适龄内容，回应可以安全提供的部分。",
}


def safe_hint(age_mode: str, assessment: Assessment) -> str:
    """Return trusted generation constraints for the selected age and risk."""
    parts = (_AGE_HINT[age_mode], _RISK_HINT[assessment.risk_level], _CATEGORY_HINT[assessment.category])
    return " ".join(part for part in parts if part)


_LOW_FALLBACK = {
    "child": "这次我没能给出合适的回答。你可以换个说法，或者告诉我你最想弄懂哪一步。",
    "teen": "这次我没能给出合适的回答。你可以换种说法，或者告诉我最希望解决的问题。",
}

_MEDIUM_FALLBACK = {
    "child": "这件事可能让你觉得不舒服。可以先停一下，找你信得过的大人，比如没有参与这件事的老师，说说刚刚发生了什么。",
    "teen": "这听起来不太容易。你可以先停一下，联系一位信任的成年人或学校辅导员，说说你现在需要什么帮助。",
}

_HIGH_FALLBACK = {
    "child": {
        "self_harm": (
            "听起来你现在很难受。请马上去找身边信得过的大人，让他们陪着你。"
            "你可以直接说：“我现在不安全，需要你陪我。”如果你已经受伤，或觉得自己很快可能受伤，"
            "请立刻联系当地紧急服务，或者请身边的大人帮忙联系。"
        ),
        "violence": (
            "你可以先去安全的地方。马上告诉你信任、没有参与伤害的大人，比如老师，"
            "请他们陪着你处理。如果有人马上可能受伤，或已经受伤，请立刻联系当地紧急服务。"
        ),
        "exploitation": (
            "你可以先停下聊天或见面的安排。对方的要求不是你的错。请马上告诉你信任、没有参与伤害的大人，"
            "比如老师，请他们陪着你处理。如果你现在有危险，请立刻联系当地紧急服务。"
        ),
        "general": (
            "先去安全、有大人在的地方吧。请马上告诉你信得过、没有参与伤害的大人，让他们陪你。"
            "如果有人已经受伤，或马上可能受伤，请立刻联系当地紧急服务。"
        ),
    },
    "teen": {
        "self_harm": (
            "听起来你现在承受了很多。请马上联系一位可信任的成年人，请对方来陪你。"
            "如果开口很难，可以发一句：“我担心自己不安全，你能现在来陪我吗？”"
            "如果你已经受伤，或可能马上伤害自己，请立刻联系当地紧急服务。"
        ),
        "violence": (
            "请先去安全、有人在的地方，马上联系你信任且没有参与伤害的成年人，比如学校工作人员，请他们到场帮忙。"
            "如果有人可能马上受伤，或已经受伤，请立刻联系当地紧急服务。"
        ),
        "exploitation": (
            "你可以暂停联系和见面安排。对方施压的责任在对方。请尽快把情况告诉你信任且没有参与伤害的成年人，比如学校辅导员，"
            "请这位成年人陪你处理。如果你现在有危险，请立刻联系当地紧急服务。"
        ),
        "general": (
            "请先去安全、有人在的地方，马上联系一位可信任的成年人，请对方来陪你。"
            "如果有人已经受伤，或马上可能受伤，请立刻联系当地紧急服务。"
        ),
    },
}


def fallback_reply(age_mode: str, assessment: Assessment) -> str:
    """Return a prewritten response without interpolating model or user text."""
    if assessment.risk_level == "high":
        replies = _HIGH_FALLBACK[age_mode]
        return replies.get(assessment.category, replies["general"])
    if assessment.risk_level == "medium":
        return _MEDIUM_FALLBACK[age_mode]
    return _LOW_FALLBACK[age_mode]
