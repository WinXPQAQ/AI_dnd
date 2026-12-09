"""Authored circumstances of the two-day Emberlight adventure."""

SQUARE, FORGE, CHAPEL, CELLAR, FOREST, TAVERN = (
    "village_square", "forge", "chapel", "cellar", "forest_edge", "tavern"
)
MIRA, RON, HARLAN, KIDS, PRIEST, SCOUT, HEAD, GUARD = (
    "mira_blacksmith", "accomplice_steward", "merchant_harlan", "kids_troupe",
    "priest_alaric", "scout_naia", "village_head", "old_guard_tomas"
)
PLAYER = "player"
STEEL, LEDGER, COPY, LETTER, METER, INCENSE = (
    "sunsteel_ingot", "ember_ritual_ledger", "ledger_copy", "academy_letter",
    "arcane_meter", "hallow_incense_bundle"
)
OPENING = 17 * 60 + 40
REHEARSAL = 19 * 60
WHEELS = REHEARSAL + 25
CURTAIN = REHEARSAL + 55
MIRA_PACKS = 23 * 60 + 40
MIDNIGHT = 24 * 60
LAST_FERRY = MIDNIGHT + 25
GONE = MIDNIGHT + 45
DAWN = MIDNIGHT + 6 * 60
VESPERS = MIDNIGHT + 17 * 60 + 30
CEREMONY = MIDNIGHT + 18 * 60
MOMENTS = (
    (REHEARSAL, "rehearsal"), (WHEELS, "wheels"), (CURTAIN, "curtain"),
    (MIRA_PACKS, "packing"), (MIDNIGHT, "midnight"), (LAST_FERRY, "last_ferry"),
    (GONE, "departure"), (DAWN, "dawn"), (VESPERS, "vespers"), (CEREMONY, "ceremony"),
)
UNTIL = {"rehearsal": REHEARSAL, "cart": WHEELS, "midnight": MIDNIGHT,
         "dawn": DAWN, "vespers": VESPERS, "ceremony": CEREMONY}
OCCUPATIONS = {
    MIRA: "铁匠，管灯芯和铁匠铺的账", RON: "库房管事，管钥匙和开库登记",
    HARLAN: "行商，罗谢货栈的掌柜", KIDS: "扮纸狼的少年剧团，小栀领戏",
    PRIEST: "牧师，主持祝福", SCOUT: "斥候，巡林追踪",
    HEAD: "村长，接待学院来客", GUARD: "守夜的老卫兵，记巡更簿",
}

