(() => {
  const SESSION_KEY = "jobmatch_session_id";
  let sessionId = localStorage.getItem(SESSION_KEY);
  if (!sessionId) {
    sessionId = "sess-" + Math.random().toString(36).slice(2, 11);
    localStorage.setItem(SESSION_KEY, sessionId);
  }

  let currentProfile = {
    skills: [],
    experience_level: null,
    years_experience: null,
    work_mode: null,
    location: null,
    min_salary: null,
    employment_type: null,
    preferred_domains: [],
  };
  let savedJobIds = new Set();
  let savedJobsData = [];
  let allJobsCache = [];

  // DOM references
  const chatMessages = document.getElementById("chat-messages");
  const suggestedPrompts = document.getElementById("suggested-prompts");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");

  const profileSkillsEl = document.getElementById("profile-skills");
  const profileDomainsEl = document.getElementById("profile-domains");
  const addSkillInput = document.getElementById("add-skill-input");
  const btnAddSkill = document.getElementById("btn-add-skill");
  const selectLevel = document.getElementById("select-level");
  const selectWorkMode = document.getElementById("select-work-mode");
  const inputMinSalary = document.getElementById("input-min-salary");
  const inputLocation = document.getElementById("input-location");
  const btnApplyProfile = document.getElementById("btn-apply-profile");

  const savedCountEl = document.getElementById("saved-count");
  const savedJobsListEl = document.getElementById("saved-jobs-list");
  const catalogCountEl = document.getElementById("catalog-count");

  const modalResume = document.getElementById("modal-resume");
  const resumeTextarea = document.getElementById("resume-textarea");
  const modalCatalog = document.getElementById("modal-catalog");
  const catalogSearch = document.getElementById("catalog-search");
  const catalogMode = document.getElementById("catalog-mode");
  const catalogLevel = document.getElementById("catalog-level");
  const catalogList = document.getElementById("catalog-list");
  const modalDetail = document.getElementById("modal-detail");
  const detailModalTitle = document.getElementById("detail-modal-title");
  const detailModalBody = document.getElementById("detail-modal-body");

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatRichText(text) {
    let safe = escapeHtml(text);
    safe = safe.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\*(.+?)\*/g, "<em>$1</em>");
    return safe;
  }

  function formatSalary(min, max) {
    if (!min && !max) return "Competitive";
    return `$${Math.round(min / 1000)}k–$${Math.round(max / 1000)}k`;
  }

  function scrollChatToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function renderWelcome() {
    chatMessages.innerHTML = "";
    appendMessageRow(
      "assistant",
      "Welcome to **JobMatch AI**! Tell me your skills, experience level, preferred work mode (Remote / Hybrid / Onsite), location, or minimum salary — or paste your resume — and I'll recommend the best-fitting roles with match scores and skill-gap insights.",
      []
    );
    renderSuggestedPrompts([
      "I know Python, FastAPI, Docker with 4 years exp, remote $150k+",
      "Entry-level Frontend Engineer with React and TypeScript",
      "Machine Learning & LLM roles in San Francisco or Remote",
    ]);
  }

  function appendMessageRow(role, content, recommendations = []) {
    const row = document.createElement("div");
    row.className = `msg-row ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "msg-avatar";
    avatar.textContent = role === "user" ? "You" : "AI";

    const contentWrap = document.createElement("div");
    contentWrap.className = "msg-content";

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = formatRichText(content);
    contentWrap.appendChild(bubble);

    if (Array.isArray(recommendations) && recommendations.length > 0) {
      const recList = document.createElement("div");
      recList.className = "rec-list";
      recommendations.forEach((rec, idx) => {
        recList.appendChild(createJobCard(rec, idx + 1));
      });
      contentWrap.appendChild(recList);
    }

    row.appendChild(avatar);
    row.appendChild(contentWrap);
    chatMessages.appendChild(row);
    scrollChatToBottom();
  }

  function createJobCard(rec, rank) {
    const job = rec.job;
    const isSaved = savedJobIds.has(job.id);
    const card = document.createElement("article");
    card.className = "job-card";

    const scoreClass = rec.match_score >= 70 ? "" : "mid";
    const matchedHtml = (rec.matched_skills || [])
      .map((s) => `<span class="skill-pill matched">&#10003; ${escapeHtml(s)}</span>`)
      .join("");
    const missingHtml = (rec.missing_skills || [])
      .slice(0, 4)
      .map((s) => `<span class="skill-pill missing">+ ${escapeHtml(s)}</span>`)
      .join("");
    const reasonsHtml = (rec.match_reasons || [])
      .map((r) => `<li>${escapeHtml(r)}</li>`)
      .join("");

    card.innerHTML = `
      <div class="job-card-head">
        <div>
          <div class="job-rank">Match #${rank} &middot; ${escapeHtml(job.domain)}</div>
          <h3 class="job-title">${escapeHtml(job.title)}</h3>
          <div class="job-company">${escapeHtml(job.company)} &middot; ${escapeHtml(job.location)}</div>
        </div>
        <div class="match-badge ${scoreClass}">${rec.match_score}% Match</div>
      </div>

      <div class="job-meta">
        <span class="meta-pill">${escapeHtml(job.work_mode)}</span>
        <span class="meta-pill">${escapeHtml(job.experience_level)} (${job.min_years}+ yrs)</span>
        <span class="meta-pill">${formatSalary(job.salary_min, job.salary_max)}</span>
        <span class="meta-pill">${escapeHtml(job.employment_type)}</span>
      </div>

      <p class="job-desc">${escapeHtml(job.description)}</p>
      ${reasonsHtml ? `<ul class="job-reasons">${reasonsHtml}</ul>` : ""}

      <div class="job-skills-row">
        ${matchedHtml}${missingHtml}
      </div>

      <div class="job-card-actions">
        <button class="btn btn-small btn-detail" type="button">Details</button>
        <button class="btn btn-small btn-gap" type="button">Explain Skill Gap</button>
        <button class="btn btn-small btn-save ${isSaved ? "btn-saved" : ""}" data-job-id="${escapeHtml(job.id)}" type="button">
          ${isSaved ? "Saved" : "Save Job"}
        </button>
      </div>
    `;

    card.querySelector(".btn-detail").addEventListener("click", () => openJobDetailModal(job, rec));
    card.querySelector(".btn-gap").addEventListener("click", () => {
      sendMessage(`What skills am I missing for #${rank}?`);
    });
    card.querySelector(".btn-save").addEventListener("click", () => toggleSaveJob(job.id));

    return card;
  }

  function renderSuggestedPrompts(prompts) {
    suggestedPrompts.innerHTML = "";
    (prompts || []).forEach((text) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "prompt-chip";
      btn.textContent = text;
      btn.addEventListener("click", () => sendMessage(text));
      suggestedPrompts.appendChild(btn);
    });
  }

  function renderProfile(profile) {
    currentProfile = profile || currentProfile;

    // Skills
    profileSkillsEl.innerHTML = "";
    if (!currentProfile.skills || currentProfile.skills.length === 0) {
      profileSkillsEl.innerHTML = `<span class="empty-muted">No skills detected yet</span>`;
    } else {
      currentProfile.skills.forEach((skill) => {
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.innerHTML = `${escapeHtml(skill)} <button type="button" aria-label="Remove ${escapeHtml(skill)}">&times;</button>`;
        chip.querySelector("button").addEventListener("click", () => {
          currentProfile.skills = currentProfile.skills.filter((s) => s !== skill);
          syncProfileToServer(false);
        });
        profileSkillsEl.appendChild(chip);
      });
    }

    // Domains
    profileDomainsEl.innerHTML = "";
    if (!currentProfile.preferred_domains || currentProfile.preferred_domains.length === 0) {
      profileDomainsEl.innerHTML = `<span class="empty-muted">All domains</span>`;
    } else {
      currentProfile.preferred_domains.forEach((dom) => {
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.innerHTML = `${escapeHtml(dom)} <button type="button" aria-label="Remove ${escapeHtml(dom)}">&times;</button>`;
        chip.querySelector("button").addEventListener("click", () => {
          currentProfile.preferred_domains = currentProfile.preferred_domains.filter((d) => d !== dom);
          syncProfileToServer(false);
        });
        profileDomainsEl.appendChild(chip);
      });
    }

    selectLevel.value = currentProfile.experience_level || "";
    selectWorkMode.value = currentProfile.work_mode || "";
    inputMinSalary.value = currentProfile.min_salary || "";
    inputLocation.value = currentProfile.location || "";
  }

  function renderSavedJobs() {
    savedCountEl.textContent = String(savedJobIds.size);
    savedJobsListEl.innerHTML = "";

    // Update save buttons across chat cards
    document.querySelectorAll(".btn-save[data-job-id]").forEach((btn) => {
      const id = btn.getAttribute("data-job-id");
      const saved = savedJobIds.has(id);
      btn.classList.toggle("btn-saved", saved);
      btn.textContent = saved ? "Saved" : "Save Job";
    });

    if (savedJobsData.length === 0) {
      savedJobsListEl.innerHTML = `<p class="empty-muted">No saved jobs yet. Click "Save Job" on any match to bookmark it here.</p>`;
      return;
    }

    savedJobsData.forEach((job) => {
      const item = document.createElement("div");
      item.className = "saved-item";
      item.innerHTML = `
        <h4>${escapeHtml(job.title)}</h4>
        <p>${escapeHtml(job.company)} &middot; ${escapeHtml(job.work_mode)} &middot; ${formatSalary(job.salary_min, job.salary_max)}</p>
        <div class="job-card-actions">
          <button class="btn btn-small btn-view" type="button">View</button>
          <button class="btn btn-small btn-unsave" type="button">Remove</button>
        </div>
      `;
      item.querySelector(".btn-view").addEventListener("click", () => openJobDetailModal(job, null));
      item.querySelector(".btn-unsave").addEventListener("click", () => toggleSaveJob(job.id));
      savedJobsListEl.appendChild(item);
    });
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: "Request failed" }));
      throw new Error(err.error || "Request failed");
    }
    return res.json();
  }

  async function loadInitialState() {
    try {
      const [sessData, jobsData] = await Promise.all([
        apiFetch(`/api/session?session_id=${encodeURIComponent(sessionId)}`),
        apiFetch("/api/jobs"),
      ]);

      allJobsCache = jobsData.jobs || [];
      catalogCountEl.textContent = String(allJobsCache.length);

      savedJobIds = new Set(sessData.saved_job_ids || []);
      savedJobsData = sessData.saved_jobs || [];
      renderProfile(sessData.profile);
      renderSavedJobs();

      if (sessData.history && sessData.history.length > 0) {
        chatMessages.innerHTML = "";
        sessData.history.forEach((m) => {
          appendMessageRow(m.role, m.content, m.recommendations || []);
        });
      } else {
        renderWelcome();
      }
    } catch (err) {
      renderWelcome();
      console.error("Failed to initialize:", err);
    }
  }

  async function sendMessage(text) {
    const trimmed = text.trim();
    if (!trimmed) return;

    appendMessageRow("user", trimmed);
    chatInput.value = "";
    chatInput.style.height = "auto";
    suggestedPrompts.innerHTML = "";

    try {
      const data = await apiFetch("/api/chat", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, message: trimmed }),
      });

      savedJobIds = new Set(data.saved_job_ids || []);
      renderProfile(data.profile);
      appendMessageRow("assistant", data.reply, data.recommendations || []);
      renderSuggestedPrompts(data.suggested_prompts || []);
      renderSavedJobs();
    } catch (err) {
      appendMessageRow("assistant", `Sorry, something went wrong: ${err.message}`);
    }
  }

  async function syncProfileToServer(announceRecommendations = false) {
    const updated = {
      skills: currentProfile.skills || [],
      experience_level: selectLevel.value || null,
      work_mode: selectWorkMode.value || null,
      min_salary: inputMinSalary.value ? Number(inputMinSalary.value) : null,
      location: inputLocation.value.trim() || null,
      preferred_domains: currentProfile.preferred_domains || [],
    };

    try {
      const data = await apiFetch("/api/profile", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, profile: updated }),
      });
      renderProfile(data.profile);

      if (announceRecommendations) {
        const recs = data.recommendations || [];
        const msg =
          recs.length > 0
            ? "I refreshed your job matches using your updated profile sidebar:"
            : "Your profile is updated. Add a skill or preference to see tailored recommendations!";
        appendMessageRow("assistant", msg, recs);
      }
    } catch (err) {
      console.error("Profile sync failed:", err);
    }
  }

  async function toggleSaveJob(jobId) {
    try {
      const data = await apiFetch("/api/saved", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, job_id: jobId }),
      });
      savedJobIds = new Set(data.saved_job_ids || []);
      savedJobsData = data.saved_jobs || [];
      renderSavedJobs();
    } catch (err) {
      console.error("Failed to save job:", err);
    }
  }

  function openModal(modal) {
    modal.classList.remove("hidden");
  }

  function closeModal(modal) {
    modal.classList.add("hidden");
  }

  function openJobDetailModal(job, rec) {
    detailModalTitle.textContent = `${job.title} — ${job.company}`;
    const skillsHtml = (job.skills || [])
      .map((s) => `<span class="skill-pill matched">${escapeHtml(s)}</span>`)
      .join("");
    const niceHtml = (job.nice_to_have || [])
      .map((s) => `<span class="skill-pill">${escapeHtml(s)}</span>`)
      .join("");
    const highlightsHtml = (job.highlights || [])
      .map((h) => `<li>${escapeHtml(h)}</li>`)
      .join("");

    detailModalBody.innerHTML = `
      <div class="job-meta" style="margin-top:0">
        <span class="meta-pill">${escapeHtml(job.work_mode)}</span>
        <span class="meta-pill">${escapeHtml(job.location)}</span>
        <span class="meta-pill">${escapeHtml(job.experience_level)} (${job.min_years}+ yrs)</span>
        <span class="meta-pill">${formatSalary(job.salary_min, job.salary_max)}</span>
        <span class="meta-pill">${escapeHtml(job.employment_type)}</span>
        ${rec ? `<span class="meta-pill">${rec.match_score}% Match</span>` : ""}
      </div>
      <p class="job-desc">${escapeHtml(job.description)}</p>
      <h4 style="margin:12px 0 6px;font-size:0.86rem;">Core Skills</h4>
      <div class="job-skills-row">${skillsHtml}</div>
      ${niceHtml ? `<h4 style="margin:12px 0 6px;font-size:0.86rem;">Nice to Have</h4><div class="job-skills-row">${niceHtml}</div>` : ""}
      ${highlightsHtml ? `<h4 style="margin:12px 0 6px;font-size:0.86rem;">Highlights</h4><ul class="job-reasons">${highlightsHtml}</ul>` : ""}
    `;
    openModal(modalDetail);
  }

  function renderCatalog() {
    const q = catalogSearch.value.trim().toLowerCase();
    const mode = catalogMode.value.toLowerCase();
    const level = catalogLevel.value.toLowerCase();

    const filtered = allJobsCache.filter((job) => {
      if (mode && job.work_mode.toLowerCase() !== mode) return false;
      if (level && job.experience_level.toLowerCase() !== level) return false;
      if (q) {
        const hay = `${job.title} ${job.company} ${job.domain} ${job.location} ${job.skills.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    catalogList.innerHTML = "";
    if (filtered.length === 0) {
      catalogList.innerHTML = `<p class="empty-muted">No jobs match the selected filters.</p>`;
      return;
    }

    filtered.forEach((job) => {
      const card = document.createElement("div");
      card.className = "job-card";
      card.innerHTML = `
        <div class="job-card-head">
          <div>
            <div class="job-rank">${escapeHtml(job.domain)}</div>
            <h3 class="job-title">${escapeHtml(job.title)}</h3>
            <div class="job-company">${escapeHtml(job.company)} &middot; ${escapeHtml(job.location)}</div>
          </div>
          <span class="meta-pill">${formatSalary(job.salary_min, job.salary_max)}</span>
        </div>
        <div class="job-meta">
          <span class="meta-pill">${escapeHtml(job.work_mode)}</span>
          <span class="meta-pill">${escapeHtml(job.experience_level)}</span>
          <span class="meta-pill">${escapeHtml(job.employment_type)}</span>
        </div>
        <div class="job-skills-row">
          ${job.skills.map((s) => `<span class="skill-pill">${escapeHtml(s)}</span>`).join("")}
        </div>
        <div class="job-card-actions">
          <button class="btn btn-small btn-cat-detail" type="button">View Details</button>
          <button class="btn btn-small btn-cat-save" type="button">${savedJobIds.has(job.id) ? "Saved" : "Save Job"}</button>
        </div>
      `;
      card.querySelector(".btn-cat-detail").addEventListener("click", () => openJobDetailModal(job, null));
      card.querySelector(".btn-cat-save").addEventListener("click", async (e) => {
        await toggleSaveJob(job.id);
        e.target.textContent = savedJobIds.has(job.id) ? "Saved" : "Save Job";
      });
      catalogList.appendChild(card);
    });
  }

  // Event listeners
  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(chatInput.value);
  });

  chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(chatInput.value);
    }
  });

  chatInput.addEventListener("input", () => {
    chatInput.style.height = "auto";
    chatInput.style.height = Math.min(chatInput.scrollHeight, 150) + "px";
  });

  // Sidebar tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
    });
  });

  btnAddSkill.addEventListener("click", () => {
    const val = addSkillInput.value.trim();
    if (!val) return;
    if (!currentProfile.skills.some((s) => s.toLowerCase() === val.toLowerCase())) {
      currentProfile.skills.push(val);
    }
    addSkillInput.value = "";
    syncProfileToServer(false);
  });

  addSkillInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      btnAddSkill.click();
    }
  });

  btnApplyProfile.addEventListener("click", () => syncProfileToServer(true));

  document.getElementById("btn-reset-chat").addEventListener("click", async () => {
    await apiFetch("/api/profile/reset", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId }),
    });
    renderProfile({
      skills: [],
      experience_level: null,
      years_experience: null,
      work_mode: null,
      location: null,
      min_salary: null,
      preferred_domains: [],
    });
    renderWelcome();
  });

  // Modals
  document.getElementById("btn-open-resume").addEventListener("click", () => openModal(modalResume));
  document.getElementById("btn-open-catalog").addEventListener("click", () => {
    renderCatalog();
    openModal(modalCatalog);
  });

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(document.getElementById(btn.dataset.close)));
  });

  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", () => closeModal(bd.closest(".modal")));
  });

  document.getElementById("btn-submit-resume").addEventListener("click", async () => {
    const text = resumeTextarea.value.trim();
    if (!text) return;
    closeModal(modalResume);
    appendMessageRow("user", "Uploaded resume text for analysis.");
    try {
      const data = await apiFetch("/api/resume", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, resume_text: text }),
      });
      renderProfile(data.profile);
      appendMessageRow("assistant", data.reply, data.recommendations || []);
      renderSuggestedPrompts(data.suggested_prompts || []);
    } catch (err) {
      appendMessageRow("assistant", `Could not analyze resume: ${err.message}`);
    }
  });

  [catalogSearch, catalogMode, catalogLevel].forEach((el) => {
    el.addEventListener("input", renderCatalog);
    el.addEventListener("change", renderCatalog);
  });

  loadInitialState();
})();
