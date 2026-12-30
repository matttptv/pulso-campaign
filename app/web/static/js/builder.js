// The question editor. The list is sent as JSON in the hidden "questions" field.
const form = document.getElementById("construtor");
const list = document.getElementById("perguntas");
const read = (id) => JSON.parse(document.getElementById(id).textContent);
const kinds = read("tipos");
const clone = (id) => document.getElementById(id).content.firstElementChild.cloneNode(true);

function addOption(card, text = "") {
  const option = clone("modelo-opcao");
  option.querySelector("input").value = text;
  card.querySelector(".opcoes > div").append(option);
  return option;
}

function addQuestion({ kind, text = "", required = true, options = [] }) {
  if (!(kind in kinds)) return null;
  const card = clone("modelo");
  card.dataset.kind = kind;
  card.querySelector(".tipo").textContent = kinds[kind];
  card.querySelector(".texto").value = text;
  card.querySelector(".obrigatoria").checked = required && kind !== "text";
  card.querySelector(".marcar").hidden = kind === "text";
  if (kind === "choice") {
    card.querySelector(".opcoes").hidden = false;
    for (const option of options.length ? options : ["", ""]) addOption(card, option);
  }
  list.append(card);
  return card;
}

function refresh() {
  const cards = [...list.children];
  cards.forEach((card, i) => {
    card.querySelector("[data-mover='-1']").disabled = i === 0;
    card.querySelector("[data-mover='1']").disabled = i === cards.length - 1;
  });
  form.querySelector("[data-nova=recommend]").disabled = cards.some((card) => card.dataset.kind === "recommend");
}

form.addEventListener("click", (event) => {
  const button = event.target.closest("button[type=button]");
  if (!button) return;
  const card = button.closest(".pergunta");
  if (button.dataset.nova) addQuestion({ kind: button.dataset.nova }).querySelector(".texto").focus();
  if ("opcao" in button.dataset) addOption(card).querySelector("input").focus();
  if ("tirar" in button.dataset) button.closest(".opcao").remove();
  if ("remover" in button.dataset) card.remove();
  if (button.dataset.mover) {
    if (button.dataset.mover === "1") card.nextElementSibling?.after(card);
    else card.previousElementSibling?.before(card);
    button.focus();
  }
  refresh();
});

form.addEventListener("submit", () => {
  form.elements.questions.value = JSON.stringify([...list.children].map((card) => ({
    kind: card.dataset.kind,
    text: card.querySelector(".texto").value,
    required: card.querySelector(".obrigatoria").checked,
    options: [...card.querySelectorAll(".opcao input")].map((input) => input.value),
  })));
});

read("rascunho").forEach(addQuestion);
refresh();
