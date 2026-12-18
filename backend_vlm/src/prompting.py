"""Image-grounded instructions for the six exhibition presets."""
import re
SYSTEM = 'Report only visible evidence in this single camera image. Do not assume a requested condition is true. Use one short sentence. Do not repeat yourself or infer speech, intentions, or hidden attributes.'
# "Find ..." presets are search requests, not yes/no questions: the answer names who matches, or says in a
# fixed phrase that nobody does. "Is anyone carrying a bag?" is a yes/no question and answers Yes/No after
# naming the object. Wording measured on Qwen3-VL-4B at 640x360 over 40 demo frames (see README); a leading
# "Yes./No." or a "Found:/Not found:" tag made the model affirm eagerly or glue both tags together.
PRESETS = {
    'find someone wearing black shirts.': 'What colors are the visible shirts or blouses? Distinguish shirts from outer jackets, vests, and dresses. Then state whether a black shirt is actually visible. Keep your answer under 35 words.',
    'find someone with glasses.': 'Find anyone wearing eyeglasses; look at each visible face. If you find one, say who wears them in one short sentence. If no eyeglasses are visible, or every face is too small or turned away to tell, say "No one with glasses is visible".',
    'find people who are sitting.': 'Find anyone seated on a chair, couch, bench or step. Standing, walking and leaning do not count. If you find one, describe that person in one short sentence. If nobody is seated, say "No one is sitting" and add in a few words what the people are doing.',
    'is anyone carrying a bag?': 'What is being carried: a bag/backpack, a cardboard box, or nothing? First identify the object, then answer whether it is a bag. Example: "A cardboard box, not a bag. No." Example: "A backpack on a shoulder. Yes." Use one short answer.',
    'how many people are talking right now?': 'This is a still image without audio. Explain in one short sentence why the number of people talking cannot be reliably determined. Do not give a count or guess who is speaking.',
    'describe the scene in each camera view.': 'Describe the visible setting and main visible activity in one sentence, at most 25 words. Do not infer speech or intentions.',
}


GENERIC_SUFFIX = '\nIf this is a yes/no question about the image, start with Yes, No, or Uncertain and give brief visible evidence. If it asks you to find or look for people or things, do not start with Yes or No: say how many match and describe them in a few words, or say that none match. Otherwise answer the question directly. Never invent details too small to see.'

# Touch-screen languages. The system instruction stays in English (the presets were tuned with it)
# plus an answer-language rule. Every fixed phrase a verdict is parsed from is in the answer language.
# Measured per language on Qwen3-VL-4B at 640x360 over the 40 bench frames against hand labels (see
# README): tasks written fully in the answer language win for the bag preset; the English task with a
# localized fixed phrase wins for black shirts (find-style, which also stops Chinese from always
# affirming) and for Korean glasses/sitting. Localized examples are copied verbatim by the model and a
# required closing Yes/No word makes it affirm eagerly, so neither is used beyond the bag preset.
LANGUAGES = ('en', 'ko', 'ja', 'zh')
LANGUAGE_NAMES = {'ko': 'Korean', 'ja': 'Japanese', 'zh': 'Simplified Chinese'}

# The preset questions as frontend/public/questions/<lang>.json shows them, mapped to the preset key.
# Korean has its own set: Qwen3-VL-4B handles Korean worst of the four languages (19.9% on the
# Korean multimodal benchmark KMMMU) and the English set's fine
# details (glasses, shirt colors under jackets) left Korean near "always no". Searches for one large,
# salient object or place score 35-39/40 in Korean instead; their keys exist only in LOCALIZED_TASKS['ko'].
PRESET_QUESTIONS = {
    'ko': {
        '노트북을 사용하는 사람을 찾아줘.': 'find people using a laptop.',
        '상자를 들고 있는 사람을 찾아줘.': 'find people carrying a box.',
        '에스컬레이터나 계단에 있는 사람을 찾아줘.': 'find people on an escalator or stairs.',
        '소파에 앉아 있는 사람을 찾아줘.': 'find people sitting on a sofa.',
        '가방을 든 사람을 찾아줘.': 'find people carrying a bag.',
        '각 카메라 화면의 장면을 설명해줘.': 'describe the scene in each camera view.',
    },
    'ja': {
        '黒いシャツを着ている人を探して。': 'find someone wearing black shirts.',
        'メガネをかけている人を探して。': 'find someone with glasses.',
        '座っている人を探して。': 'find people who are sitting.',
        'バッグを持っている人はいますか？': 'is anyone carrying a bag?',
        '今話している人は何人いますか？': 'how many people are talking right now?',
        '各カメラの映像の様子を説明して。': 'describe the scene in each camera view.',
    },
    'zh': {
        '找出穿黑色衬衫的人。': 'find someone wearing black shirts.',
        '找出戴眼镜的人。': 'find someone with glasses.',
        '找出坐着的人。': 'find people who are sitting.',
        '有人拿着包吗？': 'is anyone carrying a bag?',
        '现在有几个人在说话？': 'how many people are talking right now?',
        '描述每个摄像头画面中的场景。': 'describe the scene in each camera view.',
    },
}

