"""Every rule-based report sentence, in English and Marathi, in one place for proofreading.

Each entry is a template with {placeholders}; code fills the numbers in (engine.report_text).
Both languages of an entry must use exactly the same placeholders (a test checks this), so the
two reports always show identical numbers. Marathi is written by people, not by Gemini, and
needs no model call. docs/marathi_templates.md is generated from this file by
scripts/export_marathi_templates.py.

Conventions
- Numbers stay as Western digits (0-9) in both languages, as in Marathi-medium JEE material.
- Chapter and topic names stay in English: JEE is taught and examined with English terms.
- "{A_x}" in an action stands for "{action_<n>_x}" of the action's rank n (report_rules).

Keys
- student.headline.<situation>, student.action.<cause>, student.next.<1-3>,
  student.keep_pace, student.review_wrong
- class.headline.<case>, class.action.<kind>, class.next.<1-3>
- insight.<name>: the single sentences next to the charts (rank, class average, marks lost by
  question style, class result per question); see engine.insights
- label.<name>: short words used inside facts (question labels, "and", ...)
"""

from collections.abc import Sequence

from telescore.core.models import Language

EN = Language.EN
MR = Language.MR

TEMPLATES: dict[str, dict[Language, str]] = {
    # ----------------------------------------------------------------- student headlines
    "student.headline.all_correct": {
        EN: "All {correct} right: {score} out of {max_score}. Careful, clean work from start to finish.",
        MR: "सर्व {correct} बरोबर: {max_score} पैकी {score} गुण. सुरुवातीपासून शेवटपर्यंत काळजीपूर्वक, नीटनेटके काम.",
    },
    "student.headline.guessing": {
        EN: (
            "You scored {score} out of {max_score}. Most of the marks you lost went on answers given in a few "
            "seconds, and those are the easiest marks to win back."
        ),
        MR: (
            "तुम्हाला {max_score} पैकी {score} गुण मिळाले. गमावलेले बहुतेक गुण काही सेकंदांत दिलेल्या उत्तरांवर "
            "गेले, आणि तेच गुण परत मिळवणे सर्वात सोपे आहे."
        ),
    },
    "student.headline.rushing": {
        EN: (
            "You scored {score} out of {max_score}. You worked carefully at the start, then the "
            "{rushing_last_label} went by too fast."
        ),
        MR: (
            "तुम्हाला {max_score} पैकी {score} गुण मिळाले. सुरुवातीला तुम्ही काळजीपूर्वक सोडवले, पण "
            "{rushing_last_label} सोडवताना खूप घाई झाली."
        ),
    },
    "student.headline.many_skips": {
        EN: (
            "You scored {score} out of {max_score} and left {skipped} questions blank. A blank can never "
            "score, so that is where your next marks are."
        ),
        MR: (
            "तुम्हाला {max_score} पैकी {score} गुण मिळाले आणि {skipped} प्रश्न तुम्ही सोडून दिले. सोडलेल्या "
            "प्रश्नाला कधीच गुण मिळत नाहीत, म्हणून तुमचे पुढचे गुण तिथेच आहेत."
        ),
    },
    "student.headline.topic_cluster": {
        EN: (
            "You scored {score} out of {max_score}. Your wrong answers bunched up in one topic, "
            "{action_1_topic}, so one focused fix goes a long way."
        ),
        MR: (
            "तुम्हाला {max_score} पैकी {score} गुण मिळाले. तुमची चुकीची उत्तरे एकाच टॉपिकमध्ये आहेत, "
            "{action_1_topic}, म्हणून तिथली एक नेमकी दुरुस्ती खूप फायद्याची ठरेल."
        ),
    },
    "student.headline.strong_one_weak": {
        EN: "Strong test: {score} out of {max_score}. {top_chapter} is the one chapter holding you back.",
        MR: "छान टेस्ट: {max_score} पैकी {score} गुण. फक्त {top_chapter} हा एकच चॅप्टर तुम्हाला मागे ठेवतो आहे.",
    },
    "student.headline.mixed": {
        EN: (
            "You scored {score} out of {max_score}: {correct} right, {wrong} wrong and {skipped} skipped. "
            "{top_chapter} is the place to start."
        ),
        MR: (
            "तुम्हाला {max_score} पैकी {score} गुण मिळाले: {correct} बरोबर, {wrong} चूक आणि {skipped} सोडलेले. "
            "सुरुवात {top_chapter} पासून करा."
        ),
    },
    "student.headline.plain": {
        EN: "You scored {score} out of {max_score}: {correct} right, {wrong} wrong and {skipped} skipped.",
        MR: "तुम्हाला {max_score} पैकी {score} गुण मिळाले: {correct} बरोबर, {wrong} चूक आणि {skipped} सोडलेले.",
    },
    # ----------------------------------------------------------------- student actions
    "student.action.guessing": {
        EN: (
            "Stop guessing when you are stuck. Answers that took only a few seconds cost you "
            "{marks_lost_fast_wrong} marks: {fast_wrong} of {fast_answers} were wrong. If a question does not "
            "click, leave it blank, because a blank loses nothing extra."
        ),
        MR: (
            "अडल्यावर अंदाजाने उत्तर देणे थांबवा. फक्त काही सेकंदांत दिलेल्या उत्तरांमुळे {marks_lost_fast_wrong} "
            "गुण गेले: {fast_answers} पैकी {fast_wrong} चुकली. प्रश्न सुचत नसेल तर तो सोडून द्या, कारण सोडलेल्या "
            "प्रश्नाचे जास्तीचे गुण कापले जात नाहीत."
        ),
    },
    "student.action.rushing": {
        EN: (
            "Pace the end of the paper. Your {rushing_last_label} got about {rushing_time_after_s} seconds each, "
            "against {rushing_time_before_s} before, and that cost {A_marks} marks. Check the clock halfway "
            "through so the end gets the same care."
        ),
        MR: (
            "पेपरचा शेवटही सावकाश सोडवा. शेवटच्या भागात ({rushing_last_label}) प्रत्येक प्रश्नाला सुमारे "
            "{rushing_time_after_s} सेकंद मिळाले, तर आधी {rushing_time_before_s} सेकंद; त्यामुळे {A_marks} गुण "
            "गेले. अर्ध्या वेळेला घड्याळ पाहा, म्हणजे शेवटच्या प्रश्नांनाही तितकाच वेळ मिळेल."
        ),
    },
    "student.action.skips": {
        EN: (
            "Have a go at {A_questions}, the ones you left blank. Write down what is given and the first "
            "equation you would use; that first step often unlocks the rest."
        ),
        MR: (
            "तुम्ही सोडून दिलेले {A_questions} सोडवण्याचा प्रयत्न करा. काय दिले आहे ते आणि तुम्ही वापराल ते "
            "पहिले समीकरण लिहा; ती पहिली पायरीच अनेकदा पुढचा मार्ग दाखवते."
        ),
    },
    "student.action.topic": {
        EN: (
            "Go back to {A_topic} in {A_chapter}. {A_questions} were on it and cost {A_marks} marks. Redo them "
            "without the solution, then try a few more on the same idea."
        ),
        MR: (
            "{A_chapter} मधील {A_topic} पुन्हा पाहा. {A_questions} त्यावर होते आणि त्यांत {A_marks} गुण गेले. "
            "ते सोल्युशन न पाहता पुन्हा सोडवा, मग त्याच संकल्पनेवरचे आणखी काही प्रश्न सोडवा."
        ),
    },
    "student.action.chapter": {
        EN: (
            "Revisit {A_chapter}, starting with {A_topic}. {A_questions} cost you {A_marks} marks, and this "
            "chapter is about {A_share_percent}% of the real paper."
        ),
        MR: (
            "{A_chapter} पुन्हा अभ्यासा, सुरुवात {A_topic} पासून करा. {A_questions} मध्ये {A_marks} गुण गेले, "
            "आणि हा चॅप्टर खऱ्या पेपरचा सुमारे {A_share_percent}% असतो."
        ),
    },
    "student.next.1": {
        EN: "Start on {next_1_chapter} next. It was not in this test and is about {next_1_share_percent}% of the real paper.",
        MR: "पुढे {next_1_chapter} सुरू करा. तो या टेस्टमध्ये नव्हता आणि खऱ्या पेपरचा सुमारे {next_1_share_percent}% असतो.",
    },
    "student.next.2": {
        EN: "After that, take on {next_2_chapter}: about {next_2_share_percent}% of the real paper, and not tested yet.",
        MR: "त्यानंतर {next_2_chapter} घ्या: खऱ्या पेपरचा सुमारे {next_2_share_percent}%, आणि अजून त्याची टेस्ट झालेली नाही.",
    },
    "student.next.3": {
        EN: "Then {next_3_chapter}, about {next_3_share_percent}% of the real paper, to round out your preparation.",
        MR: "मग {next_3_chapter}, खऱ्या पेपरचा सुमारे {next_3_share_percent}%, म्हणजे तुमची तयारी पूर्ण होईल.",
    },
    "student.keep_pace": {
        EN: "Keep your pace of about {mean_time_s} seconds a question. It gave you time to think each one through.",
        MR: "प्रत्येक प्रश्नाला सुमारे {mean_time_s} सेकंद हा तुमचा वेग कायम ठेवा. त्यामुळे प्रत्येक प्रश्नावर विचार करायला वेळ मिळाला.",
    },
    "student.review_wrong": {
        EN: "Go through {wrong_questions} again with the worked answers below, and say out loud why each one went wrong.",
        MR: "खालील सोडवलेल्या उत्तरांसोबत {wrong_questions} पुन्हा पाहा, आणि प्रत्येक उत्तर का चुकले ते मोठ्याने सांगा.",
    },
    # ----------------------------------------------------------------- class
    "class.headline.one": {
        EN: "{submissions_label} submitted so far, scoring {highest_score} out of {max_score}.",
        MR: "आतापर्यंत सबमिट: {submissions_label}, गुण {max_score} पैकी {highest_score}.",
    },
    "class.headline.all_right": {
        EN: "{submissions_label} submitted and every answer was right. Average {mean_score} out of {max_score}.",
        MR: "सबमिट: {submissions_label}, आणि प्रत्येक उत्तर बरोबर होते. सरासरी {max_score} पैकी {mean_score}.",
    },
    "class.headline.normal": {
        EN: "{submissions_label} submitted. Average {mean_score} out of {max_score}, from {lowest_score} to {highest_score}.",
        MR: "सबमिट: {submissions_label}. सरासरी {max_score} पैकी {mean_score}, किमान {lowest_score} ते कमाल {highest_score}.",
    },
    "class.headline.reteach_suffix": {
        EN: " {reteach_chapter} needs the most work.",
        MR: " {reteach_chapter} वर सर्वात जास्त काम करायला हवे.",
    },
    "class.headline.reteach_suffix_marks": {
        EN: " {reteach_chapter} cost the class the most marks.",
        MR: " {reteach_chapter} मध्ये वर्गाचे सर्वात जास्त गुण गेले.",
    },
    "class.action.reteach": {
        EN: (
            "Re-teach {reteach_chapter} first. The class got {reteach_accuracy_percent}% right there and lost "
            "{reteach_marks_lost} marks, and it is about {reteach_share_percent}% of the real paper."
        ),
        MR: (
            "आधी {reteach_chapter} पुन्हा शिकवा. वर्गाची तिथे फक्त {reteach_accuracy_percent}% उत्तरे बरोबर आली "
            "आणि {reteach_marks_lost} गुण गेले, आणि हा चॅप्टर खऱ्या पेपरचा सुमारे {reteach_share_percent}% असतो."
        ),
    },
    "class.action.guessers": {
        EN: (
            "Talk to {guessers} about guessing. Fast wrong answers cost {marks_lost_guessing} marks; remind "
            "them a blank loses nothing extra."
        ),
        MR: (
            "{guessers} यांच्याशी अंदाजाने उत्तरे देण्याबद्दल बोला. घाईत दिलेल्या चुकीच्या उत्तरांमुळे "
            "{marks_lost_guessing} गुण गेले; सोडलेल्या प्रश्नाचे जास्तीचे गुण कापले जात नाहीत, याची आठवण करून द्या."
        ),
    },
    "class.action.rushers": {
        EN: (
            "Talk to {rushers} about pacing. They slowed down and then rushed the end, which cost "
            "{marks_lost_rushing} marks."
        ),
        MR: (
            "{rushers} यांच्याशी वेळेच्या नियोजनाबद्दल बोला. त्यांनी सुरुवात सावकाश केली आणि शेवट घाईत केला, "
            "त्यामुळे {marks_lost_rushing} गुण गेले."
        ),
    },
    "class.action.hardest": {
        EN: (
            "Solve {hardest_question} on the board. {hardest_question_wrong} got it wrong, and it tests "
            "{hardest_question_topic}."
        ),
        MR: (
            "{hardest_question} फळ्यावर सोडवून दाखवा. तो चुकवणारे: {hardest_question_wrong}. हा प्रश्न "
            "{hardest_question_topic} वर आहे."
        ),
    },
    "class.next.1": {
        EN: "Plan {next_1_chapter} next: about {next_1_share_percent}% of the real paper and not tested yet.",
        MR: "पुढे {next_1_chapter} चे नियोजन करा: खऱ्या पेपरचा सुमारे {next_1_share_percent}%, आणि अजून त्याची टेस्ट झालेली नाही.",
    },
    "class.next.2": {
        EN: "Then {next_2_chapter}, about {next_2_share_percent}% of the real paper.",
        MR: "मग {next_2_chapter}, खऱ्या पेपरचा सुमारे {next_2_share_percent}%.",
    },
    "class.next.3": {
        EN: "Then {next_3_chapter}, about {next_3_share_percent}% of the real paper.",
        MR: "मग {next_3_chapter}, खऱ्या पेपरचा सुमारे {next_3_share_percent}%.",
    },
    # ----------------------------------------------------------------- insights (rank, style, per question)
    "insight.rank": {
        EN: "You ranked {rank_label} of {class_size} in this test.",
        MR: "या टेस्टमध्ये {class_size} पैकी तुमचा क्रमांक {rank_label} आहे.",
    },
    "insight.average": {
        EN: "Class average: {class_mean_score} out of {max_score}.",
        MR: "वर्गाची सरासरी: {max_score} पैकी {class_mean_score}.",
    },
    "insight.style.student": {
        EN: "Your {style_label} questions lost the most marks: {style_marks_lost} of the {marks_lost} you lost.",
        MR: "तुमचे सर्वाधिक गुण {style_label} प्रश्नांत गेले: गमावलेल्या {marks_lost} पैकी {style_marks_lost}.",
    },
    "insight.style.class": {
        EN: "The class lost the most marks on {style_label} questions: {style_marks_lost} of {marks_lost}.",
        MR: "वर्गाचे सर्वाधिक गुण {style_label} प्रश्नांत गेले: एकूण {marks_lost} पैकी {style_marks_lost}.",
    },
    "insight.question.right": {
        EN: "{right_percent}% of the class got this right.",
        MR: "वर्गातील {right_percent}% विद्यार्थ्यांनी हे बरोबर सोडवले.",
    },
    "insight.question.common": {
        EN: "Most wrong answers were {wrong_option}.",
        MR: "बहुतेक चुकीची उत्तरे {wrong_option} होती.",
    },
    "insight.question.shared": {
        EN: "Most chose {wrong_option}: a shared misunderstanding.",
        MR: "बहुतेकांनी {wrong_option} निवडले: ही सामायिक चुकीची समज आहे.",
    },
    # ----------------------------------------------------------------- labels inside facts
    "label.style.theory": {EN: "theory", MR: "सिद्धांताचे"},
    "label.style.calculation": {EN: "calculation", MR: "आकडेमोडीचे"},
    "label.style.numerical": {EN: "numerical", MR: "संख्यात्मक उत्तराचे"},
    "label.and": {EN: "and", MR: "आणि"},
    "label.question": {EN: "Question {n}", MR: "प्रश्न {n}"},
    "label.questions": {EN: "Questions {list}", MR: "प्रश्न {list}"},
    "label.last_question": {EN: "last question", MR: "शेवटचा प्रश्न"},
    "label.last_questions": {EN: "last {n} questions", MR: "शेवटचे {n} प्रश्न"},
    "label.student": {EN: "Student {n}", MR: "विद्यार्थी {n}"},
    "label.one_student": {EN: "{n} student", MR: "{n} विद्यार्थी"},
    "label.students": {EN: "{n} students", MR: "{n} विद्यार्थी"},
}