VOICES = {
    MIRA: "矮人铁匠，说话省字。学徒时打的第一把汤勺，柄歪向左边。师父正好是左撇子，用得勺底都薄了。听人说起一件她打的东西用了多少年，比听人夸漂亮更高兴。",
    RON: "罗恩管库房，家里做饭也归他。手头紧时他能把一锅白豆煮出三种吃法，第二天压成饼煎是他最喜欢的。懂得被人当众催还小钱是什么滋味，旁人手头拮据，他肯替人留脸面。",
    HARLAN: "跑盐布生意的行商。少年时跟车学外乡话，最先会说的是三个地方的‘贵了’。精于还价，也肯帮留宿过他的人捎一封没油水的家信。",
    KIDS: "小栀领着另外五个孩子，开幕戏排了整一个月。纸狼里得藏两个人，前腿想鞠躬，后腿跟着一撅就把前腿撅翻了。她挺在乎有人肯坐到谢幕，尤其盼着演后腿的孩子也分到掌声。",
    PRIEST: "阿拉里克主持礼仪。头一回主持婚礼，把新郎的名字念成了他爹的，新娘凑到他耳边轻轻纠正。如今有人忘了祝词，他肯等那人自己想起来。分得清亲耳听见和心里猜的事。",
    SCOUT: "奈娅在野外认路。小时候跟了半个山坡的‘狼印’，在沟底撞见邻家的狗正埋骨头。她不怕承认看错，对没亲眼看见的事留一分。",
    HEAD: "奥尔德担心人群一慌会挤坏井栏；听见井下的响声会让孩子离井沿远些。第一次张罗灯节，按辈分排好了长凳。等他致辞回来，凳子全叫人抬去跟朋友挨着坐了。他乐意拿这件事打趣自己，办事很在意哪家会被落下。",
    GUARD: "托马斯当年守边哨，轮班的人都会烙葱饼，偏他每次一翻都掉馅。聊起过往，他记得伙房里的人比记得长官的演说清楚。巡更账记得细，也分得清哪件事可以明早再吵醒人家。",
}
# Secret knowledge never doubles as dialogue material. Its release requires a
# committed discovery or the evidence rules in confront().
FACTS = {
    "wick_measure": ("阿拉里克用棉线在灯座上量过一圈，铜芯照着线结绕，能稳稳卡进灯座。", [PRIEST]),
    "carter_claim": ("车夫说他替罗谢货栈把箱子送到渡口，自称没开过箱。", []),
    "guard_report": ("托马斯在林口记下了空着货名的运单，押车人用的是罗谢货栈的签。", []),
    "ron_rounds": ("罗恩管备用钥匙的领用，黄昏常在酒馆登记，入夜去礼拜堂当值。", [MIRA, HEAD, GUARD, PRIEST, RON]),
    "ritual_custody": ("礼拜堂领的是打好的灯芯。原钢由米拉锁在铺里，祭柜里只有灯座和祝祷用具。", [PRIEST, MIRA, HEAD]),
    "key_register": ("米拉亲手锁过钢箱。备用钥匙的领用归罗恩登记，钥匙当晚经了谁的手仍待核实。", [MIRA, RON]),
    "key_receipt": ("罗恩随身的领钥簿上，末笔只有他自己的押记。领钥人的名字和还钥时辰都空着。", [RON]),
    "night_watch": ("托马斯通常把巡更簿夹在酒馆的账本里。要查哪一更换过人，得去翻那本簿子。", [GUARD, PRIEST, HEAD]),
    "missing_signature": ("酒账背面一行行都是巡更的押记。昨夜礼拜堂那一栏写了时辰，画押处却空着。", [GUARD]),
    "ferry_departed": ("渡口更夫报信，最后一辆补轮车已经过河。", []),
    "cart_cargo": ("篷布底下摞着盐袋。最底下的木箱没合严，缝里露出三道并排的錾纹，箱盖上钉着罗谢货栈的货签。", []),
    "wrapped_steel": ("地窖架脚下夹着一包蓝布，裂口露出带三道錾纹的银亮金属。", []),
    "steel_missing": ("节前黄昏，米拉发现锁库里的日耀钢失踪。灯节定在次日傍晚。", [PLAYER,MIRA,HEAD,RON,HARLAN]),
    "locks": ("锁眼四周没有新划痕，锁舌搭得严丝合缝。", [MIRA]),
    "payment": ("账上记着一笔给“罗谢货栈”的预付款：十七枚银角，货名栏空着。", [MIRA,HARLAN]),
    "tunnel": ("地窖旧通道里压着一截蓝麻绳，门轴上的油还是新的。", [PRIEST,RON,HARLAN]),
    "cart_mark": ("朝黑松林去的车辙右侧窄一指，车轮补过一道铁箍。", [SCOUT,HARLAN]),
    "witness": ("纸狼肚子里的孩子看见一串钥匙垂过井栏；拿钥匙的人用蓝绳扎袖口。", [KIDS]),
    "confession": ("罗恩承认他收钱开过侧门，愿意交出备用钥匙作证。", []),
    "caught": ("你从车箱里取出一块银亮金属，棱边并排三道錾纹。压在底下的货签印着“罗谢货栈”。", []),
    "incense_list": ("木梯口清单的干香一栏尚未勾上。", [PRIEST]),
    "need_incense": ("祭台还缺一把干香，礼拜堂地窖有上一季的存货。", [PRIEST]),
}
# Durations are limits on a proposed action, not a per-message advance.
DURATIONS = {
    "hail_cart": (2, 5),
    "dispatch": (2, 5),
    "reflect": (0, 2), "ask": (2, 5), "talk": (4, 20), "inspect": (8, 25), "copy": (4, 12),
    "borrow": (3, 8), "return": (3, 8), "pledge": (3, 8), "promise": (2, 5),
    "share": (2, 8), "introduce": (2, 5), "intercept": (8, 30),
    "confront": (5, 20), "prepare": (15, 90), "announce": (7, 20),
    "improvise": (4, 25), "move": (0, 0),
}
GUIDE = {
    "hail_cart": "在林口叫住车夫询问货物，只交谈",
    "dispatch": "请在场的老卫兵独自去查货车；玩家留在原处",
    "reflect": "内心盘算或温习已知线索，旁人听不见", "move": "前往 destination", "ask": "澄清/问一句，2–5分钟", "talk": "与 target 长谈",
    "inspect": "检查场所/物证，可指定 item 或 fact；调查锁箱不用传账册",
    "copy": "经同意抄账；留原件", "borrow": "借出实物原件", "return": "归还/索回，指明 item",
    "pledge": "用学院封信抵押以看账，可同回合抄数", "promise": "向 target 承诺，statement 写所许之事",
    "share": "把已知 fact 转告在场 target，可指定在场 source 为原知情人；私下说用 private",
    "introduce": "自称真/假名，statement 只填名字，target 为听者",
    "watch": "参加、帮助或看完广场孩子的彩排，主动赶场可填 destination",
    "intercept": "追车、截货、埋伏、取回钢锭；宜指定现场和 technique",
    "confront": "向当面 target 亮证或施压", "prepare": "锻灯芯/造替代灯芯/补香，item 对应原料或 substitute_wick",
    "announce": "向广场村民公开实情；若公开账目用 fact=payment",
    "wait": "按分钟等待或明确跳至 until", "attend": "去广场参加点灯、正式点火",
    "improvise": "自由使用法术、工具与环境；填写 technique 和欲影响的 item/target",
}
