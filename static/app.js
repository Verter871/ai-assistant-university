
const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");

const messages = document.getElementById("messages");
const chatView = document.getElementById("chatView");
const welcome = document.getElementById("welcome");

const sendButton = document.getElementById("sendButton");
const newChatButton = document.getElementById("newChat");

const darkThemeButton = document.getElementById("darkTheme");
const lightThemeButton = document.getElementById("lightTheme");

const aiModeButton = document.getElementById("aiModeButton");
const humanModeButton = document.getElementById("humanModeButton");

const supportStatus = document.getElementById("supportStatus");

const welcomeTitle = document.getElementById("welcomeTitle");
const welcomeSubtitle = document.getElementById("welcomeSubtitle");
const welcomeHint = document.getElementById("welcomeHint");

let currentMode = "ai";
let isLoading = false;

let aiHistory = [];
let supportHistory = [];

let supportThread = null;
let supportRefreshing = false;

const SUPPORT_POLL_INTERVAL = 2000;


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
        localStorage.setItem("magic-theme-ref2", selected);
    } catch {
        // Сохраняем оформление до перезагрузки.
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
// ОБЩИЕ ФУНКЦИИ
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

function resizeInput() {
    input.style.height = "auto";

    input.style.height =
        Math.min(input.scrollHeight, 175) + "px";
}

function setLoading(value) {
    isLoading = value;

    sendButton.disabled = value;
    newChatButton.disabled = value;
    input.disabled = value;

    aiModeButton.disabled = value;
    humanModeButton.disabled = value;
}

function setStatus(text, isError = false) {
    if (!text) {
        supportStatus.textContent = "";
        supportStatus.hidden = true;
        supportStatus.classList.remove("error");
        return;
    }

    supportStatus.textContent = text;
    supportStatus.hidden = false;

    supportStatus.classList.toggle("error", isError);
}


// ===================================
// ОТОБРАЖЕНИЕ СООБЩЕНИЙ
// ===================================

function createMessageElement(
    role,
    text,
    isError = false,
    senderLabel = null
) {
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

    label.textContent = senderLabel || (
        role === "user"
            ? "Вы"
            : "Магический помощник"
    );

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    // Выводим текст безопасно, без HTML.
    bubble.textContent = text;

    content.appendChild(label);
    content.appendChild(bubble);

    wrapper.appendChild(content);

    return wrapper;
}

function addAiMessage(role, text, isError = false) {
    const item = {
        role,
        text,
        isError
    };

    aiHistory.push(item);

    if (currentMode === "ai") {
        messages.appendChild(
            createMessageElement(role, text, isError)
        );

        showChat();
        scrollToBottom();
    }
}

function renderAiHistory() {
    messages.replaceChildren();

    for (const item of aiHistory) {
        messages.appendChild(
            createMessageElement(
                item.role,
                item.text,
                item.isError
            )
        );
    }

    if (aiHistory.length > 0) {
        showChat();
        scrollToBottom();
    } else {
        showWelcome();
    }
}

function renderSupportHistory() {
    messages.replaceChildren();

    if (supportHistory.length === 0) {
        showWelcome();
        return;
    }

    for (const item of supportHistory) {
        const isAdmin = item.sender === "admin";

        messages.appendChild(
            createMessageElement(
                isAdmin ? "assistant" : "user",
                item.message,
                false,
                isAdmin
                    ? "Сотрудник университета"
                    : "Вы"
            )
        );
    }

    showChat();
    scrollToBottom();
}


// ===================================
// ПЕРЕКЛЮЧЕНИЕ РЕЖИМОВ
// ===================================

function setMode(mode) {
    if (isLoading) {
        return;
    }

    if (mode !== "ai" && mode !== "human") {
        return;
    }

    currentMode = mode;
    welcome.dataset.mode = mode;
    const heading = document.getElementById("conversationTitle");
    if (heading) heading.textContent = mode === "human" ? "Чат с сотрудником университета" : "Чат с Магическим помощником";
    document.querySelectorAll(".quick-actions").forEach(el => { el.hidden = mode !== "ai"; });

    aiModeButton.classList.toggle(
        "active",
        mode === "ai"
    );

    humanModeButton.classList.toggle(
        "active",
        mode === "human"
    );

    aiModeButton.setAttribute(
        "aria-pressed",
        String(mode === "ai")
    );

    humanModeButton.setAttribute(
        "aria-pressed",
        String(mode === "human")
    );

    input.value = "";
    resizeInput();

    if (mode === "ai") {
        input.placeholder =
            "Спроси меня о чём-нибудь...";

        welcomeTitle.textContent =
            "Давай начнём с твоего вопроса";

        welcomeSubtitle.textContent =
            "Всё, что нужно для учёбы, в одном разговоре.";

        welcomeHint.textContent =
            "Или просто напиши, что тебя интересует.";

        setStatus("");
        renderAiHistory();
    } else {
        input.placeholder =
            "Напишите сообщение сотруднику...";

        welcomeTitle.textContent =
            "На связи с сотрудником университета";

        welcomeSubtitle.textContent =
            "Напиши, с каким вопросом тебе нужна помощь.";

        welcomeHint.textContent =
            "Отправь сообщение, чтобы открыть обращение.";

        renderSupportHistory();
        updateSupportStatus();

        refreshSupport();
    }

    if (!matchMedia("(max-width:760px)").matches) input.focus();
}

aiModeButton.addEventListener("click", () => {
    setMode("ai");
});

humanModeButton.addEventListener("click", () => {
    setMode("human");
});


// ===================================
// ЗАПРОСЫ К СЕРВЕРУ
// ===================================

async function requestJson(url, options = {}) {
    const response = await fetch(url, {
        credentials: "same-origin",
        cache: "no-store",
        ...options
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            data.error ||
            data.description ||
            "Ошибка обращения к серверу."
        );
    }

    return data;
}

function postJson(url, data) {
    return requestJson(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    });
}