def template(key: str, lang: Language) -> str:
    """The template for a key in a language. KeyError on an unknown key (a bug)."""
    return TEMPLATES[key][lang]


def label(key: str, lang: Language, **parts: object) -> str:
    """A short label with its parts filled in, e.g. label("question", MR, n=3) -> "प्रश्न 3"."""
    return template(f"label.{key}", lang).format(**parts)


def join_words(items: Sequence[str], lang: Language = EN) -> str:
    """["a"] -> "a"; ["a", "b"] -> "a and b"; ["a", "b", "c"] -> "a, b and c" (or "आणि")."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {label('and', lang)} {items[-1]}"


def questions_label(positions: Sequence[int], lang: Language = EN) -> str:
    """[3] -> "Question 3"; [3, 5] -> "Questions 3 and 5" (Marathi: "प्रश्न 3 आणि 5")."""
    if len(positions) == 1:
        return label("question", lang, n=positions[0])
    return label("questions", lang, list=join_words([str(p) for p in positions], lang))


def students_label(n: int, lang: Language = EN) -> str:
    """1 -> "1 student"; 2 -> "2 students" (Marathi: "2 विद्यार्थी")."""
    return label("one_student" if n == 1 else "students", lang, n=n)


def last_questions_label(n: int, lang: Language = EN) -> str:
    """1 -> "last question"; 3 -> "last 3 questions"."""
    return label("last_question", lang) if n == 1 else label("last_questions", lang, n=n)
