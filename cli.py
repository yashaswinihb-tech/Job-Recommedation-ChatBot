"""Terminal CLI interface for the Job Recommendation Chatbot."""

from __future__ import annotations

from chatbot.engine import ChatbotEngine


def main() -> None:
    engine = ChatbotEngine(db_path=":memory:")
    session_id = "cli-session"

    print("=" * 64)
    print("  Job Recommendation Chatbot (CLI)")
    print("  Type your skills, experience, work mode, or 'help' / 'quit'")
    print("=" * 64)

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"quit", "exit", "q"}:
            print("Goodbye!")
            break

        resp = engine.chat(session_id, user_input)
        print(f"\nBot: {resp.reply}")

        if resp.recommendations:
            print("\nTop Matches:")
            for idx, rec in enumerate(resp.recommendations, start=1):
                job = rec.job
                print(
                    f"  {idx}. [{rec.match_score}%] {job.title} @ {job.company} "
                    f"({job.work_mode} | {job.location} | ${job.salary_min // 1000}k-${job.salary_max // 1000}k)"
                )
                if rec.matched_skills:
                    print(f"     Matched: {', '.join(rec.matched_skills)}")
                if rec.missing_skills:
                    print(f"     Missing: {', '.join(rec.missing_skills)}")


if __name__ == "__main__":
    main()
