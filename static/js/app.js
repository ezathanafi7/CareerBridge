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

  // Skills box: "Check with AI" lists suggested changes, and nothing changes until the person agrees.
  // On the profile the button is "Import from resume": it fills in the box, with Undo beside the message.
  // When the form is sent, common spelling mistakes are asked about once (a quick check on our own server, no AI).
  document.querySelectorAll("[data-skills-check]").forEach(function (area) {
    var box = area.querySelector("input, textarea"), form = box.form;
    var button = area.querySelector(".ai-button"), label = button.querySelector("[data-label]"), usual = label.textContent;
    var message = area.querySelector("[data-message]"), panel = area.querySelector("[data-panel]");
    var askedAbout = null;  // the text the person has already seen suggestions for
    button.hidden = false;

    var make = function (tag, css, text) {
      var item = document.createElement(tag);
      if (css) item.className = css;
      if (text) item.textContent = text;
      return item;
    };
    var say = function (text) { message.textContent = text || ""; };
    var close = function (text) { panel.replaceChildren(); say(text); askedAbout = box.value; box.focus(); };
    var change = function (text) {
      box.value = text;
      box.dispatchEvent(new Event("input", { bubbles: true }));  // the page now has unsaved changes
    };
    var send = function (url, name, value) {
      var data = new FormData();
      data.append("skills", box.value);
      if (name) data.append(name, value);
      return fetch(url, {
        method: "POST", body: data, headers: { "X-CSRFToken": form.querySelector("[name='csrfmiddlewaretoken']").value }
      }).then(function (reply) {
        if (!reply.ok) throw new Error(reply.status);
        return reply.json();
      });
    };
    var ask = function (quick) { return send(area.dataset.skillsCheck, quick ? "quick" : "", "1"); };
    var busy = function (text) {
      button.disabled = !!text;
      label.textContent = text || usual;
    };

    var show = function (suggestions, saving) {
      var card = make("div", "skills-suggest");
      card.setAttribute("role", "group");
      card.setAttribute("aria-label", "Suggested changes to your skills");
      card.tabIndex = -1;
      card.appendChild(make("p", "skills-suggest-title", saving ? "Check your skills before saving" : "Suggested changes"));
      card.appendChild(make("p", "skills-suggest-hint", "Untick any change you don't want."));
      var list = make("ul", "skills-suggest-list");
      suggestions.forEach(function (one) {
        var row = make("label"), tick = make("input", "form-check-input"), words = make("span", "skills-suggest-words");
        tick.type = "checkbox";
        tick.checked = one.to.length > 0;  // removing a skill is never ticked for the person
        words.appendChild(make("span", "skills-suggest-old", one.from));
        words.appendChild(make("i", "bi bi-arrow-right")).setAttribute("aria-label", "to");
        words.appendChild(make("strong", "", one.to.length ? one.to.join(", ") : "Remove"));
        row.append(tick, words, make("span", "skills-suggest-why", one.reason));
        list.appendChild(make("li")).appendChild(row);
        one.tick = tick;
      });
      card.appendChild(list);
      var buttons = make("div", "d-flex flex-wrap gap-2");
      var yes = make("button", "btn btn-sm btn-accent", "Update my skills"), no = make("button", "btn btn-sm btn-outline-secondary", "Keep as typed");
      yes.type = no.type = "button";
      yes.addEventListener("click", function () {
        var changes = {}, count = 0, seen = {};
        suggestions.forEach(function (one) {
          if (one.tick.checked) { changes[one.from.toLowerCase()] = one.to; count += 1; }
        });
        var result = [];
        box.value.split(/[,\n]/).forEach(function (part) {
          var name = part.replace(/\s+/g, " ").trim();
          if (!name) return;
          (changes.hasOwnProperty(name.toLowerCase()) ? changes[name.toLowerCase()] : [name]).forEach(function (skill) {
            if (seen.hasOwnProperty(skill.toLowerCase())) return;
            seen[skill.toLowerCase()] = true;
            result.push(skill);
          });
        });
        if (count) change(result.join(", "));
        close(count ? "Skills updated. Save the form to keep them." : "No changes made.");
      });
      no.addEventListener("click", function () { close("Kept as typed."); });
      buttons.append(yes, no);
      card.appendChild(buttons);
      panel.replaceChildren(card);
      askedAbout = box.value;
      if (saving) { card.focus(); card.scrollIntoView({ block: "center" }); }
    };

    box.addEventListener("input", function () { panel.replaceChildren(); say(); });
    if (button.dataset.import) button.addEventListener("click", function () {
      var file = form.querySelector("input[type='file'][name='resume']"), before = box.value;
      busy("Reading resume…");
      panel.replaceChildren();
      say();
      send(button.dataset.import, file && file.files.length ? "resume" : "", file && file.files[0]).then(function (answer) {
        if (box.value !== before) { say("Your skills changed while the resume was read. Import again when you're ready."); return; }
        if (!answer.skills) { say(answer.message); return; }
        if (answer.skills !== before) change(answer.skills);
        say((answer.message ? answer.message + " " : "") + (answer.added
          ? answer.added + (answer.added === 1 ? " skill" : " skills") + " added from your resume. Check them, then save your profile."
          : "The skills in your resume are already here."));
        if (answer.skills === before) return;
        var undo = make("button", "btn btn-link btn-sm p-0 ms-2 align-baseline", "Undo");
        undo.type = "button";
        undo.addEventListener("click", function () { change(before); say("Import undone."); box.focus(); });
        message.appendChild(undo);
      }).catch(function () {
        say("The import didn't work this time. Try again, or type your skills.");
      }).finally(function () { busy(""); });
    });
    else button.addEventListener("click", function () {
      if (!box.value.trim()) { say("Enter at least one skill first."); box.focus(); return; }
      var text = box.value;
      busy("Checking…");
      panel.replaceChildren();
      say();
      ask(false).then(function (answer) {
        if (box.value !== text) { say("Your skills changed during the check. Check again when you're ready."); return; }
        say(answer.message || (answer.suggestions.length ? "" : "All skills look good."));
        askedAbout = text;
        if (answer.suggestions.length) show(answer.suggestions, false);
      }).catch(function () {
        say("The check didn't work this time. You can still save, or try again.");
      }).finally(function () { busy(""); });
    });
    form.addEventListener("submit", function (event) {
      if (!box.value.trim() || box.value === askedAbout || (event.submitter && event.submitter.name === "preview")) return;
      event.preventDefault();
      event.stopImmediatePropagation();  // the form isn't being sent yet, so data-once and the others must wait
      if (area.dataset.busy) return;
      area.dataset.busy = "yes";
      var save = function () { askedAbout = box.value; form.requestSubmit(event.submitter || undefined); };
      ask(true).then(function (answer) {
        delete area.dataset.busy;
        if (answer.suggestions.length) show(answer.suggestions, true); else save();
      }).catch(function () { delete area.dataset.busy; save(); });  // a failed check never stops the form
    });
  });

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

  // Recommended jobs that are missing or out of date: get new ones, then show them without reloading the page.
  // The dashboard, Find jobs and Recommended jobs have it. keepalive lets it finish when the person moves on.
  var recUpdate = document.querySelector("[data-rec-update]");
  if (recUpdate) {
    var recManual = document.querySelector("[data-rec-manual]");  // the button, shown only if this doesn't work
    var recShown = document.getElementById("recommendations");
    var recStop = function () { recUpdate.remove(); if (recManual) recManual.hidden = false; };
    if (recShown) recUpdate.hidden = false;
    if (recManual) recManual.hidden = true;
    var recAsk = function (triesLeft) {
      fetch(recUpdate.dataset.recUpdate, {
        method: "POST", keepalive: true, headers: { "X-CSRFToken": recUpdate.querySelector("[name='csrfmiddlewaretoken']").value }
      }).then(function (reply) {
        if (!reply.ok) throw new Error(reply.status);
        return reply.json();
      }).then(function (answer) {
        if (!recShown) return;
        if (answer.waiting && triesLeft) { setTimeout(function () { recAsk(triesLeft - 1); }, 2000); return; }
        // Not waiting any more: another page may have finished the update, so always look at the latest results
        return fetch(location.href).then(function (reply) { return reply.text(); }).then(function (html) {
          var fresh = new DOMParser().parseFromString(html, "text/html").getElementById("recommendations");
          if (!fresh) { recStop(); return; }
          fresh.querySelectorAll("[data-rec-update]").forEach(function (part) { part.remove(); });
          recShown.replaceWith(fresh);
        });
      }).catch(recStop);
    };
    recAsk(60);
  }

  // Career fair plan: mark the part of the day that is on the screen in the bar with links
  if (document.getElementById("plan-nav") && window.bootstrap) {
    new bootstrap.ScrollSpy(document.body, { target: "#plan-nav", rootMargin: "-20% 0px -65%" });
    document.body.addEventListener("activate.bs.scrollspy", function (event) {
      var bar = document.getElementById("plan-nav"), link = event.relatedTarget;
      if (link && bar) bar.scrollTo({ left: link.offsetLeft - bar.clientWidth / 2 + link.offsetWidth / 2 });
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

  // Update status: interview details are only for shortlisted applicants. Disabled fields are not sent with the form.
  var interview = document.querySelector("[data-interview-fields]");
  if (interview) {
    var newStatus = interview.form.querySelector("[name='status']");
    var showInterview = function () {
      var shortlisted = newStatus.value === "shortlisted";
      interview.hidden = interview.disabled = !shortlisted;
      interview.form.querySelector("[data-interview-hint]").hidden = newStatus.value !== "pending";
    };
    newStatus.addEventListener("change", showInterview);
    showInterview();
  }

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
