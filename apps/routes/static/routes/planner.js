"use strict";

const form = document.getElementById("planner");
const start = document.getElementById("start");
const finish = document.getElementById("finish");
const errorBox = document.getElementById("error");
const swap = document.getElementById("swap");
const samples = document.querySelectorAll(".samples button");
const submit = form.querySelector(".submit");
const cities = JSON.parse(document.getElementById("cities").textContent);

function clearError() {
    errorBox.hidden = true;
    for (const input of [start, finish]) {
        input.removeAttribute("aria-invalid");
        input.setAttribute("aria-describedby", "format");
    }
}

function showError(message, input) {
    errorBox.textContent = message;
    errorBox.hidden = false;
    if (input) {
        input.setAttribute("aria-invalid", "true");
        input.setAttribute("aria-describedby", "error format");
        input.focus();
    }
}

function enableSuggestions(input) {
    const list = document.getElementById(input.getAttribute("aria-controls"));
    let active = -1;

    function close() {
        active = -1;
        list.hidden = true;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
    }

    function suggest() {
        close();
        const term = input.value.trim().toLowerCase().replaceAll(".", "");
        if (!term) return;
        const results = cities.filter(city => {
            const name = city.toLowerCase().replaceAll(".", "");
            return name.startsWith(term) && name !== term;
        }).slice(0, 5);
        if (!results.length) return;
        list.replaceChildren();
        results.forEach((city, index) => {
            const option = document.createElement("li");
            option.id = list.id + "-" + index;
            option.setAttribute("role", "option");
            option.textContent = city;
            list.appendChild(option);
        });
        list.hidden = false;
        input.setAttribute("aria-expanded", "true");
    }

    function select(option) {
        input.value = option.textContent;
        close();
        clearError();
        if (input === start && !finish.value) finish.focus();
        else input.focus();
    }

    input.addEventListener("input", () => {
        clearError();
        suggest();
    });
    input.addEventListener("blur", close);
    // Keep focus on the combobox until the clicked option is selected.
    list.addEventListener("mousedown", event => event.preventDefault());
    list.addEventListener("click", event => {
        const option = event.target.closest('[role="option"]');
        if (option) select(option);
    });
    input.addEventListener("keydown", event => {
        if (event.isComposing) return;
        const key = event.key;
        if (key === "Escape") close();
        if (key === "ArrowDown" || key === "ArrowUp") {
            if (list.hidden) suggest();
            if (list.hidden) return;
            event.preventDefault();
            const options = Array.from(list.children);
            if (key === "ArrowDown") active = (active + 1) % options.length;
            else active = active <= 0 ? options.length - 1 : active - 1;
            options.forEach((option, i) => option.setAttribute("aria-selected", String(i === active)));
            input.setAttribute("aria-activedescendant", options[active].id);
        } else if (key === "Enter" && active >= 0) {
            event.preventDefault();
            select(list.children[active]);
        } else if (key === "Enter" && input === start && !finish.value) {
            event.preventDefault();
            finish.focus();
        }
    });
}

enableSuggestions(start);
enableSuggestions(finish);
swap.addEventListener("click", () => {
    [start.value, finish.value] = [finish.value, start.value];
    clearError();
});
samples.forEach(button => button.addEventListener("click", () => {
    start.value = button.dataset.start;
    finish.value = button.dataset.finish;
    clearError();
    submit.focus();
}));
document.getElementById("help").addEventListener("click", () => {
    document.getElementById("guide").showModal();
});

function setBusy(busy) {
    form.setAttribute("aria-busy", String(busy));
    for (const control of [start, finish, swap, submit, ...samples]) control.disabled = busy;
    submit.querySelector("span").textContent = busy ? "Planning your route…" : "Plan my route";
}

function handleFailure(status, data) {
    if (status === 400) {
        for (const input of [start, finish]) {
            if (data[input.name]) return showError("Enter a US city and state, like Chicago, IL.", input);
        }
        return showError("Choose two different locations.", finish);
    }
    if (data.code === "insufficient_station_coverage") {
        return showError("There aren’t enough matched stations within range on this route. Try another trip.");
    }
    if (status === 422) return showError(data.detail || "Check both locations and try again.");
    if (status === 504) return showError("Finding a route took too long. Please try again.");
    showError("The routing service is unavailable. Please try again later.");
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    clearError();
    for (const input of [start, finish]) {
        input.value = input.value.trim();
        if (!/^[^,]+,\s*[^,\s][^,]*$/.test(input.value)) {
            return showError("Enter a US city and state, like Chicago, IL.", input);
        }
    }
    if (start.value.toLowerCase() === finish.value.toLowerCase()) {
        return showError("Choose two different locations.", finish);
    }

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 55000);
    setBusy(true);
    try {
        const response = await fetch(form.action, {
            method: "POST",
            mode: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": form.elements.csrfmiddlewaretoken.value,
            },
            body: JSON.stringify({start: start.value, finish: finish.value}),
            signal: controller.signal,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            setBusy(false);
            return handleFailure(response.status, data);
        }
        const url = new URL(data.map_url);
        if (url.origin !== location.origin) throw new Error("Unexpected map URL");
        location.assign(url.href);
    } catch (error) {
        setBusy(false);
        showError(error.name === "AbortError" ? "Finding a route took too long. Please try again."
            : "Couldn’t load your route. Check your connection and try again.");
    } finally {
        clearTimeout(timeout);
    }
});

// A page restored with the browser's Back button may still show the loading state.
window.addEventListener("pageshow", () => setBusy(false));