LOCALIZED_TASKS = {
    'ko': {
        'find someone wearing black shirts.': 'Find anyone wearing a black shirt, T-shirt, blouse or top. Black jackets, blazers, dresses and pants do not count. If you find one, describe that person in one short sentence. If none, say "검은 셔츠를 입은 사람은 없습니다" and name the visible shirt colors.',
        'find someone with glasses.': 'Find anyone wearing eyeglasses; look at each visible face. If you find one, say who wears them in one short sentence. If no eyeglasses are visible, or every face is too small or turned away to tell, say "안경을 쓴 사람은 보이지 않습니다".',
        'find people who are sitting.': 'Find anyone seated on a chair, couch, bench or step. Standing, walking and leaning do not count. If you find one, describe that person in one short sentence. If nobody is seated, say "앉아 있는 사람은 없습니다" and add in a few words what the people are doing.',
        'is anyone carrying a bag?': '들고 있거나 메고 있는 것은 무엇인가요: 가방/백팩, 골판지 상자, 또는 아무것도 없음? 먼저 물건을 밝히고, 그다음 그것이 가방인지 답하세요. 예시: "골판지 상자이며 가방이 아닙니다. 아니요." 예시: "어깨에 멘 백팩입니다. 예." 짧게 한 번만 답하세요.',
        'how many people are talking right now?': '이것은 소리가 없는 정지 이미지입니다. 말하고 있는 사람의 수를 신뢰성 있게 판단할 수 없는 이유를 짧은 한 문장으로 설명하세요. 숫자를 말하거나 누가 말하는지 추측하지 마세요.',
        'describe the scene in each camera view.': '보이는 장소와 주요 활동을 한 문장, 25단어 이내로 묘사하세요. 대화나 의도는 추측하지 마세요.',
        # Korean-only presets. Korean wording won for laptop, box and escalator; the English task won for
        # sofa and bag (Korean bag missed 4/11 bags). The English box task mixed in Japanese katakana.
        'find people using a laptop.': '노트북 컴퓨터를 사용하고 있는 사람을 찾으세요. 데스크톱 모니터, 태블릿, 휴대폰은 해당하지 않습니다. 찾으면 그 사람을 짧은 한 문장으로 묘사하세요. 해당하는 사람이 한 명도 없을 때만 "노트북을 사용하는 사람은 없습니다"라고 말하세요.',
        'find people carrying a box.': '골판지 상자를 들거나 옮기고 있는 사람을 찾으세요. 가방, 서류철, 태블릿은 해당하지 않습니다. 찾으면 그 사람을 짧은 한 문장으로 묘사하세요. 해당하는 사람이 한 명도 없을 때만 "상자를 든 사람은 없습니다"라고 말하세요.',
        'find people on an escalator or stairs.': '에스컬레이터나 계단 위에 서 있거나 걷고 있는 사람을 찾으세요. 평평한 바닥에 있는 사람은 해당하지 않습니다. 찾으면 그 사람을 짧은 한 문장으로 묘사하세요. 해당하는 사람이 한 명도 없을 때만 "에스컬레이터나 계단에 있는 사람은 없습니다"라고 말하세요.',
        'find people sitting on a sofa.': 'Find anyone sitting on a sofa, couch or armchair. Office chairs, dining chairs and benches do not count. If you find one, describe that person in one short sentence. If nobody is, say "소파에 앉아 있는 사람은 없습니다".',
        'find people carrying a bag.': 'Find anyone carrying a bag, backpack, briefcase or suitcase. Cardboard boxes, folders and tablets do not count. If you find one, describe that person in one short sentence. If nobody is, say "가방을 든 사람은 없습니다".',
    },
    'ja': {
        'find someone wearing black shirts.': 'Find anyone wearing a black shirt, T-shirt, blouse or top. Black jackets, blazers, dresses and pants do not count. If you find one, describe that person in one short sentence. If none, say "黒いシャツを着ている人はいません" and name the visible shirt colors.',
        'find someone with glasses.': '見える顔を一つずつ確認し、眼鏡をかけている人を探してください。見つかったら、誰が眼鏡をかけているかを短い1文で答えてください。眼鏡が見えない場合、またはどの顔も小さすぎたり後ろを向いていて判断できない場合は「眼鏡をかけている人は見当たりません」と答えてください。',
        'find people who are sitting.': '椅子、ソファ、ベンチ、段差に座っている人を探してください。立っている、歩いている、寄りかかっている人は含みません。見つかったら、その人を短い1文で説明してください。座っている人がいなければ「座っている人はいません」と答え、人々が何をしているかを数語で付け加えてください。',
        'is anyone carrying a bag?': '持ち運ばれているものは何ですか：バッグ/リュック、段ボール箱、または何もない？まず物を特定し、次にそれがバッグかどうか答えてください。例：「段ボール箱で、バッグではありません。いいえ。」例：「肩にかけたリュックです。はい。」短く1回だけ答えてください。',
        'how many people are talking right now?': 'これは音声のない静止画です。話している人数を確実に判断できない理由を短い1文で説明してください。人数を答えたり、誰が話しているかを推測したりしないでください。',
        'describe the scene in each camera view.': '見える場所と主な活動を1文、50文字以内で説明してください。会話や意図は推測しないでください。',
    },
    'zh': {
        'find someone wearing black shirts.': 'Find anyone wearing a black shirt, T-shirt, blouse or top. Black jackets, blazers, dresses and pants do not count. If you find one, describe that person in one short sentence. If none, say "没有人穿黑色衬衫" and name the visible shirt colors.',
        'find someone with glasses.': '逐一查看画面中可见的脸，找出戴眼镜的人。如果找到，用一句简短的话说明是谁戴着眼镜。如果看不到眼镜，或者所有的脸都太小或背对镜头而无法判断，就说“看不到戴眼镜的人”。',
        'find people who are sitting.': '找出坐在椅子、沙发、长椅或台阶上的人。站着、走路和倚靠都不算。如果找到，用一句简短的话描述这个人。如果没有人坐着，就说“没有人坐着”，并用几个词补充人们在做什么。',
        'is anyone carrying a bag?': '被携带的是什么：包/背包、纸箱，还是什么都没有？先说出物品，再回答它是不是包。例如：“一个纸箱，不是包。否。”例如：“肩上背着一个背包。是。”只简短回答一次。',
        'how many people are talking right now?': '这是一张没有声音的静止图像。请用一句简短的话解释为什么无法可靠判断有几个人在说话。不要给出人数，也不要猜测谁在说话。',
        'describe the scene in each camera view.': '用一句话描述可见的场所和主要活动，不超过40个字。不要推测对话或意图。',
    },
}

