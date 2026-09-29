const page = document.body.dataset.page;

async function fetchJSON(url, options = {}) {
  const response = await fetch(url, {
    headers: {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
    credentials: "same-origin",
    ...options,
  });
  if (!response.ok) {
    let detail = `Request failed: ${response.status}`;
    try {
      const payload = await response.json();
      detail = payload.detail || JSON.stringify(payload);
    } catch (_) {
      detail = await response.text();
    }
    throw new Error(detail);
  }
  const contentType = response.headers.get("content-type") || "";
  return contentType.includes("application/json") ? response.json() : response.text();
}

function formToObject(form) {
  const data = new FormData(form);
  return Object.fromEntries([...data.entries()].filter(([, value]) => value !== ""));
}

function $(selector) {
  return document.querySelector(selector);
}

function showFlash(selector, message, isError = false) {
  const node = $(selector);
  if (!node) return;
  node.textContent = message;
  node.style.color = isError ? "var(--danger)" : "var(--muted)";
}

async function login(email, password, flashSelector = "#login-flash") {
  try {
    const payload = await fetchJSON("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    showFlash(flashSelector, `Signed in as ${payload.user.full_name}`);
    if (payload.user.role === "customer") {
      window.location.href = "/portal";
      return;
    }
    window.location.href = payload.user.role === "instance_admin" || payload.user.role === "support_manager" ? "/admin" : "/app";
  } catch (error) {
    showFlash(flashSelector, error.message, true);
  }
}

async function logout() {
  try {
    await fetchJSON("/auth/logout", { method: "POST" });
  } catch (_) {
    // Best effort.
  }
  window.location.href = "/";
}

function renderTicketList(items, container, onSelect, activeId) {
  container.innerHTML = "";
  if (!items.length) {
    container.innerHTML = `<div class="list-item">No tickets match the current filter.</div>`;
    return;
  }
  items.forEach((ticket) => {
    const node = document.createElement("button");
    node.type = "button";
    node.className = `list-item ${ticket.id === activeId ? "active" : ""}`;
    node.innerHTML = `
      <strong>#${ticket.number} ${ticket.subject}</strong>
      <div>${ticket.requester.name} · ${ticket.status} · ${ticket.priority}</div>
      <small>${ticket.team ? ticket.team.name : "No team"}${ticket.overdue ? " · overdue" : ""}</small>
    `;
    node.addEventListener("click", () => onSelect(ticket.id));
    container.appendChild(node);
  });
}

function renderMessages(messages, container) {
  container.innerHTML = "";
  if (!messages.length) {
    container.innerHTML = `<div class="message-card">No conversation yet.</div>`;
    return;
  }
  messages.forEach((message) => {
    const node = document.createElement("article");
    node.className = `message-card ${message.kind}`;
    const attachments = message.attachments?.length
      ? `<small>Attachments: ${message.attachments.map((item) => item.filename).join(", ")}</small>`
      : "";
    node.innerHTML = `
      <strong>${message.author_name}</strong>
      <small>${new Date(message.created_at).toLocaleString()} · ${message.kind}</small>
      <p>${message.body.replace(/\n/g, "<br>")}</p>
      ${attachments}
    `;
    container.appendChild(node);
  });
}

function renderTicketDetail(ticket, state) {
  $("#ticket-title").textContent = `#${ticket.number} ${ticket.subject}`;
  $("#ticket-status-chip").textContent = `${ticket.status}${ticket.overdue ? " · overdue" : ""}`;
  $("#ticket-meta").innerHTML = `
    <div><strong>Requester</strong><br>${ticket.requester.name}<br>${ticket.requester.email}</div>
    <div><strong>Team</strong><br>${ticket.team ? ticket.team.name : "Unassigned"}</div>
    <div><strong>Assignee</strong><br>${ticket.assignee ? ticket.assignee.name : "Nobody"}</div>
    <div><strong>SLA</strong><br>First due: ${ticket.first_response_due_at ? new Date(ticket.first_response_due_at).toLocaleString() : "n/a"}</div>
  `;
  $("#ticket-update-form [name=status]").value = ticket.status;
  $("#ticket-update-form [name=priority]").value = ticket.priority;
  $("#ticket-team").value = ticket.team?.id ?? "";
  $("#ticket-assignee").value = ticket.assignee?.id ?? "";
  renderMessages(ticket.messages, $("#ticket-messages"));
  state.activeTicketId = ticket.id;
}

function fillSelect(select, items, placeholder) {
  select.innerHTML = `<option value="">${placeholder}</option>`;
  items.forEach((item) => {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.name;
    select.appendChild(option);
  });
}

async function initIndex() {
  $("#logout-button")?.addEventListener("click", logout);
  $("#login-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = formToObject(event.currentTarget);
    await login(data.email, data.password);
  });
}

async function initStaff() {
  const state = { activeTicketId: null, teams: [], users: [] };
  const bootstrap = await fetchJSON("/data/bootstrap");
  fillSelect($("#ticket-team"), bootstrap.teams, "Any team");
  fillSelect($("#ticket-assignee"), bootstrap.users, "Any assignee");

  async function loadTickets() {
    const params = new URLSearchParams();
    const view = $("#queue-view").value;
    const search = $("#ticket-search").value.trim();
    if (view) params.set("view", view);
    if (search) params.set("search", search);
    const data = await fetchJSON(`/tickets?${params.toString()}`);
    renderTicketList(data.items, $("#ticket-list"), loadTicket, state.activeTicketId);
    if (!state.activeTicketId && data.items.length) {
      await loadTicket(data.items[0].id);
    }
  }

  async function loadTicket(ticketId) {
    const ticket = await fetchJSON(`/tickets/${ticketId}`);
    renderTicketDetail(ticket, state);
    renderTicketList((await fetchJSON(`/tickets?view=${$("#queue-view").value || ""}&search=${encodeURIComponent($("#ticket-search").value || "")}`)).items, $("#ticket-list"), loadTicket, state.activeTicketId);
  }

  $("#queue-view").addEventListener("change", loadTickets);
  $("#ticket-search").addEventListener("input", () => {
    window.clearTimeout(initStaff.searchDebounce);
    initStaff.searchDebounce = window.setTimeout(loadTickets, 250);
  });
  $("#ticket-update-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.activeTicketId) return;
    const payload = formToObject(event.currentTarget);
    payload.team_id = payload.team_id ? Number(payload.team_id) : null;
    payload.assignee_id = payload.assignee_id ? Number(payload.assignee_id) : null;
    await fetchJSON(`/tickets/${state.activeTicketId}`, { method: "PATCH", body: JSON.stringify(payload) });
    await loadTicket(state.activeTicketId);
  });
  $("#reply-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.activeTicketId) return;
    const form = new FormData(event.currentTarget);
    await fetchJSON(`/tickets/${state.activeTicketId}/reply`, { method: "POST", body: form });
    event.currentTarget.reset();
    await loadTicket(state.activeTicketId);
  });
  $("#note-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.activeTicketId) return;
    const form = new FormData(event.currentTarget);
    await fetchJSON(`/tickets/${state.activeTicketId}/note`, { method: "POST", body: form });
    event.currentTarget.reset();
    await loadTicket(state.activeTicketId);
  });
  $("#logout-button")?.addEventListener("click", logout);
  await loadTickets();
}

