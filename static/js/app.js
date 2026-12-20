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
});
