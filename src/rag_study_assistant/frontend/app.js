"use strict";

const $ = selector => document.querySelector(selector);
const workspace = $(".workspace");
const chat = $("#chat-container");
const messages = $("#messages");
const welcome = $("#welcome");
const input = $("#message-input");
const form = $("#chat-form");
const regenerate = $(".regenerate");
const mobile = matchMedia("(max-width: 800px)");
let conversationId = null;
let isSending = false;
let lastQuestion = "";
let lastAnswerId = null;
let loadingChat = false;
let historyVersion = 0;
const savedChats = $("#saved-chats");

const authEvents = typeof BroadcastChannel === "function" ? new BroadcastChannel("auth") : null;
function leaveChat() {
    historyVersion++;
    savedChats.replaceChildren();
    messages.replaceChildren();
    input.value = "";
    location.replace("/");
}
if (authEvents) authEvents.onmessage = leaveChat;
window.addEventListener("pageshow", event => {
    if (event.persisted) leaveChat();
});
$("#sign-out").onclick = async () => {
    if (!confirm("Sign out of Study Assistant?")) return;
    try {
        const response = await fetch("/auth/logout", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: "{}"
        });
        if (response.status !== 204 && response.status !== 401) throw new Error();
        authEvents?.postMessage("signed-out");
        leaveChat();
    } catch {
        notify("Sign-out failed. Check your connection and try again.");
    }
};

function createElement(tag, className, text = "") {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
}

function formatPages(source) {
    const start = source.page_start;
    const end = source.page_end;

    if (start == null) return "Unknown";

    if (end == null || end === start) {
        return String(start);
    }

    return `${start}-${end}`;
}

function renderSources(sources) {
    if (!Array.isArray(sources) || sources.length === 0) {
        return null;
    }

    const details = document.createElement("details");
    details.className = "sources";

    const summary = createElement(
        "summary",
        "",
        `${sources.length} course source${sources.length === 1 ? "" : "s"}`
    );

    details.appendChild(summary);

    for (const source of sources) {
        const card = document.createElement("div");
        card.className = "source-card";

        const title = createElement(
            "div",
            "source-title",
            `${source.id} · ${source.lecture || source.source_file || "Course source"}`
        );

        card.appendChild(title);

        const fields = [
            ["Course", source.course],
            ["Section", source.section],
            ["Document", source.source_file],
            ["Pages", formatPages(source)]
        ];

        for (const [label, value] of fields) {
            if (!value) continue;

            const detail = createElement(
                "div",
                "source-detail",
                `${label}: ${value}`
            );

            card.appendChild(detail);
        }

        details.appendChild(card);
    }

    return details;
}

let noticeTimer;
function notify(text) {
    const note = $(".notice");
    note.textContent = text;
    note.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { note.hidden = true; }, 2800);
}

async function copy(text) {
    try {
        await navigator.clipboard.writeText(text);
        notify("Copied");
    } catch {
        notify("Clipboard unavailable. Select the text to copy it.");
    }
}

const actionTemplate = $("#answer-actions").content;
messages.addEventListener("click", event => {
    const button = event.target.closest(".actions button");
    if (!button) return;
    const actions = button.parentElement;
    if (button.classList.contains("copy-answer")) {
        copy(actions.closest(".turn").querySelector(".answer-text").textContent);
        return;
    }
    const pressed = button.getAttribute("aria-pressed") !== "true";
    actions.querySelectorAll("[aria-pressed]").forEach(el => {
        el.setAttribute("aria-pressed", String(el === button && pressed));
    });
});

function resizeInput() {
    input.style.height = "auto";
    input.style.height = input.scrollHeight + "px";
}
function prepare(text) {
    input.value = text;
    resizeInput();
    input.focus();
}
function scrollToBottom() {
    chat.scrollTop = chat.scrollHeight;
}

function renderAnswer(turn, text, citations) {
    const answer = createElement("article", "response");
    answer.append(createElement("div", "answer-text", text));
    const sources = renderSources(citations);
    if (sources) answer.append(sources);
    turn.replaceChildren(answer, actionTemplate.cloneNode(true));
}

