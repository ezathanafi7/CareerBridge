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