function renderSimpleList(items, container, render) {
  container.innerHTML = "";
  items.forEach((item) => {
    const node = document.createElement("div");
    node.className = "list-item";
    node.innerHTML = render(item);
    container.appendChild(node);
  });
}

async function initAdmin() {
  async function load() {
    const [teams, slas, automations, canned, summary] = await Promise.all([
      fetchJSON("/teams"),
      fetchJSON("/slas"),
      fetchJSON("/automations"),
      fetchJSON("/canned-replies"),
      fetchJSON("/reports/summary"),
    ]);
    renderSimpleList(teams.items, $("#team-list"), (team) => `<strong>${team.name}</strong><div>${team.description || ""}</div>`);
    renderSimpleList(slas.items, $("#sla-list"), (sla) => `<strong>${sla.name}</strong><div>First ${sla.first_response_minutes}m · Next ${sla.next_response_minutes}m · Resolution ${sla.resolution_minutes}m</div>`);
    renderSimpleList(automations.items, $("#automation-list"), (rule) => `<strong>${rule.name}</strong><div>${rule.event}</div><small>${JSON.stringify(rule.actions)}</small>`);
    renderSimpleList(canned.items, $("#canned-list"), (item) => `<strong>${item.title}</strong><p>${item.body_template}</p>`);
    $("#report-summary").innerHTML = `
      <div><strong>Open backlog</strong><br>${summary.open_backlog}</div>
      <div><strong>Closed tickets</strong><br>${summary.closed_tickets}</div>
      <div><strong>Overdue tickets</strong><br>${summary.overdue_tickets}</div>
      <div><strong>First response</strong><br>${summary.average_first_response_minutes} minutes</div>
      <div><strong>Resolution</strong><br>${summary.average_resolution_minutes} minutes</div>
    `;
  }

  $("#team-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await fetchJSON("/teams", { method: "POST", body: JSON.stringify(formToObject(event.currentTarget)) });
    event.currentTarget.reset();
    await load();
  });
  $("#sla-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = formToObject(event.currentTarget);
    payload.first_response_minutes = Number(payload.first_response_minutes || 60);
    payload.next_response_minutes = Number(payload.next_response_minutes || 240);
    payload.resolution_minutes = Number(payload.resolution_minutes || 480);
    await fetchJSON("/slas", { method: "POST", body: JSON.stringify(payload) });
    event.currentTarget.reset();
    await load();
  });
  $("#automation-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = formToObject(event.currentTarget);
    payload.conditions = payload.conditions ? JSON.parse(payload.conditions) : {};
    payload.actions = payload.actions ? JSON.parse(payload.actions) : {};
    await fetchJSON("/automations", { method: "POST", body: JSON.stringify(payload) });
    event.currentTarget.reset();
    await load();
  });
  $("#canned-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await fetchJSON("/canned-replies", { method: "POST", body: JSON.stringify(formToObject(event.currentTarget)) });
    event.currentTarget.reset();
    await load();
  });
  $("#logout-button")?.addEventListener("click", logout);
  await load();
}