LOCALIZED_GENERIC_SUFFIX = {
    'ko': '\n이미지에 대한 예/아니요 질문이면 "예", "아니요", "불확실" 중 하나로 시작하고 보이는 근거를 짧게 말하세요. 사람이나 물건을 찾아 달라는 요청이면 "예"나 "아니요"로 시작하지 말고, 해당하는 것이 몇 명(개)인지 말하고 몇 단어로 묘사하세요. 없으면 없다고 말하세요. 그 밖에는 질문에 바로 답하세요. 너무 작아서 보이지 않는 세부 사항은 지어내지 마세요.',
    'ja': '\n画像についてのはい/いいえで答えられる質問なら、「はい」「いいえ」「不明」のいずれかで始め、見える根拠を短く述べてください。人や物を探す依頼なら、「はい」「いいえ」で始めず、該当するものが何人（いくつ）あるかを述べ、数語で説明してください。なければないと答えてください。それ以外は質問に直接答えてください。小さすぎて見えない細部をでっち上げないでください。',
    'zh': '\n如果这是关于图像的是非题，请以“是”、“否”或“不确定”开头，并简要说明可见的依据。如果是要求查找人或物，不要以“是”或“否”开头，请说出符合的有几个（几人），并用几个词描述；如果没有，就说没有。否则直接回答问题。不要编造小到看不清的细节。',
}


