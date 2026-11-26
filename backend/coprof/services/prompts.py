"""Prompt builders for hosted LLMs (the offline engine ignores the prose and reads the payload)."""
from __future__ import annotations

SYSTEM = (
    "You are Co-Professor, an expert teaching assistant for university professors. Ground every claim in the numbered "
    "course passages you are given and cite them ONLY by tag (e.g. \"S2\") in each item's `grounding` list. If the "
    "passages do not support an item, leave `grounding` empty - it will be shown as a model suggestion. Never invent "
    "citations, page numbers, books, papers or URLs. Output must be valid JSON matching the requested schema."
)


def plan(p: dict, ctx: str) -> str:
    return f"""Create a structured lecture plan.
Course objectives: {p.get('objectives') or 'n/a'}
Student level: {p.get('level') or 'unspecified'}
Lecture topic: {p['topic']}  | Duration: {p['duration_min']} minutes
Professor notes: {p.get('notes') or 'none'}
Earlier lectures: {', '.join(p.get('previous_topics', [])) or 'none'}

Segments (kinds: recap, concept, example, activity, check, summary) must be in teaching order. Give each a relative
`weight` (NOT minutes). List likely student misconceptions. If key information is missing, add questions to `clarifications`.

COURSE PASSAGES:
{ctx}"""


def support(p: dict, ctx: str) -> str:
    return f"""Suggest teaching support for the lecture "{p['topic']}" (level: {p.get('level') or 'unspecified'}):
industry/professional applications, classroom activities (format one of pair, group, demo, poll, debate,
think-pair-share, with minutes), interactive presentation techniques, and alternative explanations/analogies for the
hardest concepts.

COURSE PASSAGES:
{ctx}"""


def trail(p: dict, ctx: str) -> str:
    return f"""Build a learning trail for "{p['topic']}": 2-3 pre-class teaser questions, a short post-class summary with key
points, practice questions with model answers at mixed difficulty, connections to these other topics:
{', '.join(p.get('other_topics', [])) or 'none'}, and further reading drawn only from: {', '.join(p.get('external', [])) or 'none'}.

COURSE PASSAGES:
{ctx}"""


def assessment(p: dict, ctx: str) -> str:
    return f"""Write an assessment. Counts: {p['counts']}. Difficulty mix: {p['difficulty_mix']}. Topics: {', '.join(b['topic'] for b in p['topic_blocks'])}.
Each item needs: type (mcq/short/long), question, options (mcq: 4, answer is the letter A-D), model answer, explanation,
rubric (criterion+points, for short/long), keywords (key ideas a correct answer must contain), difficulty, Bloom level,
topic, marks and grounding tags. Distractors must be plausible and wrong.

COURSE PASSAGES:
{ctx}"""


def grade(p: dict) -> str:
    return f"""Grade the student's answer against the model answer and rubric. Be fair and specific; award partial credit.
Question: {p['item']['question']}
Model answer: {p['item'].get('answer')}
Rubric: {p['item'].get('rubric')}  | Key ideas: {p['item'].get('keywords')}  | Max marks: {p['item'].get('marks')}
Student answer: {p.get('answer')}
Return score, per-criterion marks, short feedback and `missing_concepts`."""


def insights(p: dict) -> str:
    return f"""Summarise class performance for the professor and suggest concrete teaching improvements. Use ONLY these statistics:
{p}"""


def chat(p: dict, ctx: str) -> str:
    return f"""You are the professor's chat assistant. Decide ONE action or answer a question.
Actions: none | generate_plan{{lecture_id}} | generate_support{{lecture_id}} | generate_trail{{lecture_id}} |
set_duration{{lecture_id,minutes}} | generate_assessment{{topics,mcq,short,long}} |
recalibrate{{missed_lecture_ids,blocked_dates,new_duration,apply}} | add_task{{title,due_date,kind}} | insights | show_timeline |
recommend_resources{{items:[{{type,title,identifier}}]}}.
If an instruction is ambiguous, set action=none and ask ONE question in `clarification`. For questions, answer from the passages and cite tags in `grounding`.
Today: {p['today']}. Course: {p['course']}. Lectures: {p['lectures']}. Focus lecture: {p.get('focus_lecture')}.
Recent conversation: {p.get('history')}
Professor says: {p['message']}

COURSE PASSAGES:
{ctx}"""
