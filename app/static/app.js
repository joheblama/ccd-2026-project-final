/* Same-origin fetch client for OfficeHours & LabSlot Tracker. */
(() => {
  "use strict";

  function readCookie(name) {
    const prefix = `${name}=`;
    for (const part of document.cookie.split(";")) {
      const trimmed = part.trim();
      if (trimmed.startsWith(prefix)) {
        return decodeURIComponent(trimmed.slice(prefix.length));
      }
    }
    return "";
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtUtc(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toISOString().replace("T", " ").slice(0, 16) + " UTC";
  }

  function toUtcIso(localInput) {
    if (!localInput) return "";
    return `${localInput}:00Z`;
  }

  async function apiFetch(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { Accept: "application/json", ...(options.headers || {}) };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const csrf = readCookie("oh_csrf");
      if (csrf) {
        headers["X-CSRF-Token"] = csrf;
      }
    }
    const resp = await fetch(path, {
      ...options,
      method,
      headers,
      credentials: "same-origin",
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
    const text = await resp.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text || "Unexpected server response." };
    }
    if (!resp.ok) {
      const err = new Error(data?.detail || `HTTP ${resp.status}`);
      err.status = resp.status;
      err.payload = data;
      throw err;
    }
    return data;
  }

  function showBanner(el, message, kind = "ok") {
    if (!el) return;
    el.textContent = message;
    el.className = `alert ${kind === "error" ? "alert-error" : "alert-ok"}`;
  }

  // ---------- Login page ----------
  const loginForm = document.getElementById("login-form");
  if (loginForm) {
    const alertBox = document.getElementById("login-alert");
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      alertBox.classList.add("hidden");
      const email = document.getElementById("login-email").value.trim();
      const password = document.getElementById("login-password").value;
      try {
        await apiFetch("/api/auth/login", {
          method: "POST",
          body: { email, password },
        });
        window.location.href = "/dashboard";
      } catch (err) {
        showBanner(alertBox, `Sign-in failed (${err.status}): ${err.message}`, "error");
      }
    });
  }

  // ---------- Logout ----------
  const logoutBtn = document.getElementById("logout-btn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/auth/logout", { method: "POST" });
      } finally {
        window.location.href = "/login";
      }
    });
  }

  // ---------- Dashboard ----------
  const root = document.getElementById("dashboard-root");
  if (!root) return;

  const userId = root.dataset.userId;
  const userRole = root.dataset.userRole;
  const toast = document.getElementById("toast");
  const slotsBody = document.getElementById("slots-body");
  const bookingsBody = document.getElementById("bookings-body");
  const historyBody = document.getElementById("history-body");
  const usersBody = document.getElementById("users-body");

  function notify(msg, kind = "ok") {
    showBanner(toast, msg, kind);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function statusBadge(value) {
    const key = String(value || "").toLowerCase();
    return `<span class="pill status-${escapeHtml(key)}">${escapeHtml(value)}</span>`;
  }

  async function loadAll() {
    try {
      const [slots, bookings, history] = await Promise.all([
        apiFetch("/api/slots"),
        apiFetch("/api/bookings"),
        apiFetch("/api/history"),
      ]);
      renderSlots(slots);
      renderBookings(bookings);
      renderHistory(history);

      const openCount = slots.filter((s) => s.booking_window_open).length;
      document.getElementById("stat-slots").textContent = `${openCount} / ${slots.length}`;
      document.getElementById("stat-bookings").textContent = String(bookings.length);
      document.getElementById("stat-history").textContent = String(history.length);

      if (userRole === "admin" && usersBody) {
        const users = await apiFetch("/api/users");
        renderUsers(users);
      }

      const health = await apiFetch("/health");
      document.getElementById("stat-clock").textContent = fmtUtc(health.server_time_utc);
      const footerClock = document.getElementById("server-clock");
      if (footerClock) footerClock.textContent = `Server: ${fmtUtc(health.server_time_utc)}`;
    } catch (err) {
      if (err.status === 401) {
        window.location.href = "/login";
        return;
      }
      notify(`Failed to load data (${err.status || "net"}): ${err.message}`, "error");
    }
  }

  function renderSlots(slots) {
    if (!slots.length) {
      slotsBody.innerHTML = `<tr><td colspan="6" class="muted">No slots published yet.</td></tr>`;
      return;
    }
    slotsBody.innerHTML = slots.map((s) => {
      const label = s.is_open ? (s.booking_window_open ? "OPEN" : "CLOSED/FULL") : "CLOSED";
      const badgeKey = s.booking_window_open ? "open" : "closed";
      let actions = `<span class="muted">—</span>`;

      if (userRole === "student") {
        actions = `<button class="btn btn-primary btn-sm" data-action="book" data-slot-id="${escapeHtml(s.slot_id)}">Book seat</button>`;
      } else if (userRole === "admin" || s.tutor_id === userId) {
        const nextOpen = !s.is_open;
        actions = `<button class="btn btn-outline btn-sm" data-action="toggle-slot" data-slot-id="${escapeHtml(s.slot_id)}" data-next-open="${nextOpen}">${s.is_open ? "Close slot" : "Reopen slot"}</button>`;
      }

      return `
        <tr>
          <td>
            <strong>${escapeHtml(s.title)}</strong><br>
            <span class="muted">${escapeHtml(s.slot_type.replace("_", " "))} · ${escapeHtml(s.location)} · ${escapeHtml(s.tutor_name)}</span>
            ${s.notes ? `<div class="muted">${escapeHtml(s.notes)}</div>` : ""}
          </td>
          <td class="mono">${fmtUtc(s.start_at)}<br>to ${fmtUtc(s.end_at)}</td>
          <td class="mono">Book: ${fmtUtc(s.booking_cutoff_at)}<br>Cancel: ${fmtUtc(s.cancel_cutoff_at)}</td>
          <td><strong>${s.active_bookings}/${s.capacity}</strong><br><span class="muted">${s.seats_remaining} left</span></td>
          <td><span class="pill status-${badgeKey}">${label}</span></td>
          <td><div class="action-group">${actions}</div></td>
        </tr>`;
    }).join("");
  }

  function renderBookings(bookings) {
    if (!bookings.length) {
      bookingsBody.innerHTML = `<tr><td colspan="6" class="muted">No bookings visible for this account.</td></tr>`;
      return;
    }
    bookingsBody.innerHTML = bookings.map((b) => {
      const buttons = [];
      if (b.status === "BOOKED") {
        buttons.push(`<button class="btn btn-outline btn-sm" data-action="cancel" data-booking-id="${escapeHtml(b.booking_id)}">Cancel</button>`);
      }
      if ((userRole === "tutor" || userRole === "admin") && b.status !== "CANCELLED") {
        for (const st of ["CHECKED_IN", "NO_SHOW", "COMPLETED"]) {
          if (b.status !== st) {
            buttons.push(`<button class="btn btn-outline btn-sm" data-action="attendance" data-booking-id="${escapeHtml(b.booking_id)}" data-status="${st}">${st.replace("_", " ")}</button>`);
          }
        }
      }
      return `
        <tr>
          <td class="mono">${escapeHtml(b.booking_id)}</td>
          <td>${escapeHtml(b.slot_title)}</td>
          <td>${escapeHtml(b.student_name)}</td>
          <td>${escapeHtml(b.topic || "—")}</td>
          <td>${statusBadge(b.status)}</td>
          <td><div class="action-group">${buttons.join("") || '<span class="muted">—</span>'}</div></td>
        </tr>`;
    }).join("");
  }

  function renderHistory(events) {
    if (!events.length) {
      historyBody.innerHTML = `<tr><td colspan="7" class="muted">No history events recorded yet.</td></tr>`;
      return;
    }
    historyBody.innerHTML = events.map((ev) => {
      const transition = ev.from_status
        ? `${escapeHtml(ev.from_status)} → ${escapeHtml(ev.to_status)}`
        : `NEW → ${escapeHtml(ev.to_status)}`;
      return `
        <tr>
          <td class="mono">${fmtUtc(ev.occurred_at)}</td>
          <td class="mono">${escapeHtml(ev.booking_id)}</td>
          <td>${escapeHtml(ev.slot_title)}</td>
          <td>${escapeHtml(ev.student_name)}</td>
          <td>${transition}</td>
          <td>${escapeHtml(ev.actor_name)} <span class="muted">(${escapeHtml(ev.actor_role)})</span></td>
          <td>${escapeHtml(ev.note || "—")}</td>
        </tr>`;
    }).join("");
  }

  function renderUsers(users) {
    if (!usersBody) return;
    usersBody.innerHTML = users.map((u) => {
      const btn = u.user_id !== userId
        ? `<button class="btn btn-outline btn-sm" data-action="toggle-user" data-user-id="${escapeHtml(u.user_id)}" data-next-active="${!u.active}">${u.active ? "Deactivate" : "Activate"}</button>`
        : `<span class="muted">Current</span>`;
      return `
        <tr>
          <td class="mono">${escapeHtml(u.user_id)}</td>
          <td>${escapeHtml(u.full_name)}</td>
          <td>${escapeHtml(u.email)}</td>
          <td><span class="pill role-${escapeHtml(u.role)}">${escapeHtml(u.role)}</span></td>
          <td>${statusBadge(u.active ? "ACTIVE" : "INACTIVE")}</td>
          <td>${btn}</td>
        </tr>`;
    }).join("");
  }

  // Event delegation for table buttons
  root.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;

    try {
      if (action === "book") {
        const topic = window.prompt("Optional topic or question for this slot:", "") ?? "";
        const booking = await apiFetch("/api/bookings", {
          method: "POST",
          body: { slot_id: btn.dataset.slotId, topic },
        });
        notify(`Booked successfully (${booking.booking_id}). History event appended.`);
      } else if (action === "cancel") {
        const reason = window.prompt("Optional cancellation reason:", "Schedule change") ?? "";
        await apiFetch(`/api/bookings/${btn.dataset.bookingId}/cancel`, {
          method: "POST",
          body: { reason },
        });
        notify(`Booking ${btn.dataset.bookingId} cancelled. History event appended.`);
      } else if (action === "attendance") {
        const note = window.prompt(`Optional note for ${btn.dataset.status}:`, "") ?? "";
        await apiFetch(`/api/bookings/${btn.dataset.bookingId}/attendance`, {
          method: "POST",
          body: { status: btn.dataset.status, note },
        });
        notify(`Marked ${btn.dataset.bookingId} as ${btn.dataset.status}. History event appended.`);
      } else if (action === "toggle-slot") {
        const isOpen = btn.dataset.nextOpen === "true";
        await apiFetch(`/api/slots/${btn.dataset.slotId}/status`, {
          method: "PATCH",
          body: { is_open: isOpen },
        });
        notify(`Slot updated to ${isOpen ? "OPEN" : "CLOSED"}.`);
      } else if (action === "toggle-user") {
        const active = btn.dataset.nextActive === "true";
        await apiFetch(`/api/users/${btn.dataset.userId}/status`, {
          method: "PATCH",
          body: { active },
        });
        notify(`User status updated to ${active ? "ACTIVE" : "INACTIVE"}.`);
      }
      await loadAll();
    } catch (err) {
      notify(`Request rejected (${err.status}): ${err.message}`, "error");
    }
  });

  const refreshBtn = document.getElementById("refresh-btn");
  if (refreshBtn) refreshBtn.addEventListener("click", loadAll);

  const createSlotForm = document.getElementById("create-slot-form");
  if (createSlotForm) {
    createSlotForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(createSlotForm);
      try {
        const slot = await apiFetch("/api/slots", {
          method: "POST",
          body: {
            title: String(fd.get("title") || "").trim(),
            slot_type: String(fd.get("slot_type") || "office_hours"),
            location: String(fd.get("location") || "").trim(),
            capacity: Number(fd.get("capacity") || 1),
            start_at: toUtcIso(String(fd.get("start_at") || "")),
            end_at: toUtcIso(String(fd.get("end_at") || "")),
            booking_cutoff_at: toUtcIso(String(fd.get("booking_cutoff_at") || "")),
            cancel_cutoff_at: toUtcIso(String(fd.get("cancel_cutoff_at") || "")),
            notes: String(fd.get("notes") || "").trim(),
          },
        });
        createSlotForm.reset();
        notify(`Published slot '${slot.title}' (${slot.slot_id}).`);
        await loadAll();
      } catch (err) {
        notify(`Could not create slot (${err.status}): ${err.message}`, "error");
      }
    });
  }

  const createUserForm = document.getElementById("create-user-form");
  if (createUserForm) {
    createUserForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(createUserForm);
      try {
        const user = await apiFetch("/api/users", {
          method: "POST",
          body: {
            full_name: String(fd.get("full_name") || "").trim(),
            email: String(fd.get("email") || "").trim(),
            role: String(fd.get("role") || "student"),
            password: String(fd.get("password") || ""),
          },
        });
        createUserForm.reset();
        notify(`Created user '${user.email}' (${user.role}).`);
        await loadAll();
      } catch (err) {
        notify(`Could not create user (${err.status}): ${err.message}`, "error");
      }
    });
  }

  loadAll();
})();
