
from datetime import date

from agent import Agent


def main():
    print("=" * 50)
    print("AI ASSISTANT | Университет магии")
    print("=" * 50)

    print(
        "Текущая дата:",
        date.today().strftime("%d.%m.%Y")
    )

    print("Расписание: первая учебная неделя.")
    print("Команды: /report, /cancel, /exit")

    agent = Agent()

    while True:
        try:
            message = input("\nВы: ").strip()

            if not message:
                continue

            if message.casefold() in ("/exit", "/quit"):
                print("Агент: Работа завершена.")
                break

            # В локальной консоли доступен
            # административный отчёт.
            if message.casefold() == "/report":
                try:
                    print("\n" + agent.report())
                except Exception:
                    print(
                        "Агент: Не удалось сформировать отчёт."
                    )
                continue

            answer = agent.handle(message)

            print("\nАгент:")
            print(answer)

        except (KeyboardInterrupt, EOFError):
            print("\nАгент: Работа завершена.")
            break


if __name__ == "__main__":
    main()