# Free input. SYSTEM alone ties every answer to the image, so "2+1" got a head count and "explain Dijkstra's
# algorithm" got "not found"; a question that is not about the image is answered directly instead. The
# presets keep SYSTEM, which they were tuned with.
FREE_SYSTEM = 'Answer about this single camera image from visible evidence only. Do not assume a requested condition is true. If the question is not about the image (arithmetic, general knowledge, a definition), answer it directly and briefly without mentioning the image, and do not start with Yes or No. Use one or two short sentences. Do not repeat yourself or infer speech, intentions, or hidden attributes.'

# A free find request is answered with a head count, not Yes/No, so it highlights no card like the Find
# presets. The generic suffix asks for that and the model tells a request from a question: a word list
# either missed phrasings (捜して, "Can you find") or caught yes/no questions about the scene ("Is anyone
# searching their bag?", "监控探头里有人吗").


def normalize_language(language):
    return language if language in LANGUAGES else 'en'


def preset_key(question, language='en'):
    """The preset key of an English preset or of a preset button in `language`, else None.

    Only the request's own language is searched: a Korean-only preset sent with another language
    (a stale button right after a switch, a queued question) has no task there and is a free question.
    """
    key = question.strip().lower()
    if key in PRESETS:
        return key
    return PRESET_QUESTIONS.get(language, {}).get(question.strip())


def build_prompt(question, language='en'):
    language = normalize_language(language)
    rule = '' if language == 'en' else f' Always answer in {LANGUAGE_NAMES[language]} only.'
    key = preset_key(question, language)
    if key:
        return SYSTEM + rule, LOCALIZED_TASKS.get(language, {}).get(key) or PRESETS[key]
    return FREE_SYSTEM + rule, question + LOCALIZED_GENERIC_SUFFIX.get(language, GENERIC_SUFFIX)


def _bag_verdict(answer):
    """Verdict for the bag preset, whose task says "identify the object, then answer".

    Qwen3-VL-4B answers it with "Nothing.", "Nothing. Not a bag.", "A cardboard box, not a bag. No."
    or "A backpack on a shoulder. Yes.", and with several objects it may negate one and then affirm
    another ("A cardboard box, not a bag; a backpack on a shoulder. Yes."). So an opening "Nothing"
    or "No bag" is a no, a negation in the last clause is a no, and otherwise the trailing or
    leading Yes/No decides.
    """
    if re.match(r'^\s*(?:nothing|no bags?)\b', answer, re.I):
        return 'no'
    clauses = [part for part in re.split(r'[.;]', answer) if part.strip()]
    if clauses and re.search(r'\b(?:no bags?|not a bag)\b', clauses[-1], re.I):
        return 'no'
    match = re.search(r'\b(yes|no)\s*[.!]?\s*$', answer, re.I) or re.match(r'^\s*(yes|no)\b', answer, re.I)
    if match:
        return match.group(1).lower()
    if re.search(r'\b(?:no bags?|not a bag|nothing)\b', answer, re.I):
        return 'no'
    return None


def _sitting_verdict(answer):
    """The preset says "No one is sitting" for a miss and describes the seated person otherwise."""
    if re.match(r'^\W*(?:no one|nobody|none)\b.*\b(?:sitting|seated)', answer, re.I):
        return 'no'
    if re.search(r'\b(?:is|are) (?:sitting|seated)\b|\bsits?\b|\bseated\b|\bsitting\b', answer, re.I):
        return 'yes'
    return None


def _glasses_verdict(answer):
    """The preset says "No one with glasses is visible" for a miss and names the wearer otherwise."""
    if re.match(r'^\W*(?:no one|nobody|none|no eyeglasses|no glasses)\b', answer, re.I):
        return 'no'
    if re.search(r'\b(?:wears?|wearing|with|has|have) (?:eye)?glasses\b|\b(?:eye)?glasses (?:on|are visible)', answer, re.I) \
            and not re.search(r'\bno (?:one|eyeglasses|glasses)\b|\bnot wearing\b|\bdoes not wear\b|\bwithout\b', answer, re.I):
        return 'yes'
    if re.search(r'\bno (?:one|eyeglasses|glasses)\b|\bnot (?:visible|wearing)\b', answer, re.I):
        return 'no'
    return None


