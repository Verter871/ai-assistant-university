
const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");
const messages = document.getElementById("messages");
const chatArea = document.getElementById("chatArea");
const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChat");
const suggestions = document.querySelectorAll(".suggestion");

let isLoading = false;

function scrollToBottom() {
    chatArea.scrollTop = chatArea.scrollHeight;
}

function hideWelcome() {
    const welcome = document.getElementById("welcome");

    if (welcome) {
        welcome.remove();
    }
}

function createMessage(role, text, isError = false) {
    hideWelcome();

    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;

    if (isError) {
        wrapper.classList.add("error");
    }

    if (role === "assistant") {
        const avatar = document.createElement("div");
        avatar.className = "message-avatar";
        avatar.textContent = "A";
        wrapper.appendChild(avatar);
    }

    const content = document.createElement("div");
    content.className = "message-content";

    const label = document.createElement("div");
    label.className = "message-label";
    label.textContent = role === "user"
        ? "Вы"
        : "AI Assistant";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    // textContent не интерпретирует HTML из ответа.
    bubble.textContent = text;

    content.appendChild(label);
    content.appendChild(bubble);
    wrapper.appendChild(content);
    messages.appendChild(wrapper);

    scrollToBottom();

    return wrapper;
}

function setLoading(loading) {
    isLoading = loading;
    sendButton.disabled = loading;
    input.disabled = loading;
    newChatButton.disabled = loading;

    suggestions.forEach(button => {
        button.disabled = loading;
    });
}

async function sendMessage(text) {
    text = text.trim();

    if (!text || isLoading) {
        return;
    }

    createMessage("user", text);
    input.value = "";
    input.style.height = "auto";

    setLoading(true);

    const loadingMessage = createMessage(
        "assistant",
        "Обрабатываю запрос..."
    );

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: text
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.error || "Ошибка обработки запроса."
            );
        }

        loadingMessage.remove();

        createMessage(
            "assistant",
            data.answer || "Ответ не получен."
        );

    } catch (error) {
        loadingMessage.remove();

        createMessage(
            "assistant",
            error.message || "Ошибка соединения с сервером.",
            true
        );

    } finally {
        setLoading(false);
        input.focus();
    }
}

form.addEventListener("submit", event => {
    event.preventDefault();

    sendMessage(input.value);
});

input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();

        if (!event.isComposing) {
            sendMessage(input.value);
        }
    }
});

input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = (
        Math.min(input.scrollHeight, 150) + "px"
    );
});

suggestions.forEach(button => {
    button.addEventListener("click", () => {
        sendMessage(button.dataset.question);
    });
});

newChatButton.addEventListener("click", async () => {
    if (isLoading) {
        return;
    }

    setLoading(true);

    try {
        const response = await fetch("/api/reset", {
            method: "POST"
        });

        if (!response.ok) {
            throw new Error("Не удалось очистить диалог.");
        }

        // Убираем старые сообщения с экрана.
        messages.replaceChildren();

        const welcome = document.createElement("div");
        welcome.className = "welcome";

        const icon = document.createElement("div");
        icon.className = "welcome-icon";
        icon.textContent = "A";

        const heading = document.createElement("h1");
        heading.textContent = "Новый диалог";

        const description = document.createElement("p");
        description.textContent =
            "Контекст предыдущего диалога очищен. " +
            "Можешь задать новый вопрос.";

        welcome.appendChild(icon);
        welcome.appendChild(heading);
        welcome.appendChild(description);

        messages.appendChild(welcome);

        input.value = "";
        input.style.height = "auto";
        scrollToBottom();

    } catch (error) {
        createMessage(
            "assistant",
            error.message,
            true
        );

    } finally {
        setLoading(false);
        input.focus();
    }
});
