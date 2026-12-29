// The big view: click any screenshot to see it large, and use the arrows for the next one
const viewer = document.createElement("dialog");
viewer.className = "viewer";
viewer.innerHTML = `<img alt=""><div><p></p>
  <button type="button" class="button quiet" data-step="-1">Previous</button>
  <button type="button" class="button quiet" data-step="1">Next</button>
  <button type="button" class="button quiet" data-replace>Replace</button>
  <button type="button" class="delete" data-remove>Remove</button>
  <button type="button" class="button quiet" data-close>Close</button></div>`;
document.body.append(viewer);
let group = [], place = 0;

function showShot(index) {
  place = (index + group.length) % group.length;
  viewer.querySelector("img").src = group[place].href;
  viewer.querySelector("img").alt = "Chart: " + group[place].dataset.caption;
  viewer.querySelector("p").textContent = group[place].dataset.caption +
    (group.length > 1 ? ` (${place + 1} of ${group.length})` : "");
  for (const button of viewer.querySelectorAll("[data-step]")) button.hidden = group.length < 2;
  // The trade page has its own Remove box, so these two are only for the list of trades
  for (const button of viewer.querySelectorAll("[data-replace], [data-remove]")) button.hidden = !addButton();
}

function addButton() {  // The "+" button of the trade whose screenshot is open
  return group[place].closest(".shots").querySelector("button.add-shot");
}
function shotName() {
  return group[place].pathname.split("/").pop();
}

document.addEventListener("click", (event) => {
  const link = event.target.closest(".shot");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  group = [...link.closest(".shots").querySelectorAll(".shot")];
  showShot(group.indexOf(link));
  viewer.showModal();
});
viewer.addEventListener("click", (event) => {
  if (event.target === viewer || "close" in event.target.dataset) viewer.close();
  else if (event.target.dataset.step) showShot(place + Number(event.target.dataset.step));
  else if ("replace" in event.target.dataset) {
    viewer.close();
    openPasteWindow(addButton(), shotName());
  } else if ("remove" in event.target.dataset && confirm("Remove this screenshot? You can't undo this.")) {
    const form = document.querySelector(".remove-shot");
    form.action = addButton().dataset.action;
    form.elements.remove.value = shotName();
    form.submit();
  }
});
viewer.addEventListener("keydown", (event) => {
  if (event.key === "ArrowLeft") showShot(place - 1);
  if (event.key === "ArrowRight") showShot(place + 1);
});

// A box where you paste, drop or pick pictures. They are sent when you save the form it is in
function makePasteBox(form) {
  const drop = form.querySelector(".drop");
  const input = drop.querySelector("input");
  const list = form.querySelector(".new-shots");
  let pictures = [];

  function update() {  // Puts the pictures in the form, and shows them below the box
    const files = new DataTransfer();
    for (const picture of pictures) files.items.add(picture);
    input.files = files.files;
    list.replaceChildren(...pictures.map((picture) => {
      const box = document.createElement("div");
      const image = document.createElement("img");
      image.src = URL.createObjectURL(picture);
      image.alt = "New screenshot, not saved yet";
      image.onload = () => URL.revokeObjectURL(image.src);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "delete small";
      button.textContent = "Remove";
      button.onclick = () => { pictures = pictures.filter((other) => other !== picture); update(); };
      box.append(image, button);
      return box;
    }));
    form.dispatchEvent(new CustomEvent("pictures", { detail: pictures.length }));
  }
  function add(files) {
    const found = [...files].filter((file) => file.type.startsWith("image/"));
    pictures.push(...found);
    update();
    return found.length;
  }
  function clear() { pictures = []; update(); }

  input.addEventListener("change", () => add(input.files));
  drop.addEventListener("dragover", (event) => { event.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove("over");
    add(event.dataTransfer.files);
  });
  return { add, clear };
}

// "Add chart" in the list of trades opens a window with its own paste box
const pasteWindow = document.querySelector(".paste-window");
let windowBox = null;

function openPasteWindow(button, replace = "") {  // "replace" is the picture the new one takes the place of
  const form = pasteWindow.querySelector("form");
  form.action = button.dataset.action;
  form.elements.replace.value = replace;
  form.querySelector("h2").textContent = (replace ? "Replace chart: " : "Add chart: ") + button.dataset.name;
  form.querySelector("[role=status]").textContent = "";
  windowBox.clear();
  pasteWindow.showModal();
}

if (pasteWindow) {
  const form = pasteWindow.querySelector("form");
  const save = form.querySelector(".actions .button");
  const message = form.querySelector("[role=status]");
  windowBox = makePasteBox(form);
  form.addEventListener("pictures", (event) => {
    save.disabled = event.detail === 0;
    if (event.detail) message.textContent = "";
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button.add-shot");
    if (button) openPasteWindow(button);
  });
  pasteWindow.addEventListener("click", (event) => {
    if ("close" in event.target.dataset) pasteWindow.close();
  });
}

// The trade page has a paste box in the form itself
const tradeForm = document.querySelector("form.panel .drop")?.closest("form");
const formBox = tradeForm ? makePasteBox(tradeForm) : null;

document.addEventListener("paste", (event) => {
  const box = pasteWindow?.open ? windowBox : formBox;
  if (!box) return;
  // Some browsers only list a copied picture under items, not under files
  let files = [...event.clipboardData.files];
  if (!files.length) files = [...event.clipboardData.items].map((item) => item.getAsFile()).filter(Boolean);
  if (files.length && box.add(files)) {
    event.preventDefault();  // Pasting text into a field still works as usual
  } else if (pasteWindow?.open) {
    pasteWindow.querySelector("[role=status]").textContent =
      "There's no picture to paste. Press PrtSc, crop what you want, then press Ctrl+V here.";
  }
});
