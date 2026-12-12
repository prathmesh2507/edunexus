const root = document.querySelector("#root");
const navItems = [
  ["overview", "Overview", "◫"],
  ["institutions", "Institutions", "▦"],
  ["onboarding", "Onboarding", "↗"],
  ["licenses", "Licenses", "◇"],
  ["subscriptions", "Subscriptions", "▤"],
  ["deployments", "Deployments", "⌁"],
  ["releases", "Software releases", "⬡"],
  ["updates", "Update management", "⟳"],
  ["support", "Support center", "✉"],
  ["users", "Platform users", "♙"],
  ["audit", "Audit logs", "≡"],
  ["notifications", "Notifications", "♧"],
  ["settings", "Security & settings", "⚙"],
];
const labels = Object.fromEntries(navItems);
let token = null;
let currentUser = null;
let currentPage = "overview";
let tablePage = 1;
let toastTimer;

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const titleCase = (value) => String(value || "").replaceAll("_", " ");

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api/v1${path}`, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    if (response.status === 401 && token) logout(false);
    throw new Error(payload?.error || `Request failed (${response.status})`);
  }
  return payload;
}

function toast(message, error = false) {
  document.querySelector(".toast")?.remove();
  const node = document.createElement("div");
  node.className = "toast";
  node.style.background = error ? "#8f2632" : "";
  node.textContent = message;
  document.body.append(node);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.remove(), 4200);
}

function renderLogin(error = "") {
  root.innerHTML = `
    <div class="login-shell"><section class="login-card">
      <div class="brand"><span class="brand-mark">E</span><span>EduNexus <span class="subtle">Platform</span></span></div>
      <h1>Platform sign in</h1><p>Use your platform staff account and second factor.</p>
      <form id="login-form">
        <label class="field">Work email<input name="email" type="email" autocomplete="username" required></label>
        <label class="field">Password<input name="password" type="password" autocomplete="current-password" required></label>
        <label class="field">Authenticator code<input name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" placeholder="6-digit code"></label>
        <details><summary>Use a recovery code instead</summary><label class="field">Recovery code<input name="recovery_code" autocomplete="off"></label></details>
        <p class="error">${escapeHtml(error)}</p><button class="button" type="submit">Sign in securely</button>
      </form>
      <p class="subtle">The Super Admin control plane has its own identity and database. It cannot sign in using an institution account.</p>
    </section></div>`;
  root.querySelector("#login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const result = await api("/auth/login", { method: "POST", body: JSON.stringify(form) });
      token = result.access_token;
      currentUser = result.user;
      await renderApp("overview");
    } catch (error) {
      renderLogin(error.message);
    }
  });
}

function shell(page) {
  currentPage = page;
  root.innerHTML = `
    <div class="app-shell">
      <aside class="sidebar" id="sidebar">
        <div class="brand"><span class="brand-mark">E</span><span>EduNexus<br><small style="font-weight:500;color:#aab8b2">PLATFORM</small></span></div>
        <div class="nav-caption">Command center</div>
        <nav class="nav">${navItems.map(([id, label, icon]) => `<button data-nav="${id}" class="${page === id ? "active" : ""}"><span class="icon">${icon}</span>${label}</button>`).join("")}</nav>
        <div class="sidebar-foot">Independent control plane<br><strong>${escapeHtml(currentUser?.role || "")}</strong></div>
      </aside>
      <section class="main">
        <header class="topbar">
          <div class="top-actions"><button class="mobile-menu" id="menu-toggle" aria-label="Open navigation">☰</button><div class="breadcrumbs">Platform <span class="subtle">/</span> ${escapeHtml(labels[page])}</div></div>
          <div class="top-actions"><button data-go="notifications" title="Notifications">♧</button><div class="user-chip"><span class="avatar">${escapeHtml((currentUser?.full_name || "P").slice(0, 1).toUpperCase())}</span><span class="user-name">${escapeHtml(currentUser?.full_name || "")}</span></div><button id="logout">Sign out</button></div>
        </header>
        <main class="content" id="view"><div class="loading">Loading platform data…</div></main>
      </section>
    </div>`;
  root.querySelectorAll("[data-nav]").forEach((button) => button.addEventListener("click", () => renderApp(button.dataset.nav)));
  root.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => renderApp(button.dataset.go)));
  root.querySelector("#menu-toggle").addEventListener("click", () => root.querySelector("#sidebar").classList.toggle("open"));
  root.querySelector("#logout").addEventListener("click", () => logout(true));
}

async function logout(callApi = true) {
  if (callApi && token) {
    try { await api("/auth/logout", { method: "POST" }); } catch { /* local sign-out remains available */ }
  }
  token = null;
  currentUser = null;
  renderLogin();
}

function heading(title, description, action = "") {
  return `<div class="page-heading"><div><h1>${escapeHtml(title)}</h1><p>${escapeHtml(description)}</p></div>${action}</div>`;
}
function button(text, action, id, type = "secondary") {
  return `<button class="button ${type} small" data-action="${escapeHtml(action)}" data-id="${escapeHtml(id)}">${escapeHtml(text)}</button>`;
}
function statusBadge(value) {
  return `<span class="badge ${escapeHtml(value)}">${escapeHtml(titleCase(value || "unknown"))}</span>`;
}
function table(headers, rows, emptyText = "No records yet.") {
  if (!rows.length) return `<div class="empty"><strong>Nothing to show yet</strong>${escapeHtml(emptyText)}</div>`;
  return `<div class="table-wrap"><table><thead><tr>${headers.map((header) => `<th>${escapeHtml(header)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
}
function rowCells(values) {
  return `<tr>${values.map((value) => `<td>${value}</td>`).join("")}</tr>`;
}
function panel(title, body, extra = "") {
  return `<section class="panel"><div class="panel-head"><h2>${escapeHtml(title)}</h2>${extra}</div>${body}</section>`;
}
function formField(label, name, type = "text", required = false, wide = false, placeholder = "") {
  const wideClass = wide ? "wide" : "";
  return `<label class="field ${wideClass}">${escapeHtml(label)}<input name="${escapeHtml(name)}" type="${type}" ${required ? "required" : ""} placeholder="${escapeHtml(placeholder)}"></label>`;
}
function selectField(label, name, options, required = false, wide = false) {
  return `<label class="field ${wide ? "wide" : ""}">${escapeHtml(label)}<select name="${escapeHtml(name)}" ${required ? "required" : ""}><option value="">Choose…</option>${options.map(([value, name]) => `<option value="${escapeHtml(value)}">${escapeHtml(name)}</option>`).join("")}</select></label>`;
}
function jsonField(label, name, defaultValue, wide = false) {
  return `<label class="field ${wide ? "wide" : ""}">${escapeHtml(label)}<textarea name="${escapeHtml(name)}">${escapeHtml(JSON.stringify(defaultValue))}</textarea></label>`;
}
function form(id, fields, submit, label = "Save") {
  return `<form class="panel-body form-grid" data-form="${escapeHtml(id)}">${fields}<div class="wide form-actions"><button class="button" type="submit">${escapeHtml(label)}</button></div></form>`;
}

async function getList(path) {
  const result = await api(`${path}${path.includes("?") ? "&" : "?"}page=${tablePage}&per_page=20`);
  return Array.isArray(result) ? { items: result, pagination: { page: 1, pages: 1, total: result.length } } : result;
}

async function renderApp(page) {
  if (!token) return renderLogin();
  shell(page);
  const view = document.querySelector("#view");
  try {
    if (page === "overview") return await renderDashboard(view);
    if (page === "institutions") return await renderInstitutions(view);
    if (page === "onboarding") return await renderOnboarding(view);
    if (page === "licenses") return await renderLicenses(view);
    if (page === "subscriptions") return await renderPlans(view);
    if (page === "deployments") return await renderDeployments(view);
    if (page === "releases") return await renderReleases(view);
    if (page === "updates") return await renderUpdates(view);
    if (page === "support") return await renderSupport(view);
    if (page === "users") return await renderUsers(view);
    if (page === "audit") return await renderAudit(view);
    if (page === "notifications") return await renderNotifications(view);
    if (page === "settings") return renderSettings(view);
    view.innerHTML = heading("Not found", "This platform section is not available.");
  } catch (error) {
    view.innerHTML = `${heading(labels[page] || "Platform", "The request could not be completed.")}${panel("Unable to load data", `<div class="panel-body"><p class="notice error">${escapeHtml(error.message)}</p><button class="button secondary" id="retry">Retry</button></div>`)}`;
    view.querySelector("#retry")?.addEventListener("click", () => renderApp(page));
  }
}

async function renderDashboard(view) {
  const data = await api("/dashboard/overview");
  const metrics = [
    ["Institutions", "total_institutions"], ["Active institutions", "active_institutions"],
    ["Suspended", "suspended_institutions"], ["Archived", "archived_institutions"],
    ["Active licenses", "active_licenses"], ["Expiring in 30 days", "expiring_licenses"],
    ["Expired licenses", "expired_licenses"], ["Deployments", "registered_deployments"],
    ["Healthy deployments", "healthy_deployments"], ["Unhealthy deployments", "unhealthy_deployments"],
    ["Pending support", "pending_support_tickets"], ["Available releases", "available_releases"],
  ];
  const recentRows = data.recent_institutions.map((item) => rowCells([
    `<strong>${escapeHtml(item.name)}</strong><br><span class="subtle">${escapeHtml(item.institution_code)}</span>`,
    escapeHtml(item.official_email), statusBadge(item.status), escapeHtml(new Date(item.created_at).toLocaleDateString()),
  ]));
  const activityRows = data.recent_activity.map((item) => rowCells([
    `<strong>${escapeHtml(titleCase(item.action))}</strong>`,
    `${escapeHtml(item.resource_type)} ${escapeHtml(item.resource_id || "")}`,
    statusBadge(item.result), escapeHtml(new Date(item.created_at).toLocaleString()),
  ]));
  const bars = metrics.slice(0, 6).map(([name, key]) => {
    const max = Math.max(1, ...metrics.map(([, metric]) => data.metrics[metric] || 0));
    const amount = data.metrics[key] || 0;
    const heightClass = Math.max(10, Math.ceil(amount / max * 10) * 10);
    return `<div class="bar bar-${heightClass}" title="${escapeHtml(name)}: ${amount}"><span>${escapeHtml(name.split(" ")[0])}</span></div>`;
  }).join("");
  view.innerHTML = `${heading("Platform overview", "Operational view of institution registrations, licenses, deployments and support.")}<section class="metric-grid">${metrics.map(([label, key]) => `<article class="metric"><div class="metric-label">${escapeHtml(label)}</div><div class="metric-value">${Number(data.metrics[key] || 0).toLocaleString()}</div><div class="metric-foot">Live platform data</div></article>`).join("")}</section><div class="columns"><div>${panel("Recent registrations", table(["Institution", "Official email", "Status", "Registered"], recentRows, "New institution registrations will appear here."))}${panel("Recent administrative activity", table(["Action", "Resource", "Result", "Time"], activityRows, "Administrative events will appear here."))}</div><div>${panel("Registration and license totals", `<div class="panel-body"><div class="chart">${bars}</div><p class="subtle" style="margin-top:30px">Counts are sourced directly from the control-plane database; no sample values are used.</p></div>`)}${panel("Independent deployment model", `<div class="panel-body"><p class="notice">Each institution owns its own application, academic database, storage and backups. This portal stores permitted operational metadata only.</p></div>`)}</div></div>`;
}

async function renderInstitutions(view) {
  const filters = new URLSearchParams();
  filters.set("q", view.dataset.search || "");
  if (view.dataset.status) filters.set("status", view.dataset.status);
  filters.set("page", String(tablePage));
  filters.set("per_page", "20");
  const result = await api(`/institutions?${filters.toString()}`);
  const rows = result.items.map((row) => rowCells([
    `<strong>${escapeHtml(row.name)}</strong><br><span class="subtle">${escapeHtml(row.institution_code)}</span>`,
    escapeHtml(row.official_email), escapeHtml(row.institution_type), statusBadge(row.status),
    escapeHtml(new Date(row.created_at).toLocaleDateString()),
    `<div class="actions">${row.status === "suspended" ? button("Reactivate", "institution-reactivate", row.id) : button("Suspend", "institution-suspend", row.id)}${row.status === "archived" ? button("Restore", "institution-restore", row.id) : button("Archive", "institution-archive", row.id, "danger")}</div>`,
  ]));
  view.innerHTML = `${heading("Institutions", "Register and manage independent institutional installations.")}${panel("Register institution", form("institution-create", `${formField("Institution code", "institution_code", "text", true)}${formField("Institution name", "name", "text", true)}${formField("Institution type", "institution_type", "text", true)}${formField("Official email", "official_email", "email", true)}${formField("Contact person", "contact_person")}${formField("Phone", "phone")}${formField("Country", "country")}${formField("Website", "website", "url")}${formField("Address", "address", "text", false, true)}${formField("Notes", "notes", "text", false, true)}`, "institution-create", "Create institution"))}${panel("Institution registry", `<div class="panel-body"><div class="toolbar"><input id="table-search" placeholder="Search name, code or email"><select id="institution-status"><option value="">All statuses</option><option>pending</option><option>active</option><option>suspended</option><option>inactive</option><option>archived</option></select></div>${table(["Institution", "Official email", "Type", "Status", "Registered", "Actions"], rows, "Use the registration form to add an institution.")}<div class="pagination"><span>${result.pagination.total} institutions</span><span>Page ${result.pagination.page} of ${result.pagination.pages}</span></div></div>`)}`;
  bindForms();
  bindActions();
  view.querySelector("#table-search").addEventListener("change", (event) => {
    view.dataset.search = event.target.value;
    renderApp("institutions");
  });
  view.querySelector("#institution-status").addEventListener("change", (event) => {
    view.dataset.status = event.target.value;
    renderApp("institutions");
  });
}

async function renderOnboarding(view) {
  const institutions = await api("/institutions?per_page=100");
  const choices = institutions.items.map((row) => [row.id, `${row.institution_code} — ${row.name}`]);
  view.innerHTML = `${heading("Institution onboarding", "Save onboarding progress without collecting institutional credentials.")}${panel("Guided setup", `<div class="panel-body"><div class="notice warning">Never enter database URLs, passwords, private keys or student information in this wizard. The institution creates its own administrator account.</div></div>${form("onboarding-save", `${selectField("Institution", "institution_id", choices, true, true)}${selectField("Step", "step", [[1,"1 · Institution details"],[2,"2 · Deployment metadata"],[3,"3 · Subscription"],[4,"4 · License issuance"],[5,"5 · Administrator handover"],[6,"6 · Activation"]], true)}${jsonField("Step data (JSON)", "step_data", {}, true)}`, "onboarding-save", "Save progress")}`)}${panel("Activation requirements", `<div class="panel-body"><p class="subtle">The deployment URL and installation ID are operational metadata only. Activation must follow successful local license verification and institution-controlled setup.</p></div>`)}`;
  bindForms();
}

async function renderLicenses(view) {
  const [licenseResult, institutions, plans] = await Promise.all([getList("/licenses"), api("/institutions?per_page=100"), api("/plans")]);
  const rows = licenseResult.items.map((row) => rowCells([
    `<strong>${escapeHtml(row.license_id)}</strong>`,
    escapeHtml(institutions.items.find((item) => item.id === row.institution_id)?.name || row.institution_id),
    escapeHtml(plans.find((item) => item.id === row.plan_id)?.name || "—"),
    statusBadge(row.status), escapeHtml(row.expires_on),
    `<div class="actions">${button("Download JSON", "license-download", row.id)}${button("Renew", "license-renew", row.id)}${button("Revoke", "license-revoke", row.id, "danger")}</div>`,
  ]));
  view.innerHTML = `${heading("Licenses", "Issue and manage licenses signed with the configured Ed25519 platform key.")}${panel("Issue license", form("license-issue", `${selectField("Institution", "institution_id", institutions.items.map((row) => [row.id, `${row.institution_code} — ${row.name}`]), true)}${selectField("Subscription plan", "plan_id", plans.map((row) => [row.id, row.name]), true)}${formField("Expiry date", "expires_on", "date", true)}${formField("Student limit", "student_limit", "number", true)}${formField("Grace days", "grace_days", "number")}${formField("Enabled modules (comma-separated)", "enabled_modules", "text", false, true, "core,attendance,library")}`, "license-issue", "Sign and issue"))}${panel("License history", table(["License ID", "Institution", "Plan", "Status", "Expires", "Actions"], rows, "Issued licenses will appear here."))}`;
  bindForms();
  bindActions();
}

async function renderPlans(view) {
  const plans = await api("/plans");
  const rows = plans.map((plan) => rowCells([
    `<strong>${escapeHtml(plan.name)}</strong><br><span class="subtle">${escapeHtml(plan.code)}</span>`,
    escapeHtml(plan.billing_period), escapeHtml(String(plan.limits?.students ?? "—")),
    escapeHtml((plan.modules || []).join(", ")), statusBadge(plan.is_active ? "active" : "inactive"),
    button(plan.is_active ? "Deactivate" : "Activate", "plan-toggle", plan.id),
  ]));
  view.innerHTML = `${heading("Subscriptions & plans", "Configure plan metadata and entitlements. Prices are metadata only; no payment processing is enabled.")}${panel("Create plan", form("plan-create", `${formField("Plan code", "code", "text", true)}${formField("Plan name", "name", "text", true)}${formField("Billing period", "billing_period", "text", false, false, "annual")}${formField("License duration (days)", "license_duration_days", "number", true)}${formField("Support level", "support_level")}${jsonField("Price metadata", "price_metadata", {currency:"", amount:""})}${jsonField("Limits", "limits", {students:500, teachers:null})}${jsonField("Enabled modules", "modules", ["core"])}${formField("Description", "description", "text", false, true)}`, "plan-create", "Create plan"))}${panel("Available plans", table(["Plan", "Billing", "Student limit", "Modules", "Status", "Action"], rows, "No subscription plans configured."))}`;
  bindForms();
  bindActions();
}

async function renderDeployments(view) {
  const [result, institutions] = await Promise.all([getList("/deployments"), api("/institutions?per_page=100")]);
  const rows = result.items.map((row) => rowCells([
    `<strong>${escapeHtml(row.installation_id)}</strong><br><span class="subtle">${escapeHtml(institutions.items.find((item) => item.id === row.institution_id)?.name || "")}</span>`,
    escapeHtml(row.deployment_type), escapeHtml(row.software_version || "—"), statusBadge(row.health_status),
    escapeHtml(row.last_heartbeat_at ? new Date(row.last_heartbeat_at).toLocaleString() : "No heartbeat"),
    `${escapeHtml(row.update_mode)}${row.telemetry_enabled ? " · telemetry on" : " · telemetry off"}`,
    button("Revoke", "deployment-revoke", row.id, "danger"),
  ]));
  view.innerHTML = `${heading("Deployments", "Register installations and view opt-in operational health metadata.")}${panel("Register deployment", form("deployment-create", `${selectField("Institution", "institution_id", institutions.items.map((row) => [row.id, `${row.institution_code} — ${row.name}`]), true)}${formField("Installation ID", "installation_id", "text", true)}${formField("Deployment type", "deployment_type", "text", true, false, "self_hosted")}${formField("Application URL", "application_url", "url")}${formField("Software version", "software_version")}${formField("Environment", "environment", "text", true, false, "production")}${selectField("Telemetry consent", "telemetry_enabled", [["false","Disabled"],["true","Institution opted in"]], true)}`, "deployment-create", "Register deployment"))}${panel("Deployment registry", table(["Installation", "Type", "Version", "Health", "Last heartbeat", "Update / telemetry", "Action"], rows, "No deployments registered."))}`;
  bindForms();
  bindActions();
}

async function renderReleases(view) {
  const result = await getList("/releases");
  const rows = result.items.map((release) => rowCells([
    `<strong>${escapeHtml(release.version)}</strong>`,
    escapeHtml(release.artifact_filename), `${escapeHtml(release.artifact_sha256.slice(0, 16))}…`,
    statusBadge(release.status), release.is_security_update ? "Security" : "Standard",
    release.requires_migration ? "Migration required" : "No migration",
    release.status === "draft" ? button("Publish", "release-publish", release.id) : "—",
  ]));
  view.innerHTML = `${heading("Software releases", "Upload and publish releases only after manifest signing and checksum verification.")}${panel("Create signed release", `<form class="panel-body form-grid" data-form="release-create">${formField("Semantic version", "version", "text", true, false, "1.2.0")}${formField("Artifact", "artifact", "file", true)}${formField("Compatibility JSON", "compatibility", "text", false, false, "{}")}${selectField("Security update", "is_security_update", [["false","No"],["true","Yes"]], true)}${selectField("Requires migration", "requires_migration", [["false","No"],["true","Yes"]], true)}<label class="field wide">Release notes<textarea name="release_notes" required></textarea></label><div class="wide form-actions"><button class="button">Sign release</button></div></form>`, `<div class="panel-body notice warning">The private release signing key must be mounted as a secret in the control-plane environment.</div>`)}${panel("Release registry", table(["Version", "Artifact", "SHA-256", "Status", "Type", "Migration", "Action"], rows, "No releases created."))}`;
  bindForms();
  bindActions();
}

async function renderUpdates(view) {
  const [jobs, deployments, releases] = await Promise.all([api("/updates"), api("/deployments?per_page=100"), getList("/releases")]);
  const rows = jobs.map((job) => rowCells([
    escapeHtml(job.id.slice(0, 8)), escapeHtml(deployments.items.find((item) => item.id === job.deployment_id)?.installation_id || job.deployment_id),
    escapeHtml(releases.items.find((item) => item.id === job.release_id)?.version || job.release_id), escapeHtml(job.mode),
    statusBadge(job.status), job.scheduled_for ? escapeHtml(new Date(job.scheduled_for).toLocaleString()) : "—",
  ]));
  const publishedReleases = releases.items.filter((release) => release.status === "published");
  view.innerHTML = `${heading("Update management", "Set an institution-approved pull update mode. The control plane never runs remote commands or touches institution databases.")}${panel("Update policies", form("update-policy", `${selectField("Deployment", "deployment_id", deployments.items.map((item) => [item.id, item.installation_id]), true)}${selectField("Mode", "mode", [["manual","Manual approval"],["scheduled","Scheduled"],["automatic","Opt-in automatic"]], true)}${formField("Approved update window", "update_window", "text", false, true, "Sunday 02:00-04:00 UTC")}`, "update-policy", "Save policy"))}${panel("Prepare update job", form("update-job", `${selectField("Deployment", "deployment_id", deployments.items.map((item) => [item.id, item.installation_id]), true)}${selectField("Published release", "release_id", publishedReleases.map((item) => [item.id, item.version]), true)}${formField("Scheduled time (required for scheduled mode)", "scheduled_for", "datetime-local")}`, "update-job", "Prepare update"))}${panel("Pending and recent jobs", table(["Job", "Installation", "Release", "Mode", "Status", "Scheduled"], rows, "No update jobs have been created."))}${panel("Update safety", `<div class="panel-body"><p class="notice warning">An institution-side update agent must verify the signed manifest and artifact, confirm backup and migration policy, install locally, health-check, and report status. This portal only provides signed release data and policy metadata.</p></div>`)}`;
  bindForms();
  bindActions();
}

async function renderSupport(view) {
  const [result, institutions, users] = await Promise.all([getList("/support/tickets"), api("/institutions?per_page=100"), api("/platform-users").catch(() => [])]);
  const rows = result.items.map((ticket) => rowCells([
    `<strong>${escapeHtml(ticket.ticket_code)}</strong><br>${escapeHtml(ticket.subject)}`,
    escapeHtml(institutions.items.find((item) => item.id === ticket.institution_id)?.name || ""),
    escapeHtml(ticket.priority), statusBadge(ticket.status),
    escapeHtml(users.find((user) => user.id === ticket.assigned_user_id)?.full_name || "Unassigned"),
    `<div class="actions">${button("Resolve", "ticket-resolve", ticket.id)}${button("Close", "ticket-close", ticket.id, "danger")}</div>`,
  ]));
  view.innerHTML = `${heading("Support center", "Manage platform support requests without access to institution academic systems.")}${panel("Create support ticket", form("ticket-create", `${selectField("Institution", "institution_id", institutions.items.map((row) => [row.id, row.name]), true)}${formField("Subject", "subject", "text", true)}${selectField("Priority", "priority", [["low","Low"],["normal","Normal"],["high","High"],["urgent","Urgent"]], true)}${formField("Category", "category", "text", false, false, "general")}<label class="field wide">Description<textarea name="description" required></textarea></label>`, "ticket-create", "Create ticket"))}${panel("Ticket queue", table(["Ticket", "Institution", "Priority", "Status", "Assigned", "Actions"], rows, "No support tickets."))}`;
  bindForms();
  bindActions();
}

async function renderUsers(view) {
  const [users, roles] = await Promise.all([api("/platform-users"), api("/platform-roles")]);
  const rows = users.map((user) => rowCells([
    `<strong>${escapeHtml(user.full_name)}</strong><br>${escapeHtml(user.email)}`,
    escapeHtml(titleCase(user.role)), statusBadge(user.is_active ? "active" : "inactive"),
    escapeHtml(user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "Never"),
    button(user.is_active ? "Deactivate" : "Activate", "user-toggle", user.id),
  ]));
  const roleRows = roles.map((role) => rowCells([
    `<strong>${escapeHtml(role.name)}</strong><br><span class="subtle">${escapeHtml(role.code)}</span>`,
    escapeHtml(role.permissions.join(", ")),
    role.code === "SUPER_MANAGER" ? "Immutable" : button("Edit permissions", "role-edit", role.code),
  ]));
  view.innerHTML = `${heading("Platform users", "Platform identities are entirely separate from institution Manager and Admin accounts.")}${panel("Create platform staff", form("user-create", `${formField("Full name", "full_name", "text", true)}${formField("Email", "email", "email", true)}${formField("Initial password (14+ chars)", "password", "password", true)}${selectField("Role", "role", roles.map((role) => [role.code, role.name]), true)}`, "user-create", "Create staff account"))}${panel("Permission assignments", table(["System role", "Permissions", "Action"], roleRows, "No roles configured."))}${panel("Staff directory", table(["Platform user", "Role", "Status", "Last login", "Action"], rows, "No platform staff."))}<div class="notice warning">New-user TOTP setup and recovery codes are shown once after creation. Deliver them through a secure channel and do not save or share the response.</div>`;
  bindForms();
  bindActions();
}

async function renderAudit(view) {
  const result = await getList("/audit-logs");
  const rows = result.items.map((item) => rowCells([
    `<strong>${escapeHtml(titleCase(item.action))}</strong><br><span class="subtle">${escapeHtml(item.actor_role || "system")}</span>`,
    `${escapeHtml(item.resource_type)} · ${escapeHtml(item.resource_id || "—")}`,
    statusBadge(item.result), escapeHtml(item.ip_address || "—"),
    escapeHtml(new Date(item.created_at).toLocaleString()),
  ]));
  view.innerHTML = `${heading("Audit logs", "Append-only record of sensitive platform operations. Secrets are excluded.")}${panel("Administrative activity", table(["Action / actor", "Resource", "Result", "IP", "Timestamp"], rows, "No platform audit events."))}`;
}

async function renderNotifications(view) {
  const notifications = await api("/notifications");
  const rows = notifications.map((item) => rowCells([
    `<strong>${escapeHtml(item.title)}</strong><br>${escapeHtml(item.body)}`,
    statusBadge(item.category), escapeHtml(new Date(item.created_at).toLocaleString()),
    item.read_at ? "Read" : button("Mark read", "notification-read", item.id),
  ]));
  view.innerHTML = `${heading("Notifications", "Platform notifications. Email delivery is not configured in this deployment.")}${panel("Notification history", table(["Notification", "Category", "Created", "Status"], rows, "No notifications."))}`;
  bindActions();
}

function renderSettings(view) {
  view.innerHTML = `${heading("Security & settings", "Control-plane deployment security posture and available integration boundaries.")}${panel("Isolation", `<div class="panel-body"><p class="notice">The platform uses an independent PostgreSQL database and user namespace. No institution database URLs or academic records are stored in the platform schema.</p><p class="subtle">Access is bearer-token based with a 15-minute expiry, persisted session revocation, per-route RBAC, MFA-required login, one-time recovery codes, rate limiting, and security headers.</p></div>`)}${panel("External integrations", `<div class="panel-body"><p>Operational telemetry: <strong>disabled by default</strong>. It requires both global deployment enablement and institution-level opt-in.</p><p>Email notifications: <strong>not configured</strong>. No messages are claimed as delivered.</p><p>Payment processing: <strong>not implemented</strong>. Plan prices are descriptive metadata only.</p><p>Automatic software installation: <strong>not implemented</strong>. Signed pull manifests and artifacts are available for an institution-side agent.</p></div>`)}`;
}

function bindForms() {
  document.querySelectorAll("[data-form]").forEach((formNode) => {
    formNode.addEventListener("submit", async (event) => {
      event.preventDefault();
      const formData = new FormData(formNode);
      const kind = formNode.dataset.form;
      try {
        if (kind === "release-create") {
          const body = new FormData(formNode);
          await api("/releases", { method: "POST", body });
          toast("Signed release created");
        } else {
          const values = Object.fromEntries(formData);
          if (kind === "institution-create") await api("/institutions", { method: "POST", body: JSON.stringify(values) });
          if (kind === "license-issue") {
            values.student_limit = Number(values.student_limit);
            values.grace_days = Number(values.grace_days || 7);
            values.enabled_modules = (values.enabled_modules || "").split(",").map((item) => item.trim()).filter(Boolean);
            await api("/licenses/issue", { method: "POST", body: JSON.stringify(values) });
          }
          if (kind === "plan-create") {
            for (const key of ["price_metadata", "limits", "modules"]) values[key] = JSON.parse(values[key]);
            values.license_duration_days = Number(values.license_duration_days);
            await api("/plans", { method: "POST", body: JSON.stringify(values) });
          }
          if (kind === "deployment-create") {
            values.telemetry_enabled = values.telemetry_enabled === "true";
            const result = await api("/deployments", { method: "POST", body: JSON.stringify(values) });
            alert(`Save this deployment credential securely; it is only shown once.\n\nInstallation: ${result.deployment.installation_id}\nCredential: ${result.heartbeat_credential}`);
          }
          if (kind === "onboarding-save") {
            const stepData = JSON.parse(values.step_data || "{}");
            await api(`/institutions/${values.institution_id}/onboarding`, { method: "PUT", body: JSON.stringify({ step: Number(values.step), data: stepData }) });
          }
          if (kind === "update-policy") await api("/updates/policies", { method: "POST", body: JSON.stringify(values) });
          if (kind === "update-job") {
            if (values.scheduled_for) values.scheduled_for = new Date(values.scheduled_for).toISOString();
            else delete values.scheduled_for;
            await api("/updates", { method: "POST", body: JSON.stringify(values) });
          }
          if (kind === "ticket-create") await api("/support/tickets", { method: "POST", body: JSON.stringify(values) });
          if (kind === "user-create") {
            const result = await api("/platform-users", { method: "POST", body: JSON.stringify(values) });
            alert(`Staff account created. Provide MFA setup and recovery codes to the user through a secure channel.\n\nMFA URI: ${result.mfa_setup.otpauth_uri}\nRecovery codes:\n${result.recovery_codes.join("\n")}`);
          }
          if (kind === "role-permissions") {
            values.permissions = values.permissions.split(",").map((item) => item.trim()).filter(Boolean);
            await api("/platform-roles", { method: "PATCH", body: JSON.stringify(values) });
          }
        }
        toast("Saved successfully");
        await renderApp(currentPage);
      } catch (error) {
        toast(error.message, true);
      }
    });
  });
}

function bindActions() {
  document.querySelectorAll("[data-action]").forEach((element) => {
    element.addEventListener("click", async () => {
      const id = element.dataset.id;
      const action = element.dataset.action;
      if (["institution-archive", "institution-suspend", "license-revoke", "deployment-revoke"].includes(action) && !confirm("Confirm this administrative action?")) return;
      try {
        if (action.startsWith("institution-")) await api(`/institutions/${id}/${action.replace("institution-", "")}`, { method: "POST" });
        if (action === "license-revoke") await api(`/licenses/${id}/revoke`, { method: "POST" });
        if (action === "license-renew") await api(`/licenses/${id}/renew`, { method: "POST", body: JSON.stringify({}) });
        if (action === "license-download") {
          const licenseDocument = await api(`/licenses/${id}/download`);
          const url = URL.createObjectURL(new Blob([JSON.stringify(licenseDocument, null, 2)], { type: "application/json" }));
          const link = document.createElement("a");
          link.href = url; link.download = `license-${id}.json`; link.click(); URL.revokeObjectURL(url);
        }
        if (action === "deployment-revoke") await api(`/deployments/${id}/revoke`, { method: "POST" });
        if (action === "release-publish") await api(`/releases/${id}/publish`, { method: "POST" });
        if (action === "ticket-resolve") await api(`/support/tickets/${id}`, { method: "PATCH", body: JSON.stringify({ status: "resolved" }) });
        if (action === "ticket-close") await api(`/support/tickets/${id}`, { method: "PATCH", body: JSON.stringify({ status: "closed" }) });
        if (action === "notification-read") await api("/notifications", { method: "PATCH", body: JSON.stringify({ id }) });
        if (action === "user-toggle") {
          const users = await api("/platform-users");
          const user = users.find((item) => item.id === id);
          if (user) await api(`/platform-users/${id}`, { method: "PATCH", body: JSON.stringify({ is_active: !user.is_active }) });
        }
        if (action === "plan-toggle") {
          const plans = await api("/plans");
          const plan = plans.find((item) => item.id === id);
          if (plan) await api(`/plans/${id}`, { method: "PATCH", body: JSON.stringify({ is_active: !plan.is_active }) });
        }
        if (action === "role-edit") {
          const roles = await api("/platform-roles");
          const role = roles.find((item) => item.code === id);
          if (!role) throw new Error("Role not found");
          const selected = prompt(`Enter permission codes separated by commas.\n\nAvailable:\n${roles.flatMap((item) => item.permissions).filter((value) => value !== "*").filter((value, index, list) => list.indexOf(value) === index).join(", ")}`, role.permissions.join(", "));
          if (selected === null) return;
          await api("/platform-roles", { method: "PATCH", body: JSON.stringify({ code: role.code, permissions: selected.split(",").map((item) => item.trim()).filter(Boolean) }) });
        }
        toast("Action completed");
        await renderApp(currentPage);
      } catch (error) {
        toast(error.message, true);
      }
    });
  });
}

async function start() {
  if (!token) return renderLogin();
  try {
    currentUser = await api("/auth/me");
    await renderApp("overview");
  } catch {
    logout(false);
  }
}
start();
