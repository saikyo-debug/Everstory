/*
 * Everstory - second check when logging in from a new device.
 * Voice is the main way; the email-code form on the same page is the fallback.
 */
(function () {
    "use strict";

    var card = document.getElementById("loginVerify");
    var Voice = window.EverstoryVoice;

    if (!card || !Voice) {
        return;
    }

    var button = document.getElementById("verifyRecord");
    var message = document.getElementById("verifyMessage");
    var meterBar = document.getElementById("voiceMeterBar");
    var remember = document.getElementById("rememberDevice");

    var tokenField = document.querySelector('input[name="csrf_token"]');
    var csrf = tokenField ? tokenField.value : "";

    function say(text, kind) {
        message.textContent = text || "";
        message.classList.toggle("is-error", kind === "error");
        message.classList.toggle("is-success", kind === "success");
    }

    function isLocalPath(url) {
        return typeof url === "string" &&
            url.charAt(0) === "/" && url.charAt(1) !== "/";
    }

    button.addEventListener("click", function () {
        button.disabled = true;
        say("Listening… say the phrase now.");

        Voice.recordClip({
            seconds: 4,
            onLevel: function (value) {
                meterBar.style.width = Math.round(value * 100) + "%";
            }
        }).then(function (clip) {
            if (!clip.features || clip.voiced_ms < 700) {
                say("I couldn't hear you clearly. Move closer and try again.", "error");
                button.disabled = false;
                return null;
            }

            return fetch(card.dataset.voiceUrl, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-CSRFToken": csrf
                },
                body: JSON.stringify({
                    features: clip.features,
                    voiced_ms: clip.voiced_ms,
                    remember: Boolean(remember && remember.checked)
                })
            }).then(function (response) {
                return response.json().catch(function () {
                    return {};
                }).then(function (data) {
                    if (data.ok) {
                        say("Voice recognized. 💜", "success");

                        window.location.href = isLocalPath(data.redirect)
                            ? data.redirect
                            : "/dashboard";
                        return;
                    }

                    if (data.expired) {
                        say(data.message || "That took too long.", "error");
                        window.setTimeout(function () {
                            window.location.href = card.dataset.loginUrl;
                        }, 1500);
                        return;
                    }

                    say(data.message || "That did not work.", "error");
                    button.disabled = Boolean(data.locked);
                });
            });
        }).catch(function (error) {
            say(
                error && error.name === "NotAllowedError"
                    ? "Microphone access was blocked. Use the email code instead."
                    : "We couldn't use the microphone. Use the email code instead.",
                "error"
            );
            button.disabled = false;
        }).then(function () {
            meterBar.style.width = "0";
        });
    });

})();
