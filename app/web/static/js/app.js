// Shared behaviour: dialogs, confirmations, copy buttons and double-click protection.
const confirmation = document.getElementById("confirmar");

document.addEventListener("click", async (event) => {
  const opener = event.target.closest("[data-dialogo]");
  if (opener) {
    const dialog = document.getElementById(opener.dataset.dialogo);
    const values = JSON.parse(opener.dataset.valores || "{}");
    if (opener.dataset.titulo) dialog.querySelector("h2").textContent = opener.dataset.titulo;
    for (const field of dialog.querySelectorAll("[name]")) {
      if (!(field.name in values)) continue;
      if (field.type === "checkbox") field.checked = values[field.name].map(String).includes(field.value);
      else field.value = values[field.name];
    }
    dialog.showModal();
  }
  if (event.target.closest("[data-fecha]")) event.target.closest("dialog").close();
  const copy = event.target.closest("[data-copia]");
  if (copy) {
    const label = copy.querySelector("span");
    try {
      await navigator.clipboard.writeText(copy.dataset.copia);
      label.textContent = copy.dataset.copiado;
    } catch {
      window.prompt("", copy.dataset.copia);
    }
  }
});

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method !== "post") return;
  if (form.dataset.confirma && !form.dataset.confirmado) {
    event.preventDefault();
    const button = confirmation.querySelector("[value=yes]");
    confirmation.querySelector("h2").textContent = form.dataset.confirma;
    confirmation.querySelector("p").textContent = form.dataset.detalhe || "";
    button.textContent = form.dataset.botao;
    button.classList.toggle("perigo", !form.dataset.calmo);
    button.classList.toggle("p", Boolean(form.dataset.calmo));
    confirmation.returnValue = "";
    confirmation.onclose = () => {
      if (confirmation.returnValue !== "yes") return;
      form.dataset.confirmado = "1";
      form.requestSubmit();
    };
    confirmation.showModal();
    return;
  }
  if (form.dataset.enviado) event.preventDefault();
  form.dataset.enviado = "1";
});

// Coming back with the browser's back button restores the page as it was: let forms work again.
window.addEventListener("pageshow", () => {
  for (const form of document.querySelectorAll("form")) {
    delete form.dataset.enviado;
    delete form.dataset.confirmado;
  }
});
