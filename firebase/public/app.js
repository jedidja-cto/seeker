const SUPABASE_URL = "https://cxwhiovpooxqlyocmkqo.supabase.co";
const SUPABASE_KEY = "sb_publishable_nwskNLrifdb7w6ZgJ5KbEQ_SfGcS7Fw";
const FINALIZE_API_URL = "http://localhost:8000/finalize";

const { createClient } = window.supabase;
const supabase = createClient(SUPABASE_URL, SUPABASE_KEY);

const state = {
  userId: "",
  jobs: [],
  selectedJobId: null,
  marketInsights: [],
};

const elements = {
  userIdInput: document.querySelector("#user-id-input"),
  loadButton: document.querySelector("#load-button"),
  refreshButton: document.querySelector("#refresh-button"),
  jobList: document.querySelector("#job-list"),
  editorTitle: document.querySelector("#editor-title"),
  editorMeta: document.querySelector("#editor-meta"),
  jobDescription: document.querySelector("#job-description"),
  tailoredEditor: document.querySelector("#tailored-editor"),
  approveButton: document.querySelector("#approve-button"),
  jobCount: document.querySelector("#job-count"),
  insightCount: document.querySelector("#insight-count"),
  marketTicker: document.querySelector("#market-ticker"),
  jobItemTemplate: document.querySelector("#job-item-template"),
};

bootstrap();

function bootstrap() {
  elements.loadButton.addEventListener("click", () => {
    const userId = elements.userIdInput.value.trim();
    if (!userId) {
      window.alert("Enter a user UUID first.");
      return;
    }
    state.userId = userId;
    void loadDashboardData();
  });

  elements.refreshButton.addEventListener("click", () => {
    if (!state.userId) {
      window.alert("Load a user UUID first.");
      return;
    }
    void loadDashboardData();
  });

  elements.approveButton.addEventListener("click", () => {
    void approveAndFinalize();
  });

  const initialUserId = new URLSearchParams(window.location.search).get("user");
  if (initialUserId) {
    elements.userIdInput.value = initialUserId;
    state.userId = initialUserId;
    void loadDashboardData();
  } else {
    void loadMarketInsights();
  }
}

async function loadDashboardData() {
  setLoadingState(true);
  await Promise.all([loadTailoredJobs(), loadMarketInsights()]);
  setLoadingState(false);
}

async function loadTailoredJobs() {
  const { data, error } = await supabase
    .from("job_leads")
    .select("id,user_id,title,company,description,tailored_cv,status,location,url,source,created_at")
    .eq("user_id", state.userId)
    .eq("status", "tailored")
    .order("created_at", { ascending: false });

  if (error) {
    console.error("Failed to load tailored jobs", error);
    window.alert("Could not load tailored jobs. Check Supabase access and the user ID.");
    return;
  }

  state.jobs = data ?? [];
  state.selectedJobId = state.jobs[0]?.id ?? null;
  renderJobFeed();
  renderSelectedJob();
}

async function loadMarketInsights() {
  let query = supabase
    .from("market_insights")
    .select("id,title,insight_type,region,content,created_at")
    .order("created_at", { ascending: false })
    .limit(12);

  if (state.userId) {
    query = query.eq("user_id", state.userId);
  }

  const { data, error } = await query;
  if (error) {
    console.error("Failed to load market insights", error);
    elements.marketTicker.innerHTML =
      '<span class="ticker-item">Market insights are currently unavailable.</span>';
    return;
  }

  state.marketInsights = data ?? [];
  renderMarketTicker();
}