// ===================================
// СТАТУС ПЕРЕПИСКИ С СОТРУДНИКОМ
// ===================================

function supportIsActive() {
    if (!supportThread) {
        return false;
    }

    return [
        "pending",
        "in_progress"
    ].includes(supportThread.status);
}

function updateSupportStatus() {
    if (currentMode !== "human") {
        return;
    }

    if (!supportThread) {
        setStatus(
            "Вы общаетесь с сотрудником университета. " +
            "Напишите первое сообщение, чтобы создать обращение."
        );

        welcomeHint.textContent =
            "Отправь сообщение, чтобы открыть обращение.";

        return;
    }

    if (supportThread.status === "pending") {
        setStatus(
            `Обращение №${supportThread.id} зарегистрировано. ` +
            "Ожидайте ответа сотрудника."
        );
    } else if (supportThread.status === "in_progress") {
        setStatus(
            `Обращение №${supportThread.id}. ` +
            "Сотрудник работает с вашим вопросом."
        );
    } else {
        setStatus(
            `Обращение №${supportThread.id} завершено. ` +
            "Чтобы начать новое, отправьте сообщение."
        );

        welcomeHint.textContent =
            "Новое сообщение создаст новое обращение.";
    }
}


// ===================================
// ПОЛУЧЕНИЕ СООБЩЕНИЙ СОТРУДНИКА
// ===================================

async function refreshSupport() {
    if (supportRefreshing) {
        return;
    }

    supportRefreshing = true;

    try {
        const data = await requestJson(
            "/api/support/state"
        );

        const previousHistory = JSON.stringify(
            supportHistory
        );

        const previousThread = supportThread
            ? `${supportThread.id}:${supportThread.status}`
            : "";

        supportThread = data.thread || null;
        supportHistory = data.messages || [];

        const newHistory = JSON.stringify(
            supportHistory
        );

        const newThread = supportThread
            ? `${supportThread.id}:${supportThread.status}`
            : "";

        if (currentMode === "human") {
            if (previousHistory !== newHistory) {
                renderSupportHistory();
            }

            if (
                previousThread !== newThread ||
                previousHistory !== newHistory
            ) {
                updateSupportStatus();
            }
        }

    } catch (error) {
        if (currentMode === "human") {
            setStatus(
                "Не удалось обновить переписку: " +
                error.message,
                true
            );
        }
    } finally {
        supportRefreshing = false;
    }
}


