/*
 * Everstory - chat with the local AI assistant.
 *
 * The conversation is sent to this app's own server, which talks to
 * Ollama running on your computer. Answers stream in word by word.
 * If Ollama is not running, the built-in memory search answers instead.
 *
 * Nothing the assistant says is ever inserted as HTML: replies are built
 * from text nodes, so they cannot run code.
 */
(function () {
    "use strict";

    var chat = document.getElementById("chat");

    if (!chat) {
        return;
    }

    var chatUrl = chat.dataset.chatUrl;
    var statusUrl = chat.dataset.statusUrl;

    var log = document.getElementById("chatLog");
    var form = document.getElementById("chatForm");
    var input = document.getElementById("chatInput");
    var sendButton = document.getElementById("chatSend");
    var suggestions = document.getElementById("chatSuggestions");
    var dot = document.getElementById("chatDot");
    var statusText = document.getElementById("chatStatus");
    var modelSelect = document.getElementById("modelSelect");
    var useMemories = document.getElementById("useMemories");
    var newChat = document.getElementById("newChat");

    var UI = window.EverstoryUI || {};

    var history = [];
    var busy = false;
    var ollamaReady = false;

    var MODEL_KEY = "everstory.model";
    var MEMORIES_KEY = "everstory.useMemories";


    /* ---------- Small helpers ---------- */

    function el(tag, className, text) {
        var node = document.createElement(tag);

        if (className) { node.className = className; }
        if (text !== undefined) { node.textContent = text; }

        return node;
    }

    function isLocalPath(url) {
        return typeof url === "string" &&
            url.charAt(0) === "/" && url.charAt(1) !== "/";
    }

    function scrollDown() {
        log.scrollTop = log.scrollHeight;
        window.scrollTo(0, document.body.scrollHeight);
    }

    function svgIcon(path) {
        var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");

        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "1.8");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("class", "icon");

        var shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
        shape.setAttribute("d", path);
        svg.appendChild(shape);

        return svg;
    }

    var SPARKLES = "m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z";


    /* ---------- Tiny, safe Markdown ---------- */

    function inlineMarkdown(parent, text) {
        var pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;
        var last = 0;
        var match;

        while ((match = pattern.exec(text))) {
            if (match.index > last) {
                parent.appendChild(document.createTextNode(text.slice(last, match.index)));
            }

            var token = match[0];
            var node;

            if (token.indexOf("**") === 0) {
                node = el("strong", "", token.slice(2, -2));
            } else if (token.charAt(0) === "`") {
                node = el("code", "", token.slice(1, -1));
            } else {
                node = el("em", "", token.slice(1, -1));
            }

            parent.appendChild(node);
            last = match.index + token.length;
        }

        if (last < text.length) {
            parent.appendChild(document.createTextNode(text.slice(last)));
        }
    }

    function renderMarkdown(container, text) {
        container.textContent = "";

        var lines = text.replace(/\r/g, "").split("\n");
        var list = null;
        var listType = null;
        var inCode = false;
        var codeLines = [];

        function flushCode() {
            var pre = el("pre");
            pre.appendChild(el("code", "", codeLines.join("\n")));
            container.appendChild(pre);
            codeLines = [];
        }

        lines.forEach(function (line) {
            if (/^```/.test(line)) {
                if (inCode) {
                    flushCode();
                    inCode = false;
                } else {
                    inCode = true;
                }

                list = null;
                return;
            }

            if (inCode) {
                codeLines.push(line);
                return;
            }

            var bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
            var numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);

            if (bullet || numbered) {
                var type = bullet ? "ul" : "ol";

                if (!list || listType !== type) {
                    list = el(type);
                    listType = type;
                    container.appendChild(list);
                }

                var item = el("li");
                inlineMarkdown(item, (bullet || numbered)[1]);
                list.appendChild(item);
                return;
            }

            list = null;

            if (!line.trim()) {
                return;
            }

            var heading = /^#{1,6}\s+(.*)$/.exec(line);
            var paragraph = el("p");

            if (heading) {
                var strong = el("strong");
                inlineMarkdown(strong, heading[1]);
                paragraph.appendChild(strong);
            } else {
                inlineMarkdown(paragraph, line);
            }

            container.appendChild(paragraph);
        });

        if (inCode) {
            flushCode();
        }
    }


    /* ---------- Messages ---------- */

    function addUser(text) {
        var message = el("div", "msg msg-user");
        var body = el("div", "msg-body");

        body.appendChild(el("div", "bubble", text));
        message.appendChild(body);
        log.appendChild(message);
        scrollDown();
    }

    function addBot() {
        var message = el("div", "msg msg-bot");
        var avatar = el("span", "msg-avatar");

        avatar.appendChild(svgIcon(SPARKLES));

        var body = el("div", "msg-body");
        var bubble = el("div", "bubble");
        var dots = el("span", "thinking");

        dots.appendChild(el("i"));
        dots.appendChild(el("i"));
        dots.appendChild(el("i"));
        bubble.appendChild(dots);

        body.appendChild(bubble);
        message.appendChild(avatar);
        message.appendChild(body);
        log.appendChild(message);
        scrollDown();

        return { body: body, bubble: bubble, text: "", started: false };
    }

    function renderSources(target, sources) {
        var local = (sources || []).filter(function (item) {
            return isLocalPath(item.url);
        });

        if (!local.length) {
            return;
        }

        var box = el("div", "sources");
        box.appendChild(el("div", "sources-title", "Memories I looked at"));

        local.forEach(function (item) {
            var link = el("a", "source-card");
            link.href = item.url;

            link.appendChild(el("strong", "", item.title));
            link.appendChild(el("small", "", (item.favorite ? "♥ " : "") + (item.date || "")));

            if (item.snippet) {
                link.appendChild(el("p", "", item.snippet));
            }

            box.appendChild(link);
        });

        target.body.appendChild(box);
    }

    function renderRelated(target, words) {
        if (!words || !words.length) {
            return;
        }

        var row = el("div", "chip-row");

        words.forEach(function (word) {
            var chip = el("button", "chip", word);
            chip.type = "button";
            chip.addEventListener("click", function () { send("find " + word); });
            row.appendChild(chip);
        });

        target.body.appendChild(row);
    }

    function setBusy(state) {
        busy = state;
        sendButton.disabled = state;
        input.disabled = state;

        if (!state) {
            input.focus();
        }
    }


    /* ---------- Talking to the server ---------- */

    var renderQueued = false;

    function queueRender(target) {
        if (renderQueued) {
            return;
        }

        renderQueued = true;

        window.requestAnimationFrame(function () {
            renderQueued = false;
            renderMarkdown(target.bubble, target.text);
            scrollDown();
        });
    }

    function handleEvent(event, target) {
        if (event.type === "meta") {
            target.sources = event.sources || [];
            return;
        }

        if (event.type === "token") {
            target.text += event.text;
            queueRender(target);
            return;
        }

        if (event.type === "fallback") {
            // Ollama is not usable: show the built-in search answer.
            target.text = event.reply || "";
            renderMarkdown(target.bubble, target.text);
            renderSources(target, event.results);
            renderRelated(target, event.related);

            if (event.link && isLocalPath(event.link.url)) {
                var action = el("a", "chat-link", event.link.label + " →");
                action.href = event.link.url;
                target.body.appendChild(action);
            }

            if (event.note) {
                target.body.appendChild(el("div", "msg-note", event.note));
            }

            return;
        }

        if (event.type === "error") {
            if (!target.text) {
                target.bubble.textContent = "";
            }

            target.body.appendChild(el("div", "msg-note", event.message || "Something went wrong."));
        }
    }

    function send(text) {
        text = (text || "").trim();

        if (!text || busy) {
            return;
        }

        history.push({ role: "user", content: text });
        addUser(text);

        input.value = "";
        autoGrow();

        var target = addBot();
        setBusy(true);

        var payload = {
            messages: history.slice(-12),
            use_memories: useMemories.checked
        };

        if (modelSelect.value) {
            payload.model = modelSelect.value;
        }

        fetch(chatUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                "Accept": "application/x-ndjson",
                "X-CSRFToken": UI.csrf || ""
            },
            body: JSON.stringify(payload)
        }).then(function (response) {
            if (response.status === 401) {
                throw new Error("session");
            }

            if (!response.ok || !response.body) {
                throw new Error("server");
            }

            var reader = response.body.getReader();
            var decoder = new TextDecoder("utf-8");
            var buffer = "";

            function pump() {
                return reader.read().then(function (chunk) {
                    if (chunk.value) {
                        buffer += decoder.decode(chunk.value, { stream: !chunk.done });

                        var lines = buffer.split("\n");
                        buffer = lines.pop();

                        lines.forEach(function (line) {
                            if (!line.trim()) { return; }

                            try {
                                handleEvent(JSON.parse(line), target);
                            } catch (error) { /* ignore a broken line */ }
                        });
                    }

                    if (chunk.done) {
                        if (buffer.trim()) {
                            try { handleEvent(JSON.parse(buffer), target); } catch (error) { /* ignore */ }
                        }
                        return;
                    }

                    return pump();
                });
            }

            return pump();
        }).then(function () {
            renderMarkdown(target.bubble, target.text);

            if (target.text) {
                history.push({ role: "assistant", content: target.text });
                renderSources(target, target.sources);
            } else if (!target.body.querySelector(".msg-note, .source-card")) {
                target.bubble.textContent = "…";
            }
        }).catch(function (error) {
            var message;

            if (error.message === "session") {
                message = "Your session ended. Please log in again to keep chatting.";
            } else if (!navigator.onLine) {
                message = "You're offline right now. The assistant needs a connection.";
            } else {
                message = "Sorry, something went wrong. Please try again.";
            }

            target.bubble.textContent = "";
            target.body.appendChild(el("div", "msg-note", message));
            history.pop();
        }).then(function () {
            setBusy(false);
            scrollDown();
        });
    }


    /* ---------- Status of the local AI ---------- */

    function showStatus(data) {
        ollamaReady = Boolean(data.available);
        dot.classList.toggle("is-on", ollamaReady);

        modelSelect.textContent = "";

        if (ollamaReady) {
            var saved = null;

            try { saved = localStorage.getItem(MODEL_KEY); } catch (error) { /* ignore */ }

            data.models.forEach(function (name) {
                var option = el("option", "", name);
                option.value = name;
                modelSelect.appendChild(option);
            });

            modelSelect.value = data.models.indexOf(saved) !== -1 ? saved : data.model;
            modelSelect.hidden = data.models.length < 2;

            statusText.textContent = (data.local ? "Local AI ready" : "AI ready") +
                " · " + modelSelect.value;
        } else {
            modelSelect.hidden = true;
            statusText.textContent = "Local AI is off. Basic memory search still works.";

            if (data.message) {
                var tip = el("div", "msg msg-bot");
                var spacer = el("span", "msg-avatar");
                spacer.appendChild(svgIcon(SPARKLES));
                var body = el("div", "msg-body");
                body.appendChild(el("div", "msg-note", data.message));
                tip.appendChild(spacer);
                tip.appendChild(body);
                log.appendChild(tip);
            }
        }
    }

    fetch(statusUrl, {
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
    }).then(function (response) {
        return response.ok ? response.json() : null;
    }).then(function (data) {
        if (data) {
            showStatus(data);
        } else {
            statusText.textContent = "Could not check the local AI.";
        }
    }).catch(function () {
        statusText.textContent = "Could not check the local AI.";
    });

    modelSelect.addEventListener("change", function () {
        try { localStorage.setItem(MODEL_KEY, modelSelect.value); } catch (error) { /* ignore */ }
        statusText.textContent = "Local AI ready · " + modelSelect.value;
    });

    try {
        useMemories.checked = localStorage.getItem(MEMORIES_KEY) !== "off";
    } catch (error) { /* ignore */ }

    useMemories.addEventListener("change", function () {
        try {
            localStorage.setItem(MEMORIES_KEY, useMemories.checked ? "on" : "off");
        } catch (error) { /* ignore */ }
    });


    /* ---------- Input behaviour ---------- */

    function autoGrow() {
        input.style.height = "auto";
        input.style.height = Math.min(input.scrollHeight, 144) + "px";
    }

    input.addEventListener("input", autoGrow);

    input.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            form.requestSubmit();
        }
    });

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        send(input.value);
    });

    suggestions.addEventListener("click", function (event) {
        var button = event.target.closest("button[data-suggestion]");

        if (button) {
            send(button.dataset.suggestion);
        }
    });

    newChat.addEventListener("click", function () {
        if (busy) { return; }

        history = [];

        Array.prototype.slice.call(log.querySelectorAll(".msg")).forEach(function (message, index) {
            if (index > 0) { message.remove(); }
        });

        input.focus();
    });

    input.focus();

})();
