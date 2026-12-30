"use strict";

// The account screens have no theme control. Match the device preference.
const lightMode = matchMedia("(prefers-color-scheme: light)");
function syncTheme() {
    document.documentElement.classList.toggle("light", lightMode.matches);
}
syncTheme();
lightMode.addEventListener("change", syncTheme);

const form = document.querySelector("#sign-in");
const submit = form.querySelector("button");
const fields = form.elements;
const error = document.querySelector("#login-error");
const register = document.querySelector("#register");
const resend = document.querySelector("#resend");
const back = document.querySelector("#back");
const invitation = document.querySelector("#invitation");
const steps = {
    login: ["Sign in to study", "Use your Study Assistant email and password.", "Sign in", "/auth/sign-in"],
    invite: ["Use an invitation", "Enter your one-time invitation code. Signing out requires a new invitation.", "Sign in", "/auth/login"],
    register: ["Create account", "We’ll email you a six-digit code. Your account will save your email and display name.", "Send code", "/auth/register"],
    verify: ["Verify your email", "Check your inbox or spam folder. Enter the latest code in this tab within 10 minutes.", "Verify and sign in", "/auth/verify"]
};

let mode = "login";
let ticket = "";
let signup = false;
let cooldown;
let resendAt = 0;
let busy = false;

fetch("/auth/options").then(response => response.json()).then(options => {
    signup = options.signup === true;
    register.hidden = !signup || mode !== "login";
}).catch(() => {}); // Sign-in and invitations remain usable.

function show(step) {
    mode = step;
    const [title, instructions, action, endpoint] = steps[mode];
    const verifying = mode === "verify";
    document.querySelector("h1").textContent = title;
    document.querySelector("#instructions").textContent = instructions;
    submit.textContent = action;
    form.action = endpoint;
    error.hidden = true;
    fields.email.readOnly = verifying;
    fields.password.autocomplete = verifying ? "new-password" : "current-password";
    fields.password.minLength = verifying ? 15 : 1;
    form.querySelector("small").hidden = !verifying;
    for (const [field, visible] of [
        [fields.password, verifying || mode === "login"], [fields.invite, mode === "invite"],
        [fields.code, verifying], [fields.display_name, verifying]
    ]) {
        field.disabled = field.parentElement.hidden = !visible;
        if (!visible || field === fields.code || !verifying) field.value = "";
    }
    register.hidden = mode !== "login" || !signup;
    invitation.hidden = mode !== "login";
    back.hidden = mode === "login";
    resend.hidden = !verifying;
    if (!verifying) {
        ticket = "";
        clearInterval(cooldown);
    }
    document.querySelector("h1").focus();
}

register.onclick = () => show("register");
invitation.onclick = () => show("invite");
back.onclick = () => show("login");
resend.onclick = () => send(true);

function startCooldown() {
    clearInterval(cooldown);
    resendAt = Date.now() + 60000;
    function update() {
        const left = Math.ceil((resendAt - Date.now()) / 1000);
        resend.disabled = busy || left > 0;
        resend.textContent = left > 0 ? "Resend in " + left + "s" : "Resend code";
        if (left <= 0) clearInterval(cooldown);
    }
    cooldown = setInterval(update, 1000);
    update();
}

async function send(retry) {
    if (busy) return;
    const requesting = retry || mode === "register";
    const data = Object.fromEntries(new FormData(form));
    if (mode === "invite") {
        data.code = data.invite;
        delete data.invite;
    }
    if (mode === "verify") data.ticket = ticket;
    if (!requesting && mode === "verify" && [...data.password].length < 15) {
        error.textContent = "Use at least 15 characters for your password.";
        error.hidden = false;
        return;
    }
    busy = true;
    error.hidden = true;
    submit.textContent = requesting ? "Sending…" : "Signing in…";
    for (const button of document.querySelectorAll("button")) button.disabled = true;
    fields.email.readOnly = true;
    try {
        const response = await fetch(requesting ? "/auth/register" : form.action, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(requesting ? {email: data.email} : data)
        });
        if (response.status === 204) {
            form.reset();
            location.replace("/");
            return;
        }
        const result = await response.json();
        if (response.status === 202 && result.ticket) {
            ticket = result.ticket;
            show("verify");
            startCooldown();
            fields.code.focus();
            return;
        }
        if (response.status === 409) show("login");
        error.textContent = result.detail || "Please try again later.";
    } catch {
        error.textContent = "Could not reach Study Assistant. Check your connection.";
    } finally {
        busy = false;
        fields.email.readOnly = mode === "verify";
        submit.textContent = steps[mode][2];
        for (const button of [submit, back, register, invitation]) button.disabled = false;
        resend.disabled = Date.now() < resendAt;
    }
    error.hidden = false;
}

form.onsubmit = event => {
    event.preventDefault();
    send(false);
};
