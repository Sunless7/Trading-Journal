// Dark or light mode. Your browser remembers which one you picked
document.documentElement.dataset.theme = localStorage.getItem("theme") === "light" ? "light" : "dark";

document.addEventListener("DOMContentLoaded", () => {
  const button = document.querySelector(".theme");
  function update() {
    button.textContent = document.documentElement.dataset.theme === "light" ? "Dark mode" : "Light mode";
  }
  button.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
    update();
  });
  update();
});
