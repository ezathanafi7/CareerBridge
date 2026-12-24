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

  // Analyse my resume: the summary follows the choices, and a PDF can be dropped on the upload box.
  var analyseForm = document.querySelector("[data-analyse-form]");
  if (analyseForm) {
    var drop = analyseForm.querySelector("[data-drop]");
    var file = drop.querySelector("input[type='file']");
    var uploadChoice = drop.querySelector("input[type='radio']");
    var profileChoice = analyseForm.querySelector("input[name='resume_choice'][value='profile']");
    var dropTitle = drop.querySelector("[data-drop-title]"), dropMeta = drop.querySelector("[data-drop-meta]");
    var removeButton = drop.querySelector("[data-drop-remove]");
    var dropError = analyseForm.querySelector("[data-drop-error]");
    var startTitle = dropTitle.innerHTML, startMeta = dropMeta.innerHTML;

    var showSummary = function () {
      ["job", "resume_choice"].forEach(function (name) {
        var chosen = analyseForm.querySelector("input[name='" + name + "']:checked");
        var text = chosen ? chosen.dataset.name : "Not chosen yet";
        if (chosen === uploadChoice) text = file.files.length ? file.files[0].name : "Choose a PDF first";
        analyseForm.querySelector("[data-summary='" + name + "']").textContent = text;
      });
    };
    var clearFile = function (message) {
      file.value = "";
      dropTitle.innerHTML = startTitle;
      dropMeta.innerHTML = startMeta;
      removeButton.hidden = true;
      dropError.textContent = message || "";
      if (profileChoice) profileChoice.checked = true;
      showSummary();
    };
    file.addEventListener("change", function () {
      var picked = file.files[0];
      if (!picked) { clearFile(); return; }
      if (!/\.pdf$/i.test(picked.name)) { clearFile("Upload your resume as a PDF file."); return; }
      if (picked.size > Number(drop.dataset.max)) { clearFile("The resume must be at most 5 MB."); return; }
      dropError.textContent = "";
      dropTitle.textContent = picked.name;
      dropMeta.textContent = (picked.size / 1048576 < 0.1 ? Math.max(1, Math.round(picked.size / 1024)) + " KB"
                                                           : (picked.size / 1048576).toFixed(1) + " MB") + ", ready to analyse";
      removeButton.hidden = false;
      uploadChoice.checked = true;
      showSummary();
    });
    removeButton.addEventListener("click", function () { clearFile(); });
    analyseForm.addEventListener("change", showSummary);
    ["dragenter", "dragover"].forEach(function (name) {
      drop.addEventListener(name, function () { drop.classList.add("is-over"); });
    });
    ["dragleave", "drop"].forEach(function (name) {
      drop.addEventListener(name, function () { drop.classList.remove("is-over"); });
    });
    // A file dropped beside the box would make the browser open it and leave the page
    ["dragover", "drop"].forEach(function (name) {
      window.addEventListener(name, function (event) { if (event.target !== file) event.preventDefault(); });
    });
    // Nothing to send yet: say so here instead of loading the page again (runs before data-once)
    analyseForm.addEventListener("submit", function (event) {
      if (uploadChoice.checked && !file.files.length) {
        event.preventDefault();
        dropError.textContent = "Choose a PDF file to upload.";
        file.focus();
      }
    });
    showSummary();

    // Phones: only the 3 latest saved jobs show at first (see style.css); the button opens the full list
    var more = analyseForm.querySelector("[data-pick-more]");
    if (more) {
      var list = analyseForm.querySelector(".pick-list"), label = more.querySelector("[data-label]");
      var allText = label.textContent;
      more.addEventListener("click", function () {
        var short = list.classList.toggle("is-short");
        more.setAttribute("aria-expanded", short ? "false" : "true");
        label.textContent = short ? allText : "Show fewer";
      });
    }
  }

  // Verified resume: keep the open tab in the address, so a refresh stays on it
  document.querySelectorAll("[data-bs-toggle='tab'][data-tab]").forEach(function (button) {
    button.addEventListener("shown.bs.tab", function () {
      history.replaceState(null, "", "?tab=" + button.dataset.tab);
    });
  });

  // Verified resume editor: "Go to" buttons and the "Unsaved changes" text
  var editor = document.querySelector("[data-resume-editor]");
  if (editor) {
    var area = editor.querySelector("textarea");
    var state = editor.querySelector("[data-editor-state]");
    var savedText = area.value;
    area.addEventListener("input", function () {
      var changed = area.value !== savedText;
      state.textContent = changed ? "Unsaved changes" : "No unsaved changes";
      state.classList.toggle("is-changed", changed);
    });
    editor.querySelectorAll("[data-section]").forEach(function (button) {
      button.addEventListener("click", function () {
        var start = ("\n" + area.value).search(new RegExp("\\n[ \\t]*" + button.dataset.section.replace(/[^\w\s]/g, "\\$&") + "[ \\t]*(\\n|$)"));
        if (start < 0) return;  // the heading was changed or deleted
        // Long lines wrap, so measure the text above the heading in a hidden copy of the box
        var copy = document.createElement("div"), style = getComputedStyle(area);
        ["font", "lineHeight", "letterSpacing", "paddingLeft", "paddingRight"].forEach(function (name) { copy.style[name] = style[name]; });
        copy.style.cssText += ";position:absolute;visibility:hidden;white-space:pre-wrap;overflow-wrap:break-word;box-sizing:border-box;width:" + area.clientWidth + "px";
        copy.textContent = area.value.slice(0, start) + "|";
        document.body.appendChild(copy);
        var top = copy.offsetHeight - parseFloat(style.lineHeight);
        copy.remove();
        area.focus({ preventScroll: true });
        area.setSelectionRange(start, start + button.dataset.section.length);
        area.scrollTop = start ? top : 0;
      });
    });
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
