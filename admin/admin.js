(() => {
  "use strict";
  const STORAGE_KEY = "kvb-workspace-leads-v1";
  const STATUSES = ["New", "Contacted", "In progress", "Completed", "On hold"];
  const $ = (id) => document.getElementById(id);
  let leads = loadLeads();
  let toastTimer;

  function loadLeads() {
    try {
      const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(value) ? value.filter((item) => item && typeof item.id === "string") : [];
    } catch {
      return [];
    }
  }

  function saveLeads() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(leads));
      return true;
    } catch {
      showToast("Could not save. Browser storage may be full or disabled.");
      return false;
    }
  }

  function escapeCsv(value) {
    return '"' + String(value ?? "").replace(/"/g, '""') + '"';
  }

  function showToast(message) {
    const node = $("toast");
    node.textContent = message;
    node.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => node.classList.remove("show"), 2600);
  }

  function statusClass(status) {
    return status === "Completed" ? "completed" : status === "In progress" ? "in-progress" : status === "On hold" ? "on-hold" : "";
  }

  function makeCell(text) {
    const cell = document.createElement("td");
    cell.textContent = text || "—";
    return cell;
  }

  function makeStatus(status) {
    const cell = document.createElement("td");
    const pill = document.createElement("span");
    pill.className = "status " + statusClass(status);
    pill.textContent = status;
    cell.append(pill);
    return cell;
  }

  function addActionButton(label, action, id, extraClass) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.dataset.action = action;
    button.dataset.id = id;
    if (extraClass) button.className = extraClass;
    return button;
  }

  function renderTable(target, items, compact) {
    const body = $(target);
    body.replaceChildren();
    items.forEach((lead) => {
      const row = document.createElement("tr");
      row.append(makeCell(lead.name));
      if (!compact) row.append(makeCell(lead.phone));
      row.append(makeCell(lead.service));
      row.append(makeCell(new Date(lead.createdAt).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })));
      row.append(makeStatus(lead.status));
      const actions = document.createElement("td");
      const group = document.createElement("div");
      group.className = "row-actions";
      group.append(addActionButton("Edit", "edit", lead.id));
      if (!compact) group.append(addActionButton("Delete", "delete", lead.id, "delete"));
      actions.append(group);
      row.append(actions);
      body.append(row);
    });
  }

  function render() {
    const total = leads.length;
    const count = (status) => leads.filter((lead) => lead.status === status).length;
    $("statTotal").textContent = String(total);
    $("statNew").textContent = String(count("New"));
    $("statProgress").textContent = String(count("In progress") + count("Contacted"));
    $("statDone").textContent = String(count("Completed"));
    $("navLeadCount").textContent = String(total);

    const pipeline = $("pipeline");
    pipeline.replaceChildren();
    STATUSES.forEach((status) => {
      const amount = count(status);
      const row = document.createElement("div");
      row.className = "pipeline-row";
      const label = document.createElement("label");
      label.textContent = status;
      const track = document.createElement("div");
      track.className = "pipeline-track";
      const fill = document.createElement("div");
      fill.className = "pipeline-fill";
      fill.style.width = (total ? (amount / total) * 100 : 0) + "%";
      track.append(fill);
      const number = document.createElement("strong");
      number.textContent = String(amount);
      row.append(label, track, number);
      pipeline.append(row);
    });

    const recent = [...leads].sort((a, b) => b.createdAt.localeCompare(a.createdAt)).slice(0, 5);
    renderTable("recentRows", recent, true);
    $("recentEmpty").style.display = recent.length ? "none" : "block";

    const query = $("leadSearch").value.trim().toLowerCase();
    const status = $("statusFilter").value;
    const service = $("serviceFilter").value;
    const filtered = [...leads].filter((lead) => {
      const matchesText = [lead.name, lead.phone, lead.service].some((value) => String(value).toLowerCase().includes(query));
      return matchesText && (status === "all" || lead.status === status) && (service === "all" || lead.service === service);
    }).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    renderTable("leadRows", filtered, false);
    $("leadEmpty").style.display = filtered.length ? "none" : "block";
  }

  function openDialog(lead) {
    $("leadForm").reset();
    $("formMessage").textContent = "";
    $("leadId").value = lead ? lead.id : "";
    $("dialogTitle").textContent = lead ? "Update enquiry" : "Add enquiry";
    $("leadName").value = lead ? lead.name : "";
    $("leadPhone").value = lead ? lead.phone : "";
    $("leadService").value = lead ? lead.service : "";
    $("leadStatus").value = lead ? lead.status : "New";
    $("leadFollowup").value = lead ? lead.followup : "";
    $("leadNotes").value = lead ? lead.notes : "";
    $("leadDialog").showModal();
    $("leadName").focus();
  }

  function closeDialog() {
    $("leadDialog").close();
  }

  function saveLead(event) {
    event.preventDefault();
    const name = $("leadName").value.trim();
    const phone = $("leadPhone").value.trim();
    const service = $("leadService").value;
    const status = $("leadStatus").value;
    if (!name || !phone || !service || !STATUSES.includes(status)) {
      $("formMessage").textContent = "Complete the required fields before saving.";
      return;
    }
    if (!/^[+0-9()\s-]{7,18}$/.test(phone)) {
      $("formMessage").textContent = "Enter a valid phone number.";
      return;
    }
    const existingId = $("leadId").value;
    const previous = leads.find((lead) => lead.id === existingId);
    const record = {
      id: existingId || (window.crypto && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)),
      name, phone, service, status,
      followup: $("leadFollowup").value,
      notes: $("leadNotes").value.trim(),
      createdAt: previous ? previous.createdAt : new Date().toISOString(),
      updatedAt: new Date().toISOString()
    };
    if (previous) leads = leads.map((lead) => lead.id === existingId ? record : lead);
    else leads.push(record);
    if (saveLeads()) {
      closeDialog();
      render();
      showToast(previous ? "Enquiry updated." : "Enquiry saved on this device.");
    }
  }

  function exportCsv() {
    const headers = ["Name", "Phone", "Service", "Status", "Follow-up", "Notes", "Created"];
    const rows = leads.map((lead) => [lead.name, lead.phone, lead.service, lead.status, lead.followup, lead.notes, lead.createdAt]);
    const csv = [headers, ...rows].map((row) => row.map(escapeCsv).join(",")).join("\r\n");
    const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "kvb-enquiries-" + new Date().toISOString().slice(0, 10) + ".csv";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showToast("CSV export prepared.");
  }

  function switchView(view) {
    document.querySelectorAll(".view").forEach((node) => node.classList.toggle("active", node.id === "view-" + view));
    document.querySelectorAll(".nav-item").forEach((node) => node.classList.toggle("active", node.dataset.view === view));
    $("pageTitle").textContent = view === "leads" ? "Enquiries" : view === "services" ? "Services" : "Overview";
    $("sidebar").classList.remove("open");
    $("menuToggle").setAttribute("aria-expanded", "false");
    if (view === "leads") render();
  }

  document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
  document.querySelectorAll("[data-open-view]").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.openView)));
  ["addLeadTop", "addLeadQuick", "addLeadList"].forEach((id) => $(id).addEventListener("click", () => openDialog(null)));
  ["exportQuick", "exportLeads"].forEach((id) => $(id).addEventListener("click", exportCsv));
  ["leadSearch", "statusFilter", "serviceFilter"].forEach((id) => $(id).addEventListener("input", render));
  $("leadForm").addEventListener("submit", saveLead);
  $("closeDialog").addEventListener("click", closeDialog);
  $("cancelDialog").addEventListener("click", closeDialog);
  $("menuToggle").addEventListener("click", () => {
    const opened = $("sidebar").classList.toggle("open");
    $("menuToggle").setAttribute("aria-expanded", String(opened));
  });
  $("recentRows").addEventListener("click", handleRowAction);
  $("leadRows").addEventListener("click", handleRowAction);

  function handleRowAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const lead = leads.find((item) => item.id === button.dataset.id);
    if (!lead) return;
    if (button.dataset.action === "edit") openDialog(lead);
    if (button.dataset.action === "delete" && window.confirm("Delete this enquiry from this browser?")) {
      leads = leads.filter((item) => item.id !== lead.id);
      if (saveLeads()) {
        render();
        showToast("Enquiry deleted.");
      }
    }
  }

  $("todayLabel").textContent = new Date().toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  $("year").textContent = String(new Date().getFullYear());
  render();
})();