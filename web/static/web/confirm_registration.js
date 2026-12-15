const token = new URLSearchParams(location.hash.slice(1)).get("token");
if (token && /^[A-Za-z0-9_-]{43}$/.test(token)) {
  document.getElementById("id_token").value = token;
  document.getElementById("confirmation-code").hidden = true;
  history.replaceState(null, "", location.pathname + location.search);
}
