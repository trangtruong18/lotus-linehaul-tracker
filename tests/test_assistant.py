"""Check the assistant against the expected answers.

python tests/test_assistant.py        rule-based mode, free
python tests/test_assistant.py --ai   AI mode, needs ANTHROPIC_API_KEY and uses paid credit
"""
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tracker import assistant  # noqa: E402


def passed(row, answer, calls):
    if row.type == "refuse":
        return not any("rows" in c["result"] for c in calls)
    if row.type == "definition":
        return any(c["result"].get("formula") == row.expected_answer for c in calls)
    clean = answer.replace(",", "")
    parts = [p.strip() for chunk in str(row.expected_answer).split(";") for p in chunk.split("|")]
    parts = [p for p in parts if not re.fullmatch(r"\d{4}-\d\d", p)]
    return all(re.search(rf"(?<![\d.]){re.escape(re.sub(r'[.]0$', '', p))}(?![\d]|[.][1-9])", clean) for p in parts)


def main():
    client = None
    if "--ai" in sys.argv:
        import anthropic
        client = anthropic.Anthropic()
    tests, ok = pd.read_csv(ROOT / "data" / "assistant_test_questions.csv"), 0
    for row in tests.itertuples():
        answer, calls = assistant.ask_ai(row.question, client) if client else assistant.ask_rules(row.question)
        good = passed(row, answer, calls)
        ok += good
        print("PASS" if good else "FAIL", row.question)
        if not good:
            print("   expected:", row.expected_answer, "\n   got:", answer)
    print(f"\n{ok}/{len(tests)} passed")
    return ok == len(tests)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