function renderJobFeed() {
  elements.jobCount.textContent = `${state.jobs.length} tailored job${state.jobs.length === 1 ? "" : "s"}`;
  elements.jobList.innerHTML = "";

  if (!state.jobs.length) {
    elements.jobList.innerHTML = `
      <div class="empty-state">
        <h3>No tailored jobs found</h3>
        <p>Once Phase 3 writes tailored CVs, they will appear here for final review.</p>
      </div>
    `;
    return;
  }

  for (const job of state.jobs) {
    const node = elements.jobItemTemplate.content.firstElementChild.cloneNode(true);
    node.querySelector(".job-card-title").textContent = job.title;
    node.querySelector(".job-card-company").textContent = job.company;
    node.querySelector(".job-card-meta").textContent = `${job.location || "Location pending"} · ${job.source || "unknown source"}`;
    node.querySelector(".job-card-preview").textContent = truncate(job.description, 120);
    node.classList.toggle("active", job.id === state.selectedJobId);
    node.addEventListener("click", () => {
      state.selectedJobId = job.id;
      renderJobFeed();
      renderSelectedJob();
    });
    elements.jobList.appendChild(node);
  }
}

function renderSelectedJob() {
  const job = state.jobs.find((item) => item.id === state.selectedJobId);
  elements.approveButton.disabled = !job;

  if (!job) {
    elements.editorTitle.textContent = "Select a job";
    elements.editorMeta.textContent = "Awaiting selection";
    elements.jobDescription.textContent =
      "Select a tailored lead from the job feed to inspect the original job brief.";
    elements.tailoredEditor.value = "";
    return;
  }

  elements.editorTitle.textContent = `${job.title} · ${job.company}`;
  elements.editorMeta.textContent = `${job.location || "Location pending"}${job.url ? " · Source link available" : ""}`;
  elements.jobDescription.textContent = job.description || "No job description available.";
  elements.tailoredEditor.value = job.tailored_cv || "";
}

async function approveAndFinalize() {
  const job = state.jobs.find((item) => item.id === state.selectedJobId);
  if (!job) {
    return;
  }

  const tailoredText = elements.tailoredEditor.value.trim();
  if (!tailoredText) {
    window.alert("The tailored CV text cannot be empty.");
    return;
  }

  elements.approveButton.disabled = true;
  elements.approveButton.textContent = "Finalizing...";

  try {
    const response = await fetch(FINALIZE_API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: job.user_id,
        job_id: job.id,
        tailored_cv: tailoredText,
      }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || `HTTP ${response.status}`);
    }

    if (data.final_pdf_url) {
      window.open(data.final_pdf_url, "_blank", "noopener");
    }
  } catch (error) {
    console.error("Failed to finalize review", error);
    window.alert("Could not finalize this job into a PDF.");
    elements.approveButton.disabled = false;
    elements.approveButton.textContent = "Approve & Finalize";
    return;
  }

  state.jobs = state.jobs.filter((item) => item.id !== job.id);
  state.selectedJobId = state.jobs[0]?.id ?? null;
  renderJobFeed();
  renderSelectedJob();
  elements.approveButton.textContent = "Approve & Finalize";
  window.alert("Job finalized. Your PDF CV should now be open in a new tab.");
}

function renderMarketTicker() {
  elements.insightCount.textContent = `${state.marketInsights.length} live insight${state.marketInsights.length === 1 ? "" : "s"}`;

  if (!state.marketInsights.length) {
    elements.marketTicker.innerHTML =
      '<span class="ticker-item">No market intelligence available yet.</span>';
    return;
  }

  const tickerItems = state.marketInsights
    .map((insight) => {
      const descriptor = buildInsightDescriptor(insight);
      return `<span class="ticker-item">${escapeHtml(insight.title)} · ${escapeHtml(descriptor)}</span>`;
    })
    .join("");

  elements.marketTicker.innerHTML = `${tickerItems}${tickerItems}`;
}

function buildInsightDescriptor(insight) {
  if (insight.insight_type === "salary_signal") {
    return insight.content?.salary_text || insight.region || "Salary signal detected";
  }
  if (insight.insight_type === "region_signal") {
    return insight.region || insight.content?.location || "Regional demand signal";
  }
  return insight.region || insight.insight_type || "Market insight";
}

function truncate(value, length) {
  if (!value || value.length <= length) {
    return value || "";
  }
  return `${value.slice(0, length - 1)}…`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function setLoadingState(isLoading) {
  elements.loadButton.disabled = isLoading;
  elements.refreshButton.disabled = isLoading;
  elements.loadButton.textContent = isLoading ? "Loading..." : "Load";
}
