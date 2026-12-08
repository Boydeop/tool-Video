"""Synthetic QA evidence for tests of media/storage, never live certification."""
def report_for(quiz,**extra):
    return {'version':6,'final_validator':'KRDict','mode':'strict','outcome':'verified','tier':'dictionary_final',
        'dictionary':{word:{'exact':True,'match_to_displayed_meaning':1,'match_to_clue':1 if word==quiz.correct else 0,'translations':[quiz.answer_details(word)['meaning'] or 'fixture'],
                            'headword_codes':['fixture-'+word]}
                      for word in (quiz.correct,quiz.wrong1,quiz.wrong2,quiz.wrong3)},
        'reviewer':{'available':True,'selected':quiz.correct,'ambiguous':False,
                    'conflicting_choices':[],'topic_fit':True},**extra}


def grant_qa(store,ids,**extra):
    for qid,quiz in zip(ids,store.get_questions(ids)):
        store.set_question_qa(qid,'verified',report_for(quiz,**extra),expected=quiz)


def ui_source():
    """Combine production UI files for source-level JavaScript assertions."""
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/"studio"
    html=(root/"ui.html").read_text(encoding="utf-8")
    return html.replace('<link rel="stylesheet" href="/assets/ui.css">',
                        '<style>'+(root/"ui.css").read_text(encoding="utf-8")+'</style>').replace(
                        '<script src="/assets/ui.js" defer></script>',
                        '<script>'+(root/"ui.js").read_text(encoding="utf-8")+'</script>')
