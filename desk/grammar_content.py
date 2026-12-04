"""The grammar syllabus and validation rules used by the course importer."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    key: str
    title: str
    description: str


LEVELS = (
    Level("primary", "小学", "从人、物和动作开口，读懂基本句型。"),
    Level("middle", "初中", "把时态、比较和基本从句用进日常交流。"),
    Level("high", "高中", "拆解复杂从句，掌握非谓语和强调。"),
    Level("college", "大学／六级", "理解长句，在讨论中陈述观点和理由。"),
)


@dataclass(frozen=True)
class Topic:
    key: str
    level: str
    title: str
    english: str
    focus: str


def topics(level, entries):
    return tuple(Topic(key, level, title, english, focus) for key, title, english, focus in entries)


SYLLABUS = (
    topics("primary", (
        ("be-sentences", "be 动词与身份描述", "Be in simple sentences", "am/is/are after the subject; safe statements and short replies"),
        ("basic-word-order", "主语、动词和宾语", "Basic word order", "subject and intransitive verb versus subject, transitive verb and object"),
        ("noun-number", "名词单数与复数", "Singular and plural nouns", "regular plurals and common irregular plurals"),
        ("proper-nouns", "专有名词和大写", "Proper nouns and capitalization", "distinguish common nouns from names of people, places, languages, days and months"),
        ("essential-articles", "基础冠词 a、an、the", "Basic articles", "first mention, known reference, and pronunciation before an"),
        ("subject-object-pronouns", "人称代词主格和宾格", "Subject and object pronouns", "she/her, they/them in distinct positions"),
        ("possessives", "物主代词与名词所有格", "Possessives", "my/mine and someone's with everyday belongings"),
        ("demonstratives", "指示代词 this 和 that", "Demonstratives", "this/that/these/those and number agreement"),
        ("simple-present", "一般现在时与日常习惯", "Simple present", "habits and third-person singular; typical time expressions"),
        ("simple-negatives", "基础否定句", "Basic negatives", "be + not versus do/does/did not + base verb; standard contractions"),
        ("present-progressive", "现在进行时与正在发生的事", "Present progressive", "be + -ing for what is happening at the moment"),
        ("simple-past", "一般过去时与过去经历", "Simple past", "finished past events and irregular verbs; did + base form"),
        ("basic-future", "will 和 be going to", "Basic future expressions", "common decisions and prior plans without treating their uses as absolute"),
        ("can-imperatives", "can 与基本祈使句", "Can and simple instructions", "simple ability or requests with can; base verb in direct instructions"),
        ("there-be", "There is 和 There are", "Existential there", "introduce objects or places with singular and plural agreement"),
        ("time-place-prepositions", "时间和地点介词", "Prepositions of time and place", "at a time or point, on a day or surface, in a period or area"),
        ("adjectives-adverbs", "形容词与方式副词", "Adjectives and adverbs of manner", "describe people or things versus how an action is done"),
        ("basic-questions", "一般疑问句与特殊疑问句", "Basic question forms", "be and do question order, plus questions with what/where/when"),
        ("choice-questions", "选择疑问句", "Alternative questions", "ask a choice with or and reply with the option, e.g. Would you like tea or juice?"),
        ("basic-conjunctions", "and、but、or、because", "Basic linking words", "addition, contrast, alternatives, or reasons in short connected sentences"),
        ("interjections", "感叹词与简短回应", "Interjections in conversation", "natural exclamations such as Oh, Wow, and Oops, clear punctuation and a simple follow-up"),
        ("cardinals-and-ordinals", "基数词与序数词", "Cardinal and ordinal numbers", "quantity versus order, common dates or floor numbers"),
    )) + topics("middle", (
        ("quantifiers", "可数、不可数与数量词", "Countability and quantifiers", "many/much, a few/a little, some/any and countability"),
        ("reflexive-indefinite-pronouns", "反身代词与复合不定代词", "Reflexive and indefinite pronouns", "myself/yourself as object for the same person and someone/everyone with singular agreement"),
        ("comparatives", "比较级与最高级", "Comparatives and superlatives", "than, the most, irregular comparison and strength"),
        ("adverb-comparison", "副词的比较级与最高级", "Comparing how actions are done", "faster, more carefully, the most clearly, better/best; compare actions, including an irregular form"),
        ("past-progressive", "过去进行时与背景动作", "Past progressive", "a continuing past action interrupted by an event; when/while"),
        ("present-perfect", "现在完成时与现在的关联", "Present perfect", "experience or present result compared with a finished past time"),
        ("since-for", "since、for 与持续到现在", "Since and for", "starting point versus duration; been and gone or already/yet only if useful"),
        ("passive-intro", "一般时态的被动语态", "The basic passive", "choose an action's receiver as topic; be + past participle"),
        ("future-passive", "一般将来时的被动语态", "The future passive", "will be + past participle for upcoming announcements or arrangements"),
        ("obligation-advice", "义务、建议和禁止", "Modals for obligation and advice", "must, mustn't, have to, don't have to, and should"),
        ("modal-inference", "用情态动词推测", "Modals for present inference", "must, may, might, and can't for degrees of confidence"),
        ("to-infinitives", "不定式作宾语和目的状语", "To-infinitives", "want/decide + to and to express purpose"),
        ("gerunds", "动名词作主语或宾语", "Gerunds", "activity as subject; enjoy/avoid or after a preposition"),
        ("used-to", "used to、be used to 和 get used to", "Past habits and growing accustomed", "past habits with base verb and becoming accustomed with a noun or -ing form"),
        ("linking-verbs", "系动词和主语补足语", "Linking verbs and complements", "feel/look/become + adjective and distinguish an action verb"),
        ("two-objects", "双宾语和宾语补足语", "Indirect objects and complements", "give me advice versus make me feel welcome; establish both patterns"),
        ("embedded-questions", "间接问句语序", "Embedded questions", "Could you tell me where ... is? statement order after a question word"),
        ("object-clauses", "宾语从句", "Object clauses", "that/if/whether or what after think/know/wonder with clear meaning"),
        ("defining-relatives", "限制性定语从句", "Defining relative clauses", "who/which/that, and when the object relative can be omitted"),
        ("first-conditional", "真实条件句", "Real conditionals", "present-form if clause in ordinary future conditions; main clause predictions"),
        ("time-purpose-clauses", "时间、原因和目的从句", "Time, reason, and purpose clauses", "when/until, because and so that, with a concise primary example"),
        ("phrasal-verbs", "短语动词的宾语位置", "Object placement in phrasal verbs", "separable turn off and inseparable look after; placement of it/them"),
        ("word-formation", "构词法与词性判断", "Word formation and word classes", "compounds, derivation, conversion and short forms; illustrate inferring the right word class from a sentence"),
        ("tags-exclamations", "反意疑问句与感叹句", "Tag questions and exclamations", "confirmation tags and natural what/how emphasis"),
    )) + topics("high", (
        ("agreement", "复杂主语的主谓一致", "Agreement in complex subjects", "find the head noun across intervening phrases; a number of vs the number of"),
        ("perfect-progressives", "现在和过去完成进行时", "Perfect progressive forms", "focus on ongoing activity or duration up to a reference point"),
        ("past-perfect", "过去完成时与事件先后", "Past perfect", "an earlier event anchored to another past point"),
        ("future-aspect", "将来进行时和将来完成时", "Future progressive and future perfect", "in progress at a future time versus complete by a deadline"),
        ("reported-speech", "直接引语与间接引语", "Reported speech", "backshift and pronoun/time changes, with context where backshift is optional"),
        ("future-in-the-past", "过去将来时", "Future in the past", "would or was going to from an earlier perspective; explain when a plan did not happen"),
        ("modal-perfect", "情态动词加 have done", "Modal perfect forms", "distinguish should have, could have and must have with context"),
        ("advanced-passive", "复合时态和情态动词的被动", "Advanced passive forms", "has been done and must be done without changing the main agent"),
        ("article-choices", "零冠词和泛指", "Generic references and zero articles", "general plural or uncountable nouns versus a specific group"),
        ("nondefining-relatives", "非限制性定语从句", "Non-defining relative clauses", "comma-separated extra information, who/which and whole-clause which"),
        ("relative-adverbs", "关系副词与介词加关系代词", "Relative adverbs and preposition + relative pronoun", "when/where/why versus preposition + which/whom in reading and natural speech"),
        ("subject-predicative-clauses", "主语从句与表语从句", "Subject and predicative clauses", "what or that as subject; linking complement in a useful pair of examples"),
        ("appositive-clauses", "同位语从句与定语从句辨析", "Appositive content clauses", "the fact that ... fills a noun's content versus a relative gap"),
        ("concession-clauses", "让步与转折", "Concession and contrast", "although/even though versus despite/in spite of with correct complements"),
        ("unreal-conditionals", "与现在和过去事实相反的条件句", "Unreal conditionals", "if + past and if + past perfect, with matching would clauses"),
        ("conditional-alternatives", "一般规律与其他条件表达", "Zero conditionals and alternatives to if", "ordinary zero conditionals, unless as if not, and as long as in a natural context"),
        ("subjunctive-wish", "wish 与建议中的虚拟表达", "Wish and mandative constructions", "wish + past forms and suggest that + base verb in standard American English"),
        ("participle-modifiers", "分词作名词修饰语", "Participles as modifiers", "present participles active versus past participles passive/result"),
        ("participle-clauses", "分词作状语", "Participial clauses", "separate main action from background and make the understood subject match"),
        ("nonfinite-meaning", "不定式和动名词的意义差别", "Infinitives vs gerunds", "stop to do vs stop doing or remember doing vs remember to do"),
        ("causatives", "使役与感官动词的补足语", "Causative and perception complements", "make/let + object + base verb, have something done, and hear someone do/doing"),
        ("with-constructions", "with 复合结构与独立主格", "With constructions and absolutes", "with + noun + complement; contrast formal absolute and conversational alternative"),
        ("cleft-focus", "It is … that 强调句", "It-clefts", "put focus on person/time/reason while preserving the original proposition"),
        ("inversion", "否定词前置与部分倒装", "Partial inversion", "never/rarely/not until fronted with subject–auxiliary inversion; formal reading"),
        ("conditional-inversion", "省略 if 的条件倒装", "Inverted conditionals", "Had I known, Were it possible, and Should you need, with a natural if equivalent for speaking"),
    )) + topics("college", (
        ("long-sentence-core", "长难句断句与主干定位", "Finding the backbone of a long sentence", "identify the main clause amid appositives and relative or participial modifiers"),
        ("reference-tracking", "指代和范围", "Reference and scope", "it/they/this/which in connected writing; identify the intended antecedent"),
        ("determiner-scope", "限定词与否定的范围", "Determiners and the scope of negation", "distinguish not all from none and both from either or neither using unmistakable contexts"),
        ("ellipsis-substitution", "省略和替代", "Ellipsis and substitution", "so/do so/one/ones in clear everyday or academic contexts"),
        ("parallelism", "并列与平行结构", "Parallel structure", "find equivalent forms with not only…but also or in an argument"),
        ("clause-boundaries", "句子边界和逗号粘连", "Clause boundaries and comma splices", "separate independent clauses with a semicolon, period, or coordinator"),
        ("dangling-modifiers", "悬垂修饰语和逻辑主语", "Dangling modifiers", "find and repair the missing subject in a participle opener"),
        ("anticipatory-it", "形式主语 it", "Anticipatory it", "move long infinitive and that-clause subjects after the predicate"),
        ("nominalization", "名词化与学术长句", "Nominalization", "read dense statements and recast at least one into direct spoken verbs"),
        ("cohesion", "指向上下文的衔接表达", "Cohesion in connected text", "however/therefore/for instance with function and punctuation"),
        ("information-order", "句首话题与句末新信息", "Topic and new information", "use familiar information as the subject and introduce one new point near the end in a short context"),
        ("degree-comparison", "程度比较与程度递进", "Degree and comparison", "the more…the more, far more, less likely; correct comparands"),
        ("time-in-reporting", "报告趋势时的时态切换", "Tense in reports and discussion", "past for a completed study and present for its result or general explanation"),
        ("hedging", "有分寸地表达观点", "Hedging and calibrated claims", "may/tend to/appear to used naturally in speaking and careful reading"),
        ("reporting-claims", "引用观点与区分说话者", "Reporting claims", "claim/suggest/indicate + that and distinguish an author's evidence from a claim"),
        ("modal-nuance", "推测与反事实的语气区别", "Modals in discussion", "might have and would have for possibility versus unreal result"),
        ("cause-effect", "区分原因、结果和相关性", "Cause and effect", "because/because of, lead to/result from and their different noun/clause frames"),
        ("wh-clefts", "What matters is … 组织观点", "Wh-clefts and focus", "highlight a point naturally with what matters/what I mean/what we need"),
        ("tactful-requests", "礼貌请求、建议和保留意见", "Tactful everyday interaction", "Could you…, Would you mind -ing…, I see your point, but… with natural responses"),
        ("speaking-follow-ups", "复述确认与追问", "Clarification and follow-up questions", "Do you mean that…, What I meant was…, and an indirect follow-up such as Could you explain how…?"),
        ("mixed-conditionals", "混合条件句和备选方案", "Mixed conditionals", "past unreal cause and present consequence; useful conversational paraphrase"),
    ))
)

TOPICS = {topic.key: topic for topic in SYLLABUS}
FIELDS = {
    "pattern": 170, "rule": 210,
    "reading": 450, "translation": 320, "reading_question": 180, "analysis": 310,
    "speaking_prompt": 250, "speaking_answer": 290, "variation_prompt": 190, "variation_answer": 270,
    "mistake": 250, "correction": 250, "mistake_reason": 220,
}
ENGLISH = ("reading", "speaking_answer", "variation_answer", "mistake", "correction")
CHINESE = ("rule", "translation", "reading_question", "analysis", "speaking_prompt", "variation_prompt", "mistake_reason")


def validate_lessons(records, expected_keys):
    expected_keys = tuple(expected_keys)
    if not isinstance(records, list) or len(records) != len(expected_keys):
        raise ValueError(f"预计收到 {len(expected_keys)} 课。")
    validated = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("每课必须是一个 JSON 对象。")
        key = record.get("key")
        if not isinstance(key, str) or key not in expected_keys or key in validated:
            raise ValueError("返回的课程编号与请求不一致。")
        clean = {"key": key}
        for name, limit in FIELDS.items():
            value = record.get(name)
            if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
                raise ValueError(f"{key} 的 {name} 缺失或过长。")
            clean[name] = " ".join(value.split())
        for name in ENGLISH:
            if re.search(r"[\u3400-\u9fff]", clean[name]) or len(re.findall(r"[A-Za-z]+", clean[name])) < 2:
                raise ValueError(f"{key} 的 {name} 需要是完整英文表达。")
        for name in CHINESE:
            if not re.search(r"[\u3400-\u9fff]", clean[name]):
                raise ValueError(f"{key} 的 {name} 需要中文说明。")
        samples = ("reading", "speaking_answer", "variation_answer")
        if len({clean[name].casefold().strip(" .!?") for name in samples}) != len(samples):
            raise ValueError(f"{key} 的阅读、口语和换词练习需要使用三个不同句子。")
        if clean["mistake"] == clean["correction"]:
            raise ValueError(f"{key} 的易错句和改正句相同。")
        validated[key] = clean
    return [validated[key] for key in expected_keys]
