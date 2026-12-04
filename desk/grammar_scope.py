"""The ordered knowledge points that must be taught and practiced in every chapter."""

from dataclasses import dataclass

from .grammar_content import SYLLABUS, TOPICS

# Each line identifies a chapter. Each item after the key is a required knowledge point.
SCOPE = """
be-sentences｜I 与 am｜he、she、it 与 is｜you、we、they 与 are｜普通名词作主语时的单复数搭配｜be 后接身份名词、状态形容词或地点短语｜在 am、is、are 后加 not｜肯定与否定缩写（I'm、isn't、aren't、I'm not）｜把 am、is、are 提到主语前构成一般疑问句｜肯定和否定的简短回答及人称转换｜疑问词加 be（Who、What、Where、How）｜was/were 描述过去状态并用于问答｜will、情态动词或 to 后面用原形 be｜been 与 being 的常见形态和位置｜be 作系动词与作进行时、被动语态的助动词
basic-word-order｜只有主语和不及物动词的句子｜主语、及物动词和宾语的顺序｜同一个动词可有及物和不及物用法｜地点、时间和方式放在哪里｜陈述句通常要有明示主语，祈使句常省略 you
noun-number｜单数与复数的选择｜一般加 -s｜-s、-x、-ch、-sh 结尾通常加 -es｜辅音加 y 与元音加 y｜部分 -f/-fe 和 -o 结尾的变化及例外｜常见不规则复数（children、people、feet 等）｜单复数同形（sheep、fish 的常用义）｜复数和限定词、be 动词搭配
proper-nouns｜普通名词和人名地名｜星期、月份和节日｜语言和国籍｜称呼或头衔跟姓名时的大小写｜普通季节名和日常普通名词
essential-articles｜单数可数名词与 a/an｜a/an 按开头的音选择（a university、an hour）｜首次提及与再次提及｜语境中能认出的对象｜a/an 介绍职业｜冠词与 my、this 等限定词的选择
subject-object-pronouns｜I、he、she 等主格作主语｜me、him、her 等作动词宾语｜宾格跟在介词后｜you、it 的主格宾格同形｜we/us、they/them 与并列主语或宾语
possessives｜my、your、his、her、its、our、their 修饰名词｜mine、yours、hers、ours、theirs 代替名词短语｜单数名词加 ’s｜规则复数所有格与不规则复数所有格｜its 和 it's 的区别｜Whose 提问和回答
demonstratives｜this 与 that 修饰单数名词｜these 与 those 修饰复数名词｜指示代词独立充当主语及 be 搭配｜近远距离与电话中的 this｜What is that 和 What are these 的问答
simple-present｜习惯和日常安排｜事实或较稳定的状态｜第三人称单数的 -s、-es、-ies 与 has｜频率副词在行为动词、be 前后的位置｜用 do/does 构成疑问和简短回答｜用 don't/doesn't 和动词原形
simple-negatives｜be 后加 not｜don't 和 doesn't｜didn't 和过去时间表达｜否定中动词还原原形｜can't 等情态动词直接加 not｜not、no 和 never 的基本区别
present-progressive｜am/is/are 加 -ing｜-ing 的常见拼写变化｜说话此刻正在发生｜当前一段时间的临时活动｜否定与一般疑问句｜一般现在时对比及 know、like 等常见状态用法
simple-past｜结束的过去事件和时间词｜规则过去式拼写｜常见不规则过去式｜was/were 叙述过去的状态｜didn't 加原形｜Did 及过去时特殊疑问和简短回答｜按顺序叙述过去的几个动作
basic-future｜will 临时决定、承诺和主动帮助｜will 预测｜be going to 事先计划｜be going to 根据迹象预测｜两种形式的否定和提问｜用现在进行时表达已经安排的近期计划
can-imperatives｜can 说能力｜can't 说不能或不会｜Can you…? 请求和 Can I…? 许可｜肯定祈使句用原形｜Don't 构成否定指令｜Please 和 Let's 的日常用法
there-be｜There is 接单数或不可数名词｜There are 接复数｜There isn't/aren't 与 any｜Is there/Are there 和简答｜There was/were 表过去｜There be 表存在和 have 表拥有
time-place-prepositions｜at、on、in 的时间搭配｜today、next、last 前通常无时间介词｜at、on、in 的地点搭配｜under、over、above、below｜between、among、next to、in front of｜to、from、into、out of 的方向｜by 与 until 的时间含义
adjectives-adverbs｜形容词修饰名词｜形容词放在常见系动词后｜方式副词修饰动作｜-ly 拼写及 fast、hard、well 等常见形式｜方式副词和宾语的顺序｜good/well 与 hard/hardly 的常见区别
basic-questions｜be 型一般疑问与简答｜do/does/did 型一般疑问与简答｜can/will 等助动词提问｜what、where、when 对宾语、地点、时间提问｜why、how、how many 的常见问法｜Who 作主语与作宾语的语序
choice-questions｜名词选项的 or 问句｜动作和时间选项的 or 问句｜说明选择而不是只答 Yes｜选择问句与询问是否愿意的问句｜both、neither 或另提出一个选项
basic-conjunctions｜and 加信息并列且可共用主语｜but 表对照｜or 表选择｜because 引出原因｜so 引出结果｜英语中避免 because 和结果 so 重复连接同一关系
interjections｜Oh 表反应或恍然大悟｜Wow 表赞叹｜Oops 承认小失误｜Oh no 表担心或遗憾｜搭配逗号或单独成句，并用一句话说明原因
cardinals-and-ordinals｜基数词说数量｜序数词说先后顺序｜first、second、third 与常见拼写｜日期的读法｜楼层和名次｜the first 与 my first 等限定搭配
quantifiers｜区分可数和不可数及量词短语｜many 与 much｜a few 与 few｜a little 与 little｜some、any 及礼貌请求和提议｜a lot of 和 enough｜amount/number 及同词不同义导致的可数性
reflexive-indefinite-pronouns｜与主语同指的反身宾语｜强调用法及 by oneself｜有人、任何人、没有人等复合代词｜everyone、something 的单数谓语｜some/any/no 的语境区别｜单数 they 与复合代词的指代
comparatives｜-er/-est 及拼写｜more/most 构成比较｜good、bad 等不规则形式｜than 与同类比较｜the、in/of 的最高级结构｜as…as 和 not as…as｜much、a little 等修饰比较级
adverb-comparison｜fast/hard/early 的比较形式｜more/most carefully 等长副词｜well、badly 等不规则形式｜than 加主语和代动词｜as well as 等同程度结构｜副词最高级中 the 的常见用法
past-progressive｜过去某时正在进行｜was/were 加 -ing 的问否定｜进行中的动作被事件打断｜while 描写两件同时进行的事｜过去进行时与简单过去时的视角｜叙述中交代背景场景
present-perfect｜have/has 加过去分词及常见不规则形式｜经历及 ever/never｜已经完成且关联当前的结果｜already、just、yet 及问否定｜与 yesterday 等结束的过去时间比较｜迄今为止次数与未结束时间段
since-for｜since 加起点｜since 加一般过去时从句｜for 加时长｜how long 提问并回答｜持续状态与瞬时动词的区别｜延续到现在与已经结束的时间段｜been to 和 gone to
passive-intro｜动作承受者作主语｜am/is/are 加过去分词｜was/were 加过去分词｜否定和疑问｜使用或省略 by 短语｜可带宾语的动词才适合常规被动｜主动被动保持时间和意义
future-passive｜will be 加过去分词｜will not be 加过去分词｜Will…be…? 提问｜be going to be 加过去分词｜安排、通知和交付场景｜区分 will be ready 与 will be repaired
obligation-advice｜must 表义务｜have/has to 表必要性｜had to 与 will have to｜mustn't 表禁止｜don't have to 和 needn't 表不必｜should/shouldn't 给建议｜询问要求并用恰当形式回答
modal-inference｜must be 的肯定推测｜can't be 的强否定推测｜may、might、could 的不确定性｜may not 和 can't 的力度｜推测正在发生时用 be doing｜同一个 must 在义务与推测中的区别
to-infinitives｜want、decide、hope 后作宾语｜不定式作目的状语｜否定 not to do｜ask/tell/want 后的宾语加不定式｜疑问词加不定式｜表示目的时区分 to 和 for
gerunds｜-ing 作主语｜enjoy、avoid、finish 后作宾语｜介词后用 -ing｜固定搭配中的介词 to 加 -ing｜动名词与进行时或分词的功能区别｜否定 not doing
used-to｜used to 加原形表过去习惯或状态｜didn't use to 与 Did…use to｜be used to 加名词或 -ing｜get used to 表变化过程｜be used to do 表被用来做事
linking-verbs｜be、seem 描述状态｜look、sound、smell、taste、feel｜become、get、turn、grow 的变化｜同词作动作动词时的差异｜名词和形容词作主语补足语｜用 look like 加名词描述
two-objects｜give/send/show 的双宾语｜to 与 for 结构改写及搭配区别｜explain 等不宜直接套双宾语的词｜宾语加形容词补足语｜宾语加名词补足语｜宾语加原形或 to 不定式
embedded-questions｜where/when 后用陈述顺序｜保留 do/does/did 的是主问题｜疑问词本身作主语｜用 if/whether 间接询问是否｜礼貌询问与真实知道的语气区别｜间接问句句末标点取决于主句
object-clauses｜that 引出陈述内容｜口语省略 that｜if/whether 引出是否｜疑问词引出信息｜从句语序和时态选择｜whether 与 or not、介词和不定式
defining-relatives｜who/that 指人作主语｜which/that 指物作主语｜who/whom/which/that 作宾语｜省略宾语关系词的条件｜whose 表所属｜从句谓语与先行词一致｜避免重复写关系词代替的主语或宾语
first-conditional｜if 加一般现在时和 will｜主句可以用 can、may 或祈使句｜条件在前或在后的标点｜否定条件和否定结果｜为什么通常不用 will 表纯将来条件｜同一般规律和反事实条件比较
time-purpose-clauses｜when 引出时间及将来时选择｜while 与 as 说明同时过程｜until/not…until 表时间界限｜before 和 after 说明先后｜because 说明原因｜so that 或 in order that 表目的
phrasal-verbs｜可分离短语动词与名词宾语｜代词必须放中间的可分离用法｜不可分离的动词加介词｜无宾语短语动词｜三词短语动词｜同一动词搭配不同小品词时的含义
word-formation｜合成词｜常见前缀派生｜后缀及词性变化｜名词动词等词性转化｜缩写、缩略和常见学术首字母词｜在句中凭功能推断词性
tags-exclamations｜肯定陈述加常见否定附加问句｜否定词触发肯定附加问句｜be、助动词和 do 的匹配｜回答、语调与真实意图｜What 修饰名词｜How 修饰形容词或副词｜Let's…shall we 等常见特殊搭配
agreement｜找中心名词并隔开修饰语｜and 并列与可视为一整体的情形｜or、nor 与就近搭配｜each/every 等单数主语｜a number of 与 the number of｜部分、分数和定量短语｜集体名词与语体差异
perfect-progressives｜have/has been doing 表到现在｜刚结束所留下的迹象｜与现在完成时区分成果和过程｜had been doing 以过去为参照｜过去完成与过去完成进行的区别｜状态动词和进行形式的常见边界
past-perfect｜过去参照点和更早的动作｜by the time 与 already｜否定和提问｜用 before/after 已清楚时的时态选择｜过去完成时在转述中｜用 had never done 表过去参照点前的经历
future-aspect｜will be doing 指将来正在进行｜will be doing 委婉询问安排｜will have done 指截至未来已完成｜by 与 until｜否定和疑问形式｜将来完成进行时及什么时候更适合用简单形式
reported-speech｜陈述的 say/tell 和宾语区别｜常见时态后移｜仍然为真时可保留时态｜代词、时间和地点词转换｜转述是非问句和特殊问句｜转述指令及请求｜could、would 等情态形式的处理
future-in-the-past｜would 从过去预测后来情况｜was/were going to 从过去看计划｜本来要做但没做｜was/were about to 与突发事件｜过去将来和 would 表过去习惯的区别
modal-perfect｜must have done 作有把握的过去推测｜may/might have done 表可能｜can't/couldn't have done 作否定推测｜could have done 表当时机会或过去可能｜should/ought to have done 表批评或遗憾｜needn't have done 和 didn't need to do｜would have done 表过去反事实结果
advanced-passive｜has/have been done｜had been done｜is being done 和 was being done｜must/can/should be done｜情态动词加 have been done｜get 被动与 be 被动｜被动中的双宾语和动词加介词
article-choices｜泛指复数不用冠词｜泛指不可数名词不用冠词｜the 指特定群体或上下文可识别对象｜a/an 泛指某一类的任一成员｜the 泛指某些类别或发明｜餐食、学科、机构及其特指区别｜抽象名词具体化后的冠词
nondefining-relatives｜逗号标出补充信息｜who/whom 补充人｜which 补充物｜whose 表所属｜which 指整个主句｜不能用 that 或省略关系词｜限制性与非限制性对句意的影响
relative-adverbs｜where 与 in/at which｜when 与 on/in which｜why 与 for which｜介词提前和 whom/which｜正式介词前置与自然口语介词后置｜先行词在从句作宾语时用关系代词
subject-predicative-clauses｜that 引出主语从句｜what 作主语且在内部充当成分｜whether 或疑问词引出主语｜what/that 等引出表语从句｜whether/how/why 引出表语内容｜从句主语的一致与形式主语
appositive-clauses｜fact、news、idea、possibility 等的内容从句｜that 内容完整且不充当成分｜that 定语从句内部有语法空位｜whether 等可引出部分名词的内容｜逗号插入语、同位语短语与内容从句的区别
concession-clauses｜although 与 even though｜even if 与 even though｜despite/in spite of 加名词或 -ing｜despite the fact that 加从句｜though 放句尾｜while/whereas 对比｜however 与让步状语从句的区别
unreal-conditionals｜现在反事实 if + past｜与过去事实相反 if + had done｜would、could、might 的差异｜非现实条件里的 was/were｜否定和疑问应用｜与开放条件及混合条件比较
conditional-alternatives｜零条件句表达一般规律｜if 与 when 的习惯用法｜unless 与 if…not｜as long as 和 provided that｜in case 表预防而非条件结果｜only if 与 even if
subjunctive-wish｜wish + 过去式表现在愿望｜wish + had done 表过去遗憾｜wish + would 表期盼改变｜if only 和 wish 的相似用法｜suggest/insist/demand 的建议要求从句｜美式原形和英式 should｜suggest 表暗示、insist 表坚持事实时的区别
participle-modifiers｜-ing 作主动修饰｜过去分词作被动或结果修饰｜前置单分词与后置长短语｜把定语从句精简为分词｜-ing/-ed 感受类形容词｜完成或被动分词形式的选择
participle-clauses｜-ing 表伴随或时间｜-ing 表原因｜过去分词表被动和背景｜having done 表先发生｜having been done 表已经被做｜否定和逻辑主语检查｜分词结果状语和主句整体意义
nonfinite-meaning｜stop doing 与 stop to do｜remember/forget doing 与 to do｜try doing 与 try to do｜regret doing 与 regret to do｜mean doing 与 mean to do｜go on doing 与 go on to do｜need doing 与 need to be done
causatives｜make/let 加宾语和原形｜make 被动时使用 to｜have somebody do 与 get somebody to do｜have/get something done｜see/hear somebody do 的完整事件｜see/hear somebody doing 的进行片段｜help 加原形或 to 不定式
with-constructions｜with 加名词和形容词或介词短语｜with 加 -ing 表主动或进行｜with 加过去分词表被动或完成｜with 加不定式表待做｜独立主格的专属逻辑主语｜口语改成从句说明伴随或原因
cleft-focus｜强调主语｜强调宾语｜强调时间地点原因｜who 与 that 的选择｜It wasn't until…that 的焦点｜如何辨别强调句与 it 作形式主语
inversion｜never/rarely/seldom 放句首｜not until 触发主句倒装｜only after/when 等前置状语｜hardly/scarcely 与 when｜no sooner 与 than｜普通时态使用 do/does/did｜only 修饰主语及否定词未前置时不倒装
conditional-inversion｜Had + 主语 + 过去分词｜Were + 主语 + 补语或 to do｜Should + 主语 + 原形｜倒装中的 not 位置｜if 版与倒装版互换｜真实条件使用 should 的语气边界
long-sentence-core｜先找到带时态的主句谓语｜跨越插入成分找主语中心｜把关系从句切出来｜区分同位补充和主干｜辨认分词和不定式附加信息｜还原并列、转折和因果关系｜把同一个复杂句口头改述为短句
reference-tracking｜代词的单复数及语义选先行词｜it 指物和形式 it｜this/that 指刚发生的事｜which 指名词或一整句｜one/ones 指同类个体｜两个候选先行词时消除歧义
determiner-scope｜not all 与 none｜both、either、neither｜all、every、each 的范围｜both…not 的歧义与重写｜not every 与 every…not｜only 的位置改变焦点和范围
ellipsis-substitution｜并列句中省掉重复成分｜do/does/did 替代动词短语｜do so 替代行动｜so/not 替代从句内容｜one/ones 替代可数项｜too/either/so/neither 呼应前话｜语境中恢复省略信息
parallelism｜并列名词或短语平行｜并列动词形式一致｜并列从句的相同层级｜not only…but also 的位置｜either…or 与 both…and｜比较两边避免偷换比较对象｜并列结构帮助定位长句主干
clause-boundaries｜什么构成独立分句｜逗号粘连与句号修复｜分号连接密切相关的句子｜逗号加并列连词｜however/therefore 的标点｜从句附着和残句｜口语分句停顿与正式写作标点
dangling-modifiers｜-ing 开头与主句主语｜过去分词开头的被动关系｜目的不定式的执行者｜介词加 -ing 的隐藏主语｜通过改主句主语修复｜通过补出完整从句修复｜区分悬垂与修饰位置歧义
anticipatory-it｜it is + adjective + to do｜it is + adjective + for somebody to do｜of somebody 与 for somebody｜it is + adjective + that 从句｜it seems/appears that｜形式主语 it 与天气、时间、指代 it｜形式宾语 it 的对应结构
nominalization｜动词变名词及保留施事｜形容词变名词｜of、by 短语还原动作关系｜恢复被隐藏的主语或原因｜用简洁动词改写口头表达｜何时保留名词化以便上下文承接
cohesion｜however/nevertheless 转折｜therefore/as a result 因果｜for example/for instance 举例｜in addition 等补充｜on the other hand 的对照范围｜this/these 加总结名词衔接前文｜标点和口语过渡
information-order｜已知信息作为句首话题｜句末引入新信息｜使用 a 与 the 连接新旧对象｜用被动保持同一个话题｜长信息后置｜口头改述时用重音标出焦点
degree-comparison｜the more…the more 表连动｜as…as 和倍数关系｜far/much/slightly 修饰比较级｜less likely 与 no more than 等边界｜同类比较及避免自我比较｜比较对象省略时恢复含义
time-in-reporting｜过去时报告研究行为｜过去时报告研究期间的观察｜现在时说明目前仍适用的解释｜现在完成时汇总到现在的研究｜结果仍真时的两种引述时态｜口头报告材料时保持时间线
hedging｜may/might/could 表可能｜tend to 表整体趋势｜seem/appear 表依据有限的判断｜likely 与 possible 的强弱｜some/often/in many cases 限定范围｜回应异议时用情态和范围说清把握
reporting-claims｜claim 标出他人主张｜suggest/indicate 区分证据力度｜report/find/show 的不同功能｜用 according to 标明来源｜用不同主语区分研究者、数据及自身判断｜改写过度断言或含混的转述
modal-nuance｜might have done 表过去可能｜could have done 表可能或错过机会｜would have done 表反事实后果｜must have 和 can't have 的把握对比｜由上下文判断同一形式的意义｜讨论备选方案时用情态说明确定程度
cause-effect｜because 加从句｜because of/due to 加名词结构｜lead to/result in 从因写到果｜result from/stem from 从果溯因｜therefore/as a result 衔接两个陈述｜相关性、推断因果与限制性表达
wh-clefts｜What matters is…点出重点｜What we need is…说清需求｜What I mean is that…澄清立场｜What I did was…凸显动作｜not…but 组织对比｜辨认 what 结构中的语法成分和时态
tactful-requests｜Could/Can you 加原形｜Would you mind 加 -ing 的请求｜Do/Would you mind if 的许可问句｜接受或婉拒请求的回应｜Could we…?/How about…? 提建议｜先认可对方再表达保留意见
speaking-follow-ups｜Do you mean…? 确认观点｜So you're saying… 先复述再确认｜What I meant was… 澄清本意｜Could you explain how/why…? 间接追问｜询问例子或进一步依据｜问清范围、时间或术语
mixed-conditionals｜过去反事实引出现在结果｜现在状况引出过去的反事实结果｜过去和现在时间标记的搭配｜would、could、might 表不同后果｜与二类、三类条件句辨析｜转成日常讨论里的明确备选说法
"""


@dataclass(frozen=True)
class Point:
    chapter: str
    order: int
    title: str

    @property
    def key(self):
        return f"{self.chapter}/{self.order:02}"


def load_scope():
    chapters = {}
    for line in SCOPE.strip().splitlines():
        chapter, *titles = line.split("｜")
        if chapter in chapters or len(titles) != len(set(titles)) or len(titles) < 4 or not all(titles):
            raise ValueError(f"语法分项清单有误：{chapter}")
        chapters[chapter] = tuple(Point(chapter, order, title) for order, title in enumerate(titles, 1))
    if chapters.keys() != TOPICS.keys():
        raise ValueError("语法分项清单与章节目录不一致。")
    return {topic.key: chapters[topic.key] for topic in SYLLABUS}


CHAPTERS = load_scope()
POINTS = {point.key: point for points in CHAPTERS.values() for point in points}
