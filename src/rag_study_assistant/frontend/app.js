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

const authEvents = typeof BroadcastChannel === "function" ? new BroadcastChannel("auth") : null;
function leaveChat() {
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

async function send(question, retry = false) {
    if (isSending || !question) return;
    isSending = true;
    lastQuestion = question;
    welcome.hidden = true;
    if (retry) {
        messages.lastElementChild.remove();
    } else {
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
            body: JSON.stringify({message: question, conversation_id: conversationId})
        });
        if (response.status === 401) return leaveChat();
        if (!response.ok) throw new Error("The assistant could not process your request.");
        const data = await response.json();
        if (!data.conversation_id || typeof data.answer !== "string") {
            throw new Error("The server returned an invalid response.");
        }
        conversationId = data.conversation_id;
        answer.replaceChildren(createElement("div", "answer-text", data.answer));
        const sources = renderSources(data.sources);
        if (sources) answer.append(sources);
        turn.append(actionTemplate.cloneNode(true));
    } catch (error) {
        answer.textContent = error.message;
        answer.classList.add("error");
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
    if (isSending) return;
    messages.replaceChildren();
    welcome.hidden = false;
    chat.scrollTop = 0;
    search.value = "";
    conversationId = null;
    lastQuestion = "";
    regenerate.hidden = true;
    prepare("");
    $("#conversations").hidePopover();
    focusChat();
}
$("#new-chat-button").onclick = $("[data-new]").onclick = newConversation;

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
