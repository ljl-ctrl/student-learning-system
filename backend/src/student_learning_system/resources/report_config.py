from student_learning_system.core.prompt_loader import load_prompt_json, load_prompt_text

SCORE_RULES = load_prompt_json("diagnosis/score_rules.json")
_PROMPT_PATHS = {"diagnosis": "diagnosis/diagnosis_prompt.txt", "paper": "exam_analyzer/paper_prompt.txt"}


def load_prompt(name):
    return load_prompt_text(_PROMPT_PATHS[name]).strip()
