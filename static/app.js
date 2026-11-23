
const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");

const messages = document.getElementById("messages");
const chatView = document.getElementById("chatView");
const welcome = document.getElementById("welcome");

const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChat");

const darkThemeButton = document.getElementById("darkTheme");
const lightThemeButton = document.getElementById("lightTheme");

let isLoading = false;


// ===================================
// ТЕМЫ ОФОРМЛЕНИЯ
// ===================================

function applyTheme(theme) {
    const selected = theme === "light"
        ? "light"
        : "dark";

    document.documentElement.dataset.theme = selected;

    darkThemeButton.setAttribute(
        "aria-pressed",
        String(selected === "dark")
    );

    lightThemeButton.setAttribute(
        "aria-pressed",
        String(selected === "light")
    );

    try {
        localStorage.setItem("magic-theme", selected);
    } catch {
        // Тема продолжит работать до перезагрузки.
    }
}

darkThemeButton.addEventListener("click", () => {
    applyTheme("dark");
});

lightThemeButton.addEventListener("click", () => {
    applyTheme("light");
});

applyTheme(document.documentElement.dataset.theme);


// ===================================
// ЭКРАНЫ
// ===================================

function showChat() {
    welcome.hidden = true;
    chatView.hidden = false;
}

function showWelcome() {
    chatView.hidden = true;
    welcome.hidden = false;
}

function scrollToBottom() {
    chatView.scrollTop = chatView.scrollHeight;
}


// ===================================
// ОТОБРАЖЕНИЕ СООБЩЕНИЙ
// ===================================

function createMessage(role, text, isError = false) {
    showChat();

    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;

    if (isError) {
        wrapper.classList.add("error");
    }

    if (role === "assistant") {
        const avatar = document.createElement("div");
        avatar.className = "message-avatar";
        avatar.textContent = "M";

        wrapper.appendChild(avatar);
    }

    const content = document.createElement("div");
    content.className = "message-content";

    const label = document.createElement("div");
    label.className = "message-label";

    label.textContent = role === "user"
        ? "Вы"
        : "Магический помощник";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    // Безопасный вывод текста без интерпретации HTML.
    bubble.textContent = text;

    content.appendChild(label);
    content.appendChild(bubble);

    wrapper.appendChild(content);
    messages.appendChild(wrapper);

    scrollToBottom();

    return wrapper;
}


// ===================================
// СОСТОЯНИЕ ЗАГРУЗКИ
// ===================================

function setLoading(value) {
    isLoading = value;

    sendButton.disabled = value;
    newChatButton.disabled = value;
    input.disabled = value;
}


// ===================================
// ОТПРАВКА ВОПРОСА
// ===================================

async function sendMessage(text) {
    text = String(text).trim();

    if (!text || isLoading) {
        return;
    }

    createMessage("user", text);

    input.value = "";
    input.style.height = "auto";

    setLoading(true);

    const loader = createMessage(
        "assistant",
        "Ищу ответ..."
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

        loader.remove();

        if (!response.ok) {
            createMessage(
                "assistant",
                data.error || "Ошибка обработки запроса.",
                true
            );

            return;
        }

        createMessage(
            "assistant",
            data.answer || "Ответ не получен."
        );

    } catch (error) {
        loader.remove();

        createMessage(
            "assistant",
            "Не удалось связаться с сервером. " +
            "Проверь, запущен ли web_app.py.",
            true
        );

    } finally {
        setLoading(false);
        input.focus();
    }
}


// ===================================
// ОТПРАВКА ФОРМЫ
// ===================================

form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(input.value);
});


// ===================================
// КЛАВИАТУРА
// ===================================

input.addEventListener("keydown", (event) => {
    if (
        event.key === "Enter" &&
        !event.shiftKey &&
        !event.isComposing
    ) {
        event.preventDefault();
        sendMessage(input.value);
    }
});


// ===================================
// АВТОМАТИЧЕСКАЯ ВЫСОТА ПОЛЯ
// ===================================

input.addEventListener("input", () => {
    input.style.height = "auto";

    input.style.height =
        Math.min(input.scrollHeight, 175) + "px";
});


// ===================================
// НОВЫЙ ДИАЛОГ
// ===================================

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
            throw new Error(
                "Не удалось сбросить контекст диалога."
            );
        }

        messages.replaceChildren();

        input.value = "";
        input.style.height = "auto";

        showWelcome();

    } catch (error) {
        createMessage(
            "assistant",
            error.message || "Ошибка создания диалога.",
            true
        );

    } finally {
        setLoading(false);
        input.focus();
    }
});