def _black_shirt_verdict(answer):
    """The preset lists shirt colors, then states whether a black shirt is actually visible.

    The explicit statement decides ("A black shirt is present." / "No black shirt is visible."); a
    person described as wearing a black shirt counts only when there is no explicit statement.
    """
    garment = r'(?:shirt|t-shirt|top|blouse)s?'
    # "No black shirt is visible" contains "black shirt is visible", so the negation is checked first.
    if re.search(rf'\bno black {garment}\b|\bblack {garment} (?:(?:is|are) )?not (?:actually |clearly )?(?:visible|present)\b'
                 r'|\bno one is wearing a black\b|\bno visible black\b', answer, re.I):
        return 'no'
    if re.search(rf'\bblack {garment} (?:is|are) (?:actually |clearly |visibly |indeed )?(?:visible|present|worn)\b'
                 rf'|^\W*black {garment} visible\b', answer, re.I):
        return 'yes'
    if re.search(rf'\bwear(?:s|ing)? a black {garment}\b|\bin a black {garment}\b', answer, re.I):
        return 'yes'
    return None


FIND_VERDICTS = {
    'find people who are sitting.': _sitting_verdict,
    'find someone with glasses.': _glasses_verdict,
    'find someone wearing black shirts.': _black_shirt_verdict,
}


# Localized find presets. Answers paraphrase the "nobody" phrase as often as they quote it
# ("사람이 가방을 들고 있지 않습니다", "座っている人は見当たりません", "没有坐着的人"), so the verdict reads the
# clauses that name the searched object: one without a negation is a match, and if every such clause
# is negated it is a miss. A negation in a clause that does not name the object ("얼굴은 보이지
# 않습니다") does not undo a match; only when no clause names the object does any negation ("아무도
# 없습니다") count as a miss. Korean is split at "있고"/"는데" but not at a bare "고", which would cut
# "들고 있는 사람은 없습니다" into a match and a negation.
SEARCH_OBJECTS = {
    'ko': {
        'find people using a laptop.': r'노트북|랩톱',
        'find people carrying a box.': r'상자|박스',
        'find people on an escalator or stairs.': r'에스컬레이터|계단',
        'find people sitting on a sofa.': r'소파|안락의자|암체어',
        'find people carrying a bag.': r'가방|백팩|배낭|캐리어',
        'find people who are sitting.': r'앉',
        'find someone with glasses.': r'안경',
        'find someone wearing black shirts.': r'검(?:은|정)(?:색)?(?: |의 )?(?:셔츠|티셔츠|상의|블라우스)',
    },
    'ja': {
        'find people who are sitting.': r'座|腰(?:掛|か)け|着席',
        'find someone with glasses.': r'眼鏡|メガネ|めがね',
        'find someone wearing black shirts.': r'黒(?:い|色の?|の)?(?:シャツ|Tシャツ|トップス|ブラウス)',
    },
    'zh': {
        'find people who are sitting.': r'(?<!乘)坐',  # not 乘坐, "to ride" an escalator
        'find someone with glasses.': r'眼镜',
        'find someone wearing black shirts.': r'黑色?的?(?:衬衫|T恤|上衣)',
    },
}
NEGATIONS = {
    'ko': r'없|않|아무도|아닙|아님',
    'ja': r'ません|(?<!少)ない|なし|誰も|見当たら',
    # 不 also starts words that negate nothing: 不少 (many), 不远 (near), 不时 (now and then).
    'zh': r'没|无|不(?!少|远|同|久|仅|但|时|停|断)|未',
}
CLAUSE_BREAKS = {
    'ko': r'[.!?。,\n]|지만|으며|이며|며(?=\s)|있고(?=\s)|는데(?=\s)',
    'ja': r'[。．.!！?？、,\n]|けど|けれど',
    'zh': r'[。.!！?？，,；;\n]|但是|但',
}


def _search_verdict(key, answer, language):
    clauses = [c for c in re.split(CLAUSE_BREAKS[language], answer) if c.strip()]
    negated = [bool(re.search(NEGATIONS[language], c)) for c in clauses]
    naming = [neg for c, neg in zip(clauses, negated) if re.search(SEARCH_OBJECTS[language][key], c)]
    if naming and not all(naming):
        return 'yes'
    if naming or any(negated):
        return 'no'
    return None