async function send(question, retry = false) {
    if (isSending || loadingChat || !question) return;
    isSending = true;
    lastQuestion = question;
    welcome.hidden = true;
    const previous = retry ? messages.lastElementChild : null;
    if (previous) {
        previous.remove();
    } else {
        lastAnswerId = null;
        messages.append(createElement("div", "question", question));
        prepare("");
    }
    const turn = createElement("div", "turn", "");
    const answer = createElement("article", "response pending", "Je consulte vos supports de cours...");
    turn.append(answer);
    messages.append(turn);
    regenerate.hidden = true;
    input.disabled = $("#send-button").disabled = true;
    scrollToBottom();

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                message: question, conversation_id: conversationId,
                regenerate_message_id: retry ? lastAnswerId : null
            })
        });
        if (response.status === 401) return leaveChat();
        if (response.status === 404 || response.status === 409) {
            refreshHistory();
            throw new Error("Chat changed or expired. Reopen it or start a new chat.");
        }
        if (!response.ok) throw new Error("The assistant could not process your request.");
        const data = await response.json();
        if (!data.conversation_id || typeof data.answer !== "string") {
            throw new Error("The server returned an invalid response.");
        }
        conversationId = data.conversation_id;
        lastAnswerId = data.message_id ?? null;
        renderAnswer(turn, data.answer, data.sources);
        if (lastAnswerId) refreshHistory();
    } catch (error) {
        if (previous && lastAnswerId) {
            turn.replaceWith(previous);
            notify(error.message);
        } else {
            answer.textContent = error.message;
            answer.classList.add("error");
        }
    } finally {
        isSending = false;
        answer.classList.remove("pending");
        input.disabled = $("#send-button").disabled = false;
        regenerate.hidden = false;
        scrollToBottom();
        input.focus();
    }
}

form.onsubmit = event => {
    event.preventDefault();
    send(input.value.trim());
};
input.oninput = resizeInput;
input.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        form.requestSubmit();
    }
};
regenerate.onclick = () => send(lastQuestion, true);

const brand = $(".brand-info");
const brandName = $(".brand-name");
const brandHelp = $("#brand-help");
brand.onpointerenter = event => {
    if (event.pointerType === "mouse") brandHelp.hidden = false;
};
brand.onpointerleave = event => {
    if (event.pointerType === "mouse") brandHelp.hidden = true;
};
brandName.onfocus = () => {
    if (brandName.matches(":focus-visible")) brandHelp.hidden = false;
};
brandName.onblur = () => { brandHelp.hidden = true; };
brandName.onclick = event => {
    brandHelp.hidden = event.pointerType === "touch" && !brandHelp.hidden;
};
document.addEventListener("pointerdown", event => {
    if (!brand.contains(event.target)) brandHelp.hidden = true;
});

function setRail(open) {
    brandHelp.hidden = true;
    workspace.classList.toggle("collapsed", !mobile.matches && !open);
    workspace.classList.toggle("drawer", mobile.matches && open);
    $(".scrim").hidden = !(mobile.matches && open);
    document.querySelectorAll(".toggle-rail").forEach(el => {
        el.setAttribute("aria-expanded", String(open));
    });
}
mobile.addEventListener("change", () => setRail(!mobile.matches));
setRail(!mobile.matches);
$(".open-rail").onclick = () => setRail(true);
$(".brand .toggle-rail").onclick = $(".scrim").onclick = () => setRail(false);
document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    if (!brandHelp.hidden) brandHelp.hidden = true;
    else if (mobile.matches) setRail(false);
});

function focusChat() {
    if (mobile.matches) setRail(false);
    input.focus();
}
$("#helper").onclick = focusChat;
function newConversation() {
    if (isSending || loadingChat) return;
    messages.replaceChildren();
    welcome.hidden = false;
    chat.scrollTop = 0;
    search.value = "";
    conversationId = null;
    lastAnswerId = null;
    highlightChat();
    lastQuestion = "";
    regenerate.hidden = true;
    prepare("");
    $("#conversations").hidePopover();
    focusChat();
}
$("#new-chat-button").onclick = $("[data-new]").onclick = newConversation;

function highlightChat() {
    for (const button of savedChats.querySelectorAll(".open-chat")) {
        button.setAttribute("aria-current", String(button.dataset.id === conversationId));
    }
}

