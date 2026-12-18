/*
 * Everstory - profile picture: choose a picture, move and zoom it inside a
 * circle, then upload a neat square copy (about 50 KB) instead of the
 * original. If the browser cannot do this, the picture is uploaded as is.
 */
(function () {
    "use strict";

    var input = document.getElementById("avatarFile");
    var form = document.getElementById("avatarForm");
    var dialog = document.getElementById("cropDialog");
    var canvas = document.getElementById("cropCanvas");
    var zoom = document.getElementById("cropZoom");
    var saveButton = document.getElementById("cropSave");
    var cancelButton = document.getElementById("cropCancel");
    var plainButton = document.getElementById("avatarUploadButton");

    if (!input || !form) {
        return;
    }

    var canCrop = Boolean(
        dialog && dialog.showModal && canvas && canvas.getContext &&
        window.DataTransfer && window.URL && canvas.toBlob
    );

    if (!canCrop) {
        // Simple fallback: pick a file, then press Upload.
        input.addEventListener("change", function () {
            if (plainButton) { plainButton.hidden = false; }
        });
        return;
    }

    var SIZE = canvas.width;          // preview is 300 x 300
    var OUTPUT = 512;                 // uploaded picture is 512 x 512

    var context = canvas.getContext("2d");
    var image = null;
    var objectUrl = null;
    var offsetX = 0;
    var offsetY = 0;
    var dragging = null;

    function baseScale() {
        return Math.max(SIZE / image.width, SIZE / image.height);
    }

    function clamp() {
        var scale = baseScale() * Number(zoom.value);
        var limitX = Math.max(0, (image.width * scale - SIZE) / 2);
        var limitY = Math.max(0, (image.height * scale - SIZE) / 2);

        offsetX = Math.max(-limitX, Math.min(limitX, offsetX));
        offsetY = Math.max(-limitY, Math.min(limitY, offsetY));
    }

    function paint(target, size) {
        var ratio = size / SIZE;
        var scale = baseScale() * Number(zoom.value);
        var width = image.width * scale;
        var height = image.height * scale;

        target.fillStyle = "#ffffff";
        target.fillRect(0, 0, size, size);
        target.drawImage(
            image,
            ((SIZE - width) / 2 + offsetX) * ratio,
            ((SIZE - height) / 2 + offsetY) * ratio,
            width * ratio,
            height * ratio
        );
    }

    function draw() {
        clamp();
        paint(context, SIZE);
    }

    function cleanUp() {
        if (objectUrl) {
            URL.revokeObjectURL(objectUrl);
            objectUrl = null;
        }

        image = null;
    }

    input.addEventListener("change", function () {
        var file = input.files && input.files[0];

        if (!file) {
            return;
        }

        // Animated GIFs would lose their animation when cropped: send as is.
        if (file.type === "image/gif") {
            form.submit();
            return;
        }

        cleanUp();
        objectUrl = URL.createObjectURL(file);
        image = new Image();

        image.onload = function () {
            zoom.value = 1;
            offsetX = 0;
            offsetY = 0;
            draw();
            dialog.showModal();
        };

        image.onerror = function () {
            cleanUp();
            // Let the server decide (it will explain if the file is not a picture).
            form.submit();
        };

        image.src = objectUrl;
    });

    zoom.addEventListener("input", draw);

    canvas.addEventListener("pointerdown", function (event) {
        dragging = { x: event.clientX, y: event.clientY, ox: offsetX, oy: offsetY };
        canvas.setPointerCapture(event.pointerId);
    });

    canvas.addEventListener("pointermove", function (event) {
        if (!dragging) { return; }

        var rect = canvas.getBoundingClientRect();
        var factor = SIZE / rect.width;

        offsetX = dragging.ox + (event.clientX - dragging.x) * factor;
        offsetY = dragging.oy + (event.clientY - dragging.y) * factor;
        draw();
    });

    function endDrag() { dragging = null; }
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    cancelButton.addEventListener("click", function () {
        dialog.close();
        input.value = "";
        cleanUp();
    });

    dialog.addEventListener("cancel", function () {
        input.value = "";
        cleanUp();
    });

    saveButton.addEventListener("click", function () {
        var output = document.createElement("canvas");
        output.width = OUTPUT;
        output.height = OUTPUT;

        paint(output.getContext("2d"), OUTPUT);

        output.toBlob(function (blob) {
            if (!blob) {
                dialog.close();
                return;
            }

            var transfer = new DataTransfer();
            transfer.items.add(new File([blob], "avatar.jpg", { type: "image/jpeg" }));
            input.files = transfer.files;

            dialog.close();
            cleanUp();
            form.submit();
        }, "image/jpeg", 0.9);
    });

})();
