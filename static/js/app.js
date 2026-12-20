// CareerBridge: small helpers used on several pages.
document.addEventListener("DOMContentLoaded", function () {
  // <form data-confirm="Are you sure?"> asks before submitting.
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
      }
    });
  });

  // <button data-copy="#some-id">: copies that element's text and shows "Copied" for a moment.
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var source = document.querySelector(button.dataset.copy);
      if (!source) return;
      var text = source.textContent.trim();
      var label = button.querySelector(".copy-label") || button;
      var original = label.textContent;
      var done = function () {
        label.textContent = "Copied";
        setTimeout(function () { label.textContent = original; }, 1600);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(done);
      } else {  // older browsers, or a page not served over HTTPS
        var box = document.createElement("textarea");
        box.value = text;
        document.body.appendChild(box);
        box.select();
        document.execCommand("copy");
        box.remove();
        done();
      }
    });
  });

  // Registration: show "Company name" only when "Employer" is chosen.
  var companyField = document.getElementById("company-name-field");
  if (companyField) {
    var update = function () {
      var chosen = document.querySelector("input[name='role']:checked");
      companyField.hidden = !(chosen && chosen.value === "employer");
    };
    document.querySelectorAll("input[name='role']").forEach(function (radio) {
      radio.addEventListener("change", update);
    });
    update();
  }

  // Apply / analyse forms: show the file input only when "upload" is chosen.
  var uploadField = document.getElementById("upload-field");
  if (uploadField) {
    var toggle = function () {
      var chosen = document.querySelector("input[name='resume_choice']:checked");
      uploadField.hidden = !(chosen && chosen.value === "upload");
    };
    document.querySelectorAll("input[name='resume_choice']").forEach(function (radio) {
      radio.addEventListener("change", toggle);
    });
    toggle();
  }

  // Forms with errors: move keyboard focus to the error summary, so screen readers announce it first.
  var summary = document.querySelector("[data-error-summary]");
  if (summary) { summary.focus(); }

  // Password boxes get a "Show" button. The box stays a normal password field, so password managers still work.
  document.querySelectorAll("input[type='password']").forEach(function (input) {
    var wrapper = document.createElement("div");
    wrapper.className = "password-wrap";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);
    var button = document.createElement("button");
    button.type = "button";
    button.className = "password-toggle";
    button.textContent = "Show";
    button.setAttribute("aria-label", "Show password");
    button.setAttribute("aria-pressed", "false");
    if (input.id) button.setAttribute("aria-controls", input.id);
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.textContent = show ? "Hide" : "Show";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", show ? "true" : "false");
    });
    wrapper.appendChild(button);
  });

  // <form data-once>: after the first submit, the buttons are disabled and show "data-loading-text",
  // so a double click can't send the form twice. (The server also refuses duplicates where it matters.)
  document.querySelectorAll("form[data-once]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return;            // e.g. the person answered "Cancel" to data-confirm
      if (form.dataset.sending) { event.preventDefault(); return; }
      form.dataset.sending = "yes";
      var clicked = event.submitter;
      // Wait a moment, so the clicked button's own name and value (e.g. "preview") are still sent.
      setTimeout(function () {
        form.querySelectorAll("button[type='submit'], button:not([type])").forEach(function (button) {
          button.disabled = true;
          if (button === clicked && button.dataset.loadingText) {
            button.innerHTML = '<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span>' +
              button.dataset.loadingText;
          }
        });
        form.setAttribute("aria-busy", "true");
      }, 0);
    });
  });
  // Coming back with the browser's Back button: make the buttons usable again.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    document.querySelectorAll("form[data-once]").forEach(function (form) {
      delete form.dataset.sending;
      form.removeAttribute("aria-busy");
      form.querySelectorAll("button").forEach(function (button) { button.disabled = false; });
    });
  });

  // <form data-warn-unsaved>: ask before leaving the page with changes that were not saved.
  document.querySelectorAll("form[data-warn-unsaved]").forEach(function (form) {
    var changed = false;
    form.addEventListener("input", function () { changed = true; });
    form.addEventListener("change", function () { changed = true; });
    form.addEventListener("submit", function () { changed = false; });
    window.addEventListener("beforeunload", function (event) {
      if (changed) { event.preventDefault(); event.returnValue = ""; }
    });
  });
});
