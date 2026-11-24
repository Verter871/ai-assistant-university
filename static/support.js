
(() => {
    "use strict";

    const style = document.createElement("style");

    style.textContent = `
        .support-launcher {
            position: fixed;
            right: 24px;
            bottom: 24px;
            z-index: 900;
            background: #7950b5;
            color: white;
            border: none;
            border-radius: 14px;
            padding: 15px 20px;
            font: 600 14px "Segoe UI", Arial, sans-serif;
            cursor: pointer;
            box-shadow: 0 12px 35px rgba(75, 37, 125, .25);
        }

        .support-launcher:hover {
            background: #6840a2;
        }

        .support-window {
            display: none;
            flex-direction: column;
            position: fixed;
            right: 24px;
            bottom: 90px;
            z-index: 901;
            width: min(390px, calc(100vw - 24px));
            height: min(550px, calc(100vh - 120px));
            background: #fff;
            border: 1px solid #e8e0f1;
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 22px 65px rgba(37, 21, 58, .19);
            font-family: "Segoe UI", Arial, sans-serif;
            color: #30263d;
        }

        .support-window.open {
            display: flex;
        }

        .support-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: #7950b5;
            color: white;
            padding: 17px 19px;
        }

        .support-header strong {
            display: block;
            font-size: 15px;
        }

        .support-header small {
            display: block;
            margin-top: 5px;
            opacity: .85;
            font-size: 11px;
        }

        .support-close {
            background: transparent;
            border: none;
            color: white;
            font-size: 24px;
            cursor: pointer;
        }

        .support-messages {
            flex: 1;
            overflow-y: auto;
            padding: 18px;
            background: #faf8fd;
            display: flex;
            flex-direction: column;
            gap: 11px;
        }

        .support-bubble {
            max-width: 85%;
            padding: 12px 14px;
            border-radius: 13px;
            font-size: 13px;
            line-height: 1.55;
            overflow-wrap: anywhere;
            white-space: pre-wrap;
        }

        .support-bubble.student {
            align-self: flex-end;
            background: #7950b5;
            color: white;
        }

        .support-bubble.admin {
            align-self: flex-start;
            background: white;
            border: 1px solid #e9e1f1;
        }

        .support-sender {
            font-size: 10px;
            font-weight: 700;
            opacity: .75;
            margin-bottom: 5px;
        }

        .support-empty {
            margin: auto;
            text-align: center;
            color: #84788f;
            font-size: 13px;
            line-height: 1.7;
            max-width: 270px;
        }

        .support-form {
            padding: 13px;
            display: flex;
            align-items: flex-end;
            gap: 9px;
            border-top: 1px solid #ede7f4;
        }

        .support-input {
            flex: 1;
            resize: none;
            min-height: 43px;
            max-height: 110px;
            border: 1px solid #e4dced;
            border-radius: 10px;
            outline: none;
            padding: 12px;
            font: 13px "Segoe UI", Arial, sans-serif;
        }

        .support-send {
            background: #7950b5;
            color: white;
            border: none;
            border-radius: 10px;
            padding: 13px 16px;
            cursor: pointer;
            font-size: 13px;
            font-weight: 600;
        }

        .support-send:disabled {
            opacity: .55;
            cursor: default;
        }

        .support-notice {
            padding: 10px 15px;
            font-size: 12px;
            line-height: 1.5;
            background: #f2ebfa;
            color: #65428b;
        }

        @media (max-width: 600px) {
            .support-launcher {
                right: 12px;
                bottom: 12px;
            }

            .support-window {
                right: 12px;
                bottom: 76px;
                width: calc(100vw - 24px);
                height: min(570px, calc(100vh - 95px));
            }
        }
    `;

    document.head.appendChild(style);

    const launcher = document.createElement("button");
    launcher.className = "support-launcher";
    launcher.type = "button";
    launcher.textContent = "Чат с сотрудником";

    const windowElement = document.createElement("section");
    windowElement.className = "support-window";

    windowElement.innerHTML = `
        <div class="support-header">
            <div>
                <strong>Сотрудник университета</strong>
                <small id="support-subtitle">
                    Прямая связь с администратором
                </small>
            </div>
            <button
                type="button"
                class="support-close"
                aria-label="Закрыть"
            >×</button>
        </div>

        <div class="support-notice" id="support-notice">
            Сообщения будут отправлены сотруднику.
        </div>

        <div
            class="support-messages"
            id="support-messages"
            aria-live="polite"
        ></div>

        <form class="support-form" id="support-form">
            <textarea
                id="support-input"
                class="support-input"
                maxlength="2000"
                rows="1"
                placeholder="Напишите сообщение..."
                required
            ></textarea>

            <button
                class="support-send"
                id="support-send"
                type="submit"
            >Отправить</button>
        </form>
    `;

    document.body.appendChild(launcher);
    document.body.appendChild(windowElement);

    const closeButton = windowElement.querySelector(".support-close");
    const messagesBox = windowElement.querySelector("#support-messages");
    const form = windowElement.querySelector("#support-form");
    const input = windowElement.querySelector("#support-input");
    const sendButton = windowElement.querySelector("#support-send");
    const subtitle = windowElement.querySelector("#support-subtitle");
    const notice = windowElement.querySelector("#support-notice");

    let currentThread = null;
    let lastSignature = "";
    let loading = false;
    let openedAutomatically = false;
    let requestInFlight = false;

    async function api(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            cache: "no-store",
            ...options,
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.error || "Не удалось выполнить запрос."
            );
        }

        return data;
    }

    function showInformation(message) {
        messagesBox.replaceChildren();

        const element = document.createElement("div");
        element.className = "support-empty";
        element.textContent = message;

        messagesBox.appendChild(element);
    }

    function renderMessages(messages) {
        const signature = JSON.stringify(messages);

        if (signature === lastSignature) {
            return;
        }

        lastSignature = signature;

        const nearBottom =
            messagesBox.scrollHeight -
            messagesBox.scrollTop -
            messagesBox.clientHeight < 90;

        messagesBox.replaceChildren();

        for (const item of messages) {
            const bubble = document.createElement("div");
            bubble.className =
                "support-bubble " + item.sender;

            const sender = document.createElement("div");
            sender.className = "support-sender";
            sender.textContent =
                item.sender === "admin"
                    ? "Сотрудник университета"
                    : "Вы";

            const text = document.createElement("div");
            text.textContent = item.message;

            bubble.appendChild(sender);
            bubble.appendChild(text);
            messagesBox.appendChild(bubble);
        }

        if (nearBottom || messages.length <= 2) {
            messagesBox.scrollTop = messagesBox.scrollHeight;
        }
    }

    async function refresh() {
        if (requestInFlight) {
            return;
        }

        requestInFlight = true;

        try {
            const data = await api("/api/support/state");

            currentThread = data.thread;

            if (!currentThread) {
                subtitle.textContent =
                    "Прямая связь с администратором";
                notice.textContent =
                    "Напишите сообщение, чтобы открыть обращение.";
                input.disabled = false;
                sendButton.disabled = false;
                lastSignature = "";
                showInformation(
                    "Напишите, с каким вопросом вам нужна помощь."
                );
                return;
            }

            const active = data.active;

            subtitle.textContent =
                "Обращение №" + currentThread.id;

            if (active) {
                notice.textContent =
                    currentThread.status === "pending"
                        ? "Обращение зарегистрировано. Ожидайте ответа сотрудника."
                        : "Сотрудник обрабатывает ваше обращение.";
            } else {
                notice.textContent =
                    "Обращение завершено. Чтобы создать новое, обновите страницу и отправьте сообщение.";
            }

            input.disabled = !active;
            sendButton.disabled = !active;

            renderMessages(data.messages || []);

            if (active && !openedAutomatically) {
                openedAutomatically = true;
                windowElement.classList.add("open");
            }
        } catch (error) {
            if (windowElement.classList.contains("open")) {
                notice.textContent = error.message;
            }
        } finally {
            requestInFlight = false;
        }
    }

    launcher.addEventListener("click", () => {
        windowElement.classList.toggle("open");

        if (windowElement.classList.contains("open")) {
            refresh();
            input.focus();
        }
    });

    closeButton.addEventListener("click", () => {
        windowElement.classList.remove("open");
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (loading) {
            return;
        }

        const message = input.value.trim();

        if (!message) {
            return;
        }

        loading = true;
        sendButton.disabled = true;

        try {
            const endpoint = currentThread
                ? "/api/support/message"
                : "/api/support/start";

            await api(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ message }),
            });

            input.value = "";
            lastSignature = "";
            await refresh();

        } catch (error) {
            notice.textContent = error.message;

        } finally {
            loading = false;

            if (!currentThread || ![
                "resolved",
                "rejected"
            ].includes(currentThread.status)) {
                sendButton.disabled = false;
            }
        }
    });

    showInformation("Напишите, с каким вопросом нужна помощь.");

    refresh();
    setInterval(refresh, 2000);
})();
