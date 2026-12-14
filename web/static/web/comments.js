const form = document.getElementById("project-comment-form");
const comments = document.getElementById("project-comments");
const statusMessage = document.getElementById("project-comment-status");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  button.disabled = true;
  statusMessage.textContent = "";
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { Accept: "application/json" },
      body: new FormData(form),
    });
    if (response.redirected) {
      window.location.assign(response.url);
      return;
    }
    const result = await response.json();
    if (!response.ok) {
      statusMessage.textContent = result.error || "Комментарий не сохранён.";
      return;
    }
    document.getElementById("no-project-comments")?.remove();
    comments.insertAdjacentHTML("beforeend", result.html);
    form.reset();
    statusMessage.textContent = "Комментарий добавлен.";
  } catch {
    statusMessage.textContent = "Комментарий не сохранён. Обновите страницу и повторите попытку.";
  } finally {
    button.disabled = false;
  }
});