async function initPortal() {
  const state = { activeTicketId: null };

  async function loadTickets() {
    try {
      const data = await fetchJSON("/portal/tickets");
      renderTicketList(data.items, $("#portal-ticket-list"), loadTicket, state.activeTicketId);
      if (!state.activeTicketId && data.items.length) {
        await loadTicket(data.items[0].id);
      }
    } catch (_) {
      $("#portal-ticket-list").innerHTML = `<div class="list-item">Sign in to view your ticket history.</div>`;
    }
  }

  async function loadTicket(ticketId) {
    const ticket = await fetchJSON(`/portal/tickets/${ticketId}`);
    state.activeTicketId = ticket.id;
    $("#portal-ticket-title").textContent = `#${ticket.number} ${ticket.subject}`;
    renderMessages(ticket.messages, $("#portal-ticket-detail"));
    await loadTickets();
  }

  $("#portal-login-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = formToObject(event.currentTarget);
    await login(data.email, data.password, "#portal-flash");
  });
  $("#portal-create-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const ticket = await fetchJSON("/portal/tickets", { method: "POST", body: data });
    showFlash("#portal-flash", `Created ticket #${ticket.number}`);
    event.currentTarget.reset();
    await loadTickets();
  });
  $("#portal-reply-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.activeTicketId) return;
    const data = new FormData(event.currentTarget);
    await fetchJSON(`/portal/tickets/${state.activeTicketId}/reply`, { method: "POST", body: data });
    event.currentTarget.reset();
    await loadTicket(state.activeTicketId);
  });
  $("#logout-button")?.addEventListener("click", logout);
  await loadTickets();
}

const boot = { index: initIndex, staff: initStaff, admin: initAdmin, portal: initPortal };
boot[page]?.().catch((error) => {
  console.error(error);
  showFlash("#login-flash", error.message, true);
  showFlash("#portal-flash", error.message, true);
});
