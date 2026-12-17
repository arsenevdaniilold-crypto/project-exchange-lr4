const editor = document.getElementById("project-edit-form");
const statusMessage = document.getElementById("project-edit-status");
let renewalTimer;
let lockLost = false;

editor.addEventListener("input", () => {
  if (lockLost || renewalTimer !== undefined) return;
  renewalTimer = window.setTimeout(renewLock, 10000);
});

editor.addEventListener("submit", () => window.clearTimeout(renewalTimer));

async function renewLock() {
  renewalTimer = undefined;
  const body = new URLSearchParams({
    action: "renew",
    csrfmiddlewaretoken: editor.elements.csrfmiddlewaretoken.value,
    lock_key: editor.elements.lock_key.value,
  });
  try {
    const response = await fetch(window.location.href, { method: "POST", body });
    if (response.status === 409 || response.status === 403 || response.status === 404 || response.redirected) {
      lockLost = true;
      window.clearTimeout(renewalTimer);
      statusMessage.textContent = "Редактирование завершилось. Скопируйте изменения и откройте проект заново.";
      editor.querySelector('button[value="save"]').disabled = true;
    }
  } catch {
    statusMessage.textContent = "Связь с сервером прервалась. Проверьте соединение перед сохранением.";
  }
}
