"use strict";

const palette = document.querySelector("#palette");
const query = document.querySelector("#palette-search");
const list = document.querySelector("#palette-results");
const commands = [
    ["Plan my day", "/office"],
    ["Quick capture", "/office#capture-title"],
    ["Search commitments", "/office#commitment-search"],
    ["Show today's commitments", "/?view=today"],
    ["Show waiting commitments", "/?view=waiting"],
    ["Show all commitments", "/?view=all"],
    ["Show calendar", "/calendar"],
    ["Show goals", "/goals"],
    ["Activity and time logs", "/activity"],
    ["Reminder inbox", "/?view=reminders"],
    ["Voice and quiet hours", "/voice"],
    ["Settings and export", "/?view=settings"],
];
let highlighted = 0;
let results = [];

function rank(label, input) {
    const text = label.toLowerCase();
    const exact = text.indexOf(input);
    if (exact >= 0) return exact;
    let character = 0;
    for (const letter of input) {
        const found = text.indexOf(letter, character);
        if (found < 0) return Infinity;
        character = found + 1;
    }
    return 100 + character;
}

function draw() {
    list.replaceChildren();
    results.forEach(([label, href], index) => {
        const li = document.createElement("li");
        const link = document.createElement("a");
        link.href = href;
        link.textContent = label;
        if (index === highlighted) {
            link.setAttribute("aria-current", "true");
            link.style.fontWeight = "bold";
        }
        li.append(link);
        list.append(li);
    });
    if (!results.length) {
        const li = document.createElement("li");
        li.textContent = "No matching commands";
        list.append(li);
    }
}

function refresh() {
    const input = query.value.trim().toLowerCase();
    results = commands
        .map(command => [command, rank(command[0], input)])
        .filter(([, score]) => Number.isFinite(score))
        .sort(([, left], [, right]) => left - right)
        .map(([command]) => command);
    highlighted = 0;
    draw();
}

function openPalette() {
    if (palette.open) return;
    query.value = "";
    refresh();
    palette.showModal();
    query.focus();
}

document.querySelector("#open-palette").addEventListener("click", openPalette);
query.addEventListener("input", refresh);
list.addEventListener("click", event => {
    if (event.target instanceof HTMLAnchorElement) palette.close();
});
query.addEventListener("keydown", event => {
    if (!results.length) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const delta = event.key === "ArrowDown" ? 1 : -1;
        highlighted = (highlighted + delta + results.length) % results.length;
        draw();
    } else if (event.key === "Enter") {
        event.preventDefault();
        const [, href] = results[highlighted];
        palette.close();
        location.assign(href);
    }
});
document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
    }
});

function focusFragment() {
    const id = location.hash.slice(1);
    if (id === "commands") openPalette();
    if (id === "capture-title" || id === "commitment-search") document.getElementById(id).focus();
}

focusFragment();
window.addEventListener("hashchange", focusFragment);

const calendarFile = document.querySelector("#calendar-file");
calendarFile?.addEventListener("change", async () => {
    const file = calendarFile.files[0];
    const error = document.querySelector("#calendar-file-error");
    if (!file) return;
    if (file.size > 256000) {
        error.textContent = "Choose an iCalendar file of 256 KB or less.";
        return;
    }
    try {
        document.querySelector("#calendar-content").value = await file.text();
        error.textContent = "File ready. Select Import calendar.";
    } catch {
        error.textContent = "Athena could not read that file.";
    }
});
