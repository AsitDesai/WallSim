"""
Query the MiroFish report chat API from a questions .txt file.
Each non-empty line in the questions file is sent as a separate query.
Results are saved to answers/<same-name-as-questions-file>.md

Usage:
    python query_report.py questions               # reads queries/questions.txt
    python query_report.py ai_tech_questions       # reads queries/ai_tech_questions.txt
    python query_report.py queries/my_file.txt     # explicit path
    python query_report.py questions --simulation-id sim_xxxxxxxx
"""
import argparse
import json
import sys
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

API_URL = "http://localhost:5001/api/report/chat"
DEFAULT_SIMULATION_ID = "sim_fbeb6bf9e233"

QUERIES_DIR = Path(__file__).parent / "queries"
ANSWERS_DIR = Path(__file__).parent / "answers"


def resolve_questions_path(name: str) -> Path:
    p = Path(name)
    # If it's already an explicit path that exists, use it directly
    if p.exists():
        return p
    # Try adding .txt extension
    if not p.suffix:
        p = p.with_suffix(".txt")
    if p.exists():
        return p
    # Look inside queries/ directory
    candidate = QUERIES_DIR / p.name
    if candidate.exists():
        return candidate
    return p  # Let the caller handle the missing file error


def resolve_output_path(questions_path: Path, out_arg: str | None) -> Path:
    if out_arg:
        return Path(out_arg)
    ANSWERS_DIR.mkdir(parents=True, exist_ok=True)
    return ANSWERS_DIR / (questions_path.stem + ".md")


def ask(simulation_id: str, question: str, chat_history: list) -> str:
    payload = json.dumps({
        "simulation_id": simulation_id,
        "message": question,
        "chat_history": chat_history,
    }).encode("utf-8")

    req = urllib.request.Request(
        API_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if body.get("success"):
                return body["data"]["response"]
            return f"[API error] {body.get('error', 'unknown')}"
    except urllib.error.URLError as e:
        return f"[Request failed] {e}"


def main():
    parser = argparse.ArgumentParser(description="Batch query MiroFish report chat API")
    parser.add_argument("questions_file", help="Name or path of .txt file with one question per line (looks in queries/ by default)")
    parser.add_argument("--out", default=None, help="Output .md file (default: answers/<questions-file-stem>.md)")
    parser.add_argument("--simulation-id", default=DEFAULT_SIMULATION_ID)
    parser.add_argument("--no-english", action="store_true", default=False,
                        help="Do not prepend 'Please respond in English.' to questions")
    args = parser.parse_args()

    questions_path = resolve_questions_path(args.questions_file)
    if not questions_path.exists():
        print(f"Error: could not find '{args.questions_file}' (also tried {questions_path})")
        sys.exit(1)

    questions = [
        line.strip()
        for line in questions_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]

    if not questions:
        print("No questions found in file.")
        sys.exit(0)

    out_path = resolve_output_path(questions_path, args.out)

    print(f"Questions : {questions_path}  ({len(questions)} questions)")
    print(f"Output    : {out_path}")
    print(f"Simulation: {args.simulation_id}\n")

    lines = [
        f"# Deep Interaction Answers",
        f"",
        f"**Source:** `{questions_path.name}`  ",
        f"**Simulation:** `{args.simulation_id}`  ",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"",
        f"---",
        f"",
    ]

    chat_history = []

    for i, question in enumerate(questions, 1):
        display_q = question
        if not args.no_english:
            question = "Please respond in English. " + question

        print(f"[{i}/{len(questions)}] {display_q[:80]}...")

        answer = ask(args.simulation_id, question, chat_history)

        lines += [
            f"## Q{i}: {display_q}",
            f"",
            answer,
            f"",
            f"---",
            f"",
        ]

        chat_history.append({"role": "user", "content": question})
        chat_history.append({"role": "assistant", "content": answer})

        print(f"    done\n")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
