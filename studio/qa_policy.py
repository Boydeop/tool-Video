"""One publication policy: KRDict is the final authority for all four headwords."""
QA_VERSION=6


def certified(quiz,report):
    if (not isinstance(report,dict) or not isinstance(report.get('version'),int) or report['version']<QA_VERSION
        or report.get('outcome')!='verified' or report.get('mode')!='strict'
        or report.get('final_validator')!='KRDict'):
        return False
    evidence=report.get('dictionary',{})
    if not isinstance(evidence,dict):return False
    for word in (quiz.correct,quiz.wrong1,quiz.wrong2,quiz.wrong3):
        entry=evidence.get(word,{})
        if not isinstance(entry,dict):return False
        translations=entry.get('translations');codes=entry.get('headword_codes')
        if not (entry.get('exact') is True and isinstance(translations,list) and
                any(isinstance(v,str) and v.strip() for v in translations) and isinstance(codes,list) and
                any(isinstance(v,str) and v.strip() for v in codes)):return False
        if not isinstance(entry.get('match_to_displayed_meaning'),(int,float)) or entry['match_to_displayed_meaning']<.6:
            return False
    correct=evidence[quiz.correct].get('match_to_clue')
    wrong=[evidence[word].get('match_to_clue') for word in (quiz.wrong1,quiz.wrong2,quiz.wrong3)]
    return (isinstance(correct,(int,float)) and correct>=.6 and
            all(isinstance(score,(int,float)) and score<.7 for score in wrong))
