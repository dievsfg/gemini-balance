"use strict";
const $ = (id) => document.getElementById(id);
const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "-");

async function api(method, url, body) {
  const response = await fetch(url, {
    method, headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 401) location.href = "/";
  const data = await response.json();
  if (!response.ok) throw new Error((data.error && data.error.message) || data.detail || response.status);
  return data;
}

function row(values) {
  const tr = document.createElement("tr");
  for (const value of values) {
    const td = document.createElement("td");
    if (value instanceof Node) td.appendChild(value); else td.textContent = value;
    tr.appendChild(td);
  }
  return tr;
}

async function load() {
  const keys = await api("GET", "/api/security/client-keys");
  $("keys").replaceChildren(...keys.map((k) => {
    let action = "revoked";
    if (!k.revoked) {
      action = document.createElement("button");
      action.textContent = "Revoke";
      action.onclick = async () => {
        if (confirm("Revoke " + k.name + "?")) { await api("DELETE", "/api/security/client-keys/" + k.id); load(); }
      };
    }
    return row([k.name, when(k.created), when(k.last_used), k.rpm || "-", action]);
  }));
  const audit = await api("GET", "/api/security/audit");
  $("audit").replaceChildren(...audit.map((a) => row([when(a.ts), a.ip, a.action, a.target])));
}

$("new-key").onsubmit = async (e) => {
  e.preventDefault();
  const made = await api("POST", "/api/security/client-keys", { name: $("name").value, rpm: Number($("rpm").value || 0) });
  $("created").textContent = "Copy now, shown once:\n" + made.token;
  load();
};
$("reveal").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const data = await api("POST", "/api/security/reveal", { key_id: $("key-id").value, password: $("password").value });
    $("revealed").textContent = data.key;
  } catch (error) { $("revealed").textContent = error.message; }
  $("password").value = "";
  load();
};
$("logout").onclick = async () => { await api("POST", "/api/security/logout"); location.href = "/"; };
$("logout-all").onclick = async () => { await api("POST", "/api/security/logout-all"); location.href = "/"; };
load();