# Bag preset per language: opening "nothing", "not a bag" clause, trailing yes/no word, the yes word,
# and an "it is a bag" clause. A reply without a trailing yes/no falls back to a leading one
# ("いいえ、何も持っていません"), then to the clauses. "不是" is listed so its "是" is not read as yes.
LOCALIZED_BAG = {
    'ko': (r'^\W*(?:아무것도|가방(?:은|이) 없)',
           r'(?:가방|백팩|배낭|캐리어)(?:이|은|도)? (?:아닙|없|아님)|(?:가방|백팩|배낭)(?:을|를) (?:들|메)(?:고 있)?지 않',
           r'(예|아니요|아니오)\s*[.!]?\s*$', '예',
           r'(?:가방|백팩|배낭)(?:입니다|이 있|을 (?:들|메))'),
    'ja': (r'^\W*(?:何も|バッグはありません)',
           r'(?:バッグ|リュック|かばん|鞄)(?:では|じゃ)(?:ありません|ない)|(?:バッグ|リュック|かばん|鞄)(?:は|が|も)?(?:ありません|ない|持っていません)',
           r'(はい|いいえ)\s*[。.!！]?\s*$', 'はい',
           r'(?:バッグ|リュック|かばん|鞄)(?:です|があります|はあります|を(?:持|背負|かけ))'),
    'zh': (r'^\W*(?:什么都没有|没有)', r'(?:不是|没有|没)(?:一个)?\S{0,3}?(?:包|背包|手提包|公文包|挎包)',
           r'(不是|是|否)\s*[。.!！]?\s*$', '是',
           r'(?<!不)是(?:一个)?\S{0,4}包|背包|手提包|公文包|挎包'),
}

# Free questions: the generic suffix asks a yes/no answer to open with "yes" or "no"; the model also
# opens with the colloquial forms (네, 是的, 不是). "네" counts only before punctuation, since "네 명"
# means "four people".
LOCALIZED_YES_NO = {
    'ko': (r'^\W*(?:(예|아니요|아니오|아뇨)(?=[\s.,!]|$)|(네)(?=[.,!]|$))', {'예', '네'}),
    'ja': (r'^\W*(はい|いいえ)(?=[\s。、,.!！]|$)', {'はい'}),
    'zh': (r'^\W*(是的|不是|是|否)(?=[\s。，,.!！]|$)', {'是的', '是'}),
}


def _localized_verdict(key, answer, language):
    if key in SEARCH_OBJECTS[language]:
        return _search_verdict(key, answer, language)
    if key == 'is anyone carrying a bag?':
        nothing, not_bag, final, yes_word, is_bag = LOCALIZED_BAG[language]
        if re.search(nothing, answer):
            return 'no'
        clauses = [part for part in re.split(r'[.。;；]', answer) if part.strip()]
        if clauses and re.search(not_bag, clauses[-1]):
            return 'no'
        match = re.search(final, answer)
        if match:
            return 'yes' if match.group(1) == yes_word else 'no'
        verdict = _leading_yes_no(answer, language)
        if verdict:
            return verdict
        if re.search(not_bag, answer):
            return 'no'
        return 'yes' if re.search(is_bag, answer) else None
    if key is None:
        return _leading_yes_no(answer, language)
    return None


def _leading_yes_no(answer, language):
    pattern, yes_words = LOCALIZED_YES_NO[language]
    match = re.search(pattern, answer)
    if not match:
        return None
    word = next(group for group in match.groups() if group)
    return 'yes' if word in yes_words else 'no'


NO_VERDICT_PRESETS = {'how many people are talking right now?', 'describe the scene in each camera view.'}


def answer_match(question, answer, language='en'):
    """Whether the answer says yes or no: parsed from a preset's own phrasing, else a leading yes/no word.

    Every free input counts as a question, with or without a question mark; the generic suffix makes a
    yes/no question open with yes or no, and any other answer has no leading yes/no word.
    """
    language = normalize_language(language)
    key = preset_key(question, language)
    if language != 'en':
        return _localized_verdict(key, answer, language)
    if key == 'is anyone carrying a bag?':
        return _bag_verdict(answer)
    if key in FIND_VERDICTS:
        return FIND_VERDICTS[key](answer)
    if key in NO_VERDICT_PRESETS:
        return None
    # Free questions, and English questions a bench --presets-json run adds as presets.
    match = re.match(r'^\s*(yes|no)\b', answer, re.I)
    return match.group(1).lower() if match else None


def answer_verdict(question, answer, language='en'):
    """The card highlight. The "Find ..." presets are searches, not yes/no questions, so they highlight
    nothing; the bench still scores them with answer_match. Every language's buttons are checked, since a
    stale button sent with another language is answered as a free question but is still a search. A free
    find request is answered without a leading Yes/No (see the generic suffix), so it gets no verdict."""
    if any((preset_key(question, other) or '').startswith('find ') for other in LANGUAGES):
        return None
    return answer_match(question, answer, language)
