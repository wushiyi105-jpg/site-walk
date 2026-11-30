(() => {
  const bindPreview = (input) => {
    const target = document.querySelector(input.dataset.photoPreview || "");
    if (!target) return;
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (!file) {
        target.style.display = "none";
        target.removeAttribute("src");
        return;
      }
      target.src = URL.createObjectURL(file);
      target.style.display = "block";
    });
  };
  document.querySelectorAll("input[type=file][data-photo-preview]").forEach(bindPreview);

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", () => {
      const submit = form.querySelector("button[type=submit]");
      if (!submit) return;
      submit.dataset.original = submit.textContent;
      submit.textContent = "保存中…";
      submit.setAttribute("aria-busy", "true");
    });
  });
})();