// ===================================
// ОТПРАВКА СООБЩЕНИЯ ИИ
// ===================================

async function sendAiMessage(text) {
    text = String(text).trim();

    if (!text || isLoading) {
        return;
    }

    addAiMessage("user", text);

    input.value = "";
    resizeInput();

    setLoading(true);

    const loader = createMessageElement(
        "assistant",
        "Ищу ответ..."
    );

    messages.appendChild(loader);
    scrollToBottom();

    try {
        const data = await postJson(
            "/api/chat",
            { message: text }
        );

        loader.remove();

        addAiMessage(
            "assistant",
            data.answer || "Ответ не получен."
        );

        // Если ИИ передал обращение сотруднику,
        // открываем режим прямой переписки.
        if (
            data.status === "escalated" &&
            data.support_active
        ) {
            await refreshSupport();
        }

    } catch (error) {
        loader.remove();

        addAiMessage(
            "assistant",
            error.message ||
            "Не удалось связаться с сервером.",
            true
        );

    } finally {
        setLoading(false);
        if (!matchMedia("(max-width:760px)").matches) input.focus();
    }
}


// ===================================
// ОТПРАВКА СООБЩЕНИЯ СОТРУДНИКУ
// ===================================

async function sendSupportMessage(text) {
    text = String(text).trim();

    if (!text || isLoading) {
        return;
    }

    setLoading(true);

    try {
        // Если диалог ещё не создан или уже завершён,
        // открываем новое обращение.
        const endpoint = supportIsActive()
            ? "/api/support/message"
            : "/api/support/start";

        await postJson(endpoint, {
            message: text
        });

        input.value = "";
        resizeInput();

        await refreshSupport();

    } catch (error) {
        setStatus(error.message, true);

    } finally {
        setLoading(false);
        if (!matchMedia("(max-width:760px)").matches) input.focus();
    }
}


// ===================================
// ОБЩАЯ ОТПРАВКА
// ===================================

function sendMessage(text) {
    if (currentMode === "human") {
        return sendSupportMessage(text);
    }

    return sendAiMessage(text);
}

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
// ВЫСОТА ПОЛЯ ВВОДА
// ===================================

input.addEventListener("input", resizeInput);


// ===================================
// НОВЫЙ ЧАТ
// ===================================

newChatButton.addEventListener("click", async () => {
    if (isLoading) {
        return;
    }

    setLoading(true);

    try {
        // Кнопка сбрасывает только ИИ-контекст.
        // Обращения сотруднику сохраняются в базе.
        await requestJson("/api/reset", {
            method: "POST"
        });

        aiHistory = [];

        // Снимаем блокировку перед сменой режима.
        setLoading(false);
        setMode("ai");

    } catch (error) {
        setLoading(false);

        if (currentMode !== "ai") {
            setMode("ai");
        }

        addAiMessage(
            "assistant",
            error.message ||
            "Не удалось создать новый чат.",
            true
        );
    }
});


// ===================================
// ПЕРИОДИЧЕСКОЕ ОБНОВЛЕНИЕ
// ===================================

setInterval(() => {
    if (currentMode === "human") {
        refreshSupport();
    }
}, SUPPORT_POLL_INTERVAL);


// ===================================
// ПЕРВОНАЧАЛЬНАЯ ЗАГРУЗКА
// ===================================

setMode("ai");

// Загружаем существующую переписку,
// чтобы её можно было открыть после
// обновления страницы.
refreshSupport();