function savedRow(item) {
    const row = createElement("div", "saved-row");
    const open = createElement("button", "open-chat");
    open.dataset.id = item.id;
    const date = new Date(item.updated_at * 1000);
    const expiry = new Date(item.expires_at * 1000);
    open.title = item.title + "\nExpires " + expiry.toLocaleString();
    open.append(createElement("span", "", item.title), createElement("small", "",
        date.toLocaleString(undefined, {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"})));
    open.onclick = () => openChat(item.id);
    const remove = createElement("button", "remove-chat");
    remove.title = "Delete chat";
    remove.setAttribute("aria-label", "Delete chat " + item.title);
    remove.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>';
    remove.onclick = () => deleteChat(item);
    row.append(open, remove);
    return row;
}

async function refreshHistory() {
    const version = ++historyVersion;
    try {
        const response = await fetch("/api/conversations");
        if (response.status === 401) return leaveChat();
        if (response.status === 403) {
            savedChats.replaceChildren();
            $("#history").hidden = true;
            return;
        }
        if (!response.ok) throw new Error();
        const items = await response.json();
        if (version !== historyVersion) return;
        savedChats.replaceChildren(...items.map(savedRow));
        if (!items.length) savedChats.append(createElement("p", "", "Your chats will appear here."));
        highlightChat();
    } catch {
        if (version !== historyVersion) return;
        savedChats.replaceChildren(createElement("p", "", "Couldn’t load chats. Try refreshing."));
    }
    $("#history").hidden = false;
}

async function openChat(id) {
    if (isSending || loadingChat) return notify("Please wait for the current request.");
    loadingChat = true;
    input.disabled = $("#send-button").disabled = true;
    try {
        const response = await fetch("/api/conversations/" + id);
        if (response.status === 401) return leaveChat();
        if (!response.ok) throw new Error();
        const saved = await response.json();
        const fragment = document.createDocumentFragment();
        for (const message of saved) {
            if (message.role === "user") {
                fragment.append(createElement("div", "question", message.content));
            } else {
                const turn = createElement("div", "turn");
                renderAnswer(turn, message.content, message.sources);
                fragment.append(turn);
            }
        }
        conversationId = id;
        lastQuestion = saved.at(-2).content;
        lastAnswerId = saved.at(-1).id;
        messages.replaceChildren(fragment);
        welcome.hidden = true;
        regenerate.hidden = false;
        search.value = input.value = "";
        resizeInput();
        highlightChat();
        if (mobile.matches) setRail(false);
        scrollToBottom();
    } catch {
        notify("Couldn’t open this chat. It may have expired.");
        refreshHistory();
    } finally {
        loadingChat = false;
        input.disabled = $("#send-button").disabled = false;
    }
}

async function deleteChat(item) {
    if (isSending || loadingChat) return notify("Please wait for the current request.");
    if (!confirm("Permanently delete “" + item.title + "” and its messages?")) return;
    loadingChat = true;
    try {
        const response = await fetch("/api/conversations/" + item.id, {
            method: "DELETE", headers: {"Content-Type": "application/json"}
        });
        if (response.status === 401) return leaveChat();
        if (!response.ok && response.status !== 404) throw new Error();
        loadingChat = false;
        if (conversationId === item.id) newConversation();
        refreshHistory();
    } catch {
        notify("Couldn’t delete this chat. Try again.");
    } finally {
        loadingChat = false;
    }
}
$("#refresh-history").onclick = refreshHistory;
refreshHistory();

welcome.querySelectorAll(".suggestions button").forEach(button => {
    button.onclick = () => prepare(button.querySelector("span").textContent);
});

document.querySelectorAll("[data-prompt]").forEach(button => {
    button.onclick = () => {
        $("#templates").hidePopover();
        prepare(button.dataset.prompt);
        focusChat();
    };
});
document.querySelectorAll("[data-theme-toggle]").forEach(button => {
    button.onclick = () => {
        const light = document.documentElement.classList.toggle("light");
        document.querySelectorAll("[data-theme-toggle]").forEach(el => {
            el.setAttribute("aria-pressed", String(light));
        });
        $("#settings").hidePopover();
    };
});

const search = $(".search input");
search.addEventListener("input", () => {
    const term = search.value.trim().toLowerCase();
    const candidates = messages.querySelectorAll(".question, .response");
    for (const el of candidates) {
        el.classList.toggle("match", !!term && el.textContent.toLowerCase().includes(term));
    }
    messages.querySelector(".match")?.scrollIntoView({block: "center"});
});
search.onkeydown = event => {
    if (event.key !== "Enter") return;
    const match = messages.querySelector(".match");
    if (match) {
        if (mobile.matches) setRail(false);
        match.scrollIntoView({block: "center"});
    } else notify("No matching messages");
};

$("#stats").onbeforetoggle = () => {
    $("#stats").textContent = "Questions: " + messages.querySelectorAll(".question").length +
        " · Sources: " + messages.querySelectorAll(".source-card").length;
};
async function checkConnection() {
    try {
        const response = location.protocol !== "file:" && await fetch("/health/ready");
        if (response.status === 401) return leaveChat();
        $("#status").textContent = response.ok ? "Assistant online" : "Assistant unavailable";
    } catch {
        $("#status").textContent = "Assistant unavailable";
    }
}
$("#status").ontoggle = event => {
    if (event.newState === "open") checkConnection();
};
checkConnection();

$("#attach").onclick = () => $("#text-file").click();
$("#text-file").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = "";
    if (file.size > input.maxLength * 4) return notify("Text exceeds the 2000 character limit.");
    try {
        const combined = [input.value, await file.text()].filter(Boolean).join("\n");
        if (combined.length > input.maxLength) return notify("Text exceeds the 2000 character limit.");
        prepare(combined);
    } catch {
        notify("Could not read the file.");
    }
};

const dictate = $("#dictate");
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition;
dictate.onclick = () => {
    if (!Recognition) return notify("Speech input is unavailable in this browser.");
    if (recognition) return recognition.stop();
    recognition = new Recognition();
    recognition.lang = navigator.language;
    recognition.onresult = event => {
        const transcript = event.results[0][0].transcript;
        prepare((input.value + " " + transcript).trim().slice(0, input.maxLength));
    };
    recognition.onerror = () => notify("Voice input unavailable.");
    recognition.onend = () => {
        dictate.setAttribute("aria-pressed", "false");
        recognition = null;
    };
    dictate.setAttribute("aria-pressed", "true");
    recognition.start();
};
