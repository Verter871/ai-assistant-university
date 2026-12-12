
const form = document.getElementById("chatForm");
const input = document.getElementById("messageInput");

const messages = document.getElementById("messages");
const chatView = document.getElementById("chatView");
const sendButton = document.getElementById("sendButton");
const aiModeButton = document.getElementById("aiModeButton");
const humanModeButton = document.getElementById("humanModeButton");

const supportStatus = document.getElementById("supportStatus");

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




// ===================================
// ОБЩИЕ ФУНКЦИИ
// ===================================

function showChat() {
    chatView.hidden = false;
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
        avatar.setAttribute("aria-hidden", "true");
        const symbol = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        symbol.setAttribute("viewBox", "0 0 24 24");
        symbol.classList.add("assistant-symbol");
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.setAttribute("d", "m12 2 2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6Z");
        symbol.appendChild(path);
        avatar.appendChild(symbol);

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
        showChat();
    }
}

function renderSupportHistory() {
    messages.replaceChildren();

    if (supportHistory.length === 0) {
        showChat();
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
    if (isLoading || (mode !== "ai" && mode !== "human")) return;
    currentMode = mode;
    const ai = mode === "ai";
    aiModeButton.classList.toggle("active", ai);
    humanModeButton.classList.toggle("active", !ai);
    aiModeButton.setAttribute("aria-pressed", String(ai));
    humanModeButton.setAttribute("aria-pressed", String(!ai));
    document.getElementById("conversationTitle").textContent = ai
        ? "Чат с Магическим помощником"
        : "Чат с сотрудником университета";
    input.value = "";
    resizeInput();
    input.placeholder = ai
        ? "Спроси меня о чём-нибудь..."
        : "Напишите сообщение сотруднику...";
    if (ai) {
        setStatus("");
        renderAiHistory();
    } else {
        renderSupportHistory();
        updateSupportStatus();
        refreshSupport();
    }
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
