let currentThreadId = null;
let lastPayload = null;

function setStatus(msg) {
  document.getElementById("statusBar").textContent = msg;
}

async function startScout() {
  const req = document.getElementById("requestInput").value.trim();
  if (!req) return;
  document.getElementById("startBtn").disabled = true;
  document.getElementById("clarifyCard").classList.add("hidden");
  document.getElementById("resultCard").classList.add("hidden");
  setStatus("Running intake and market scout...");

  try {
    const API_BASE = "http://127.0.0.1:8000";

    const response = await fetch(`${API_BASE}/runs`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        request: req,
      }),
    });
    const text = await response.text();

    if (!response.ok) {
      throw new Error(
        `HTTP ${response.status}: ${text || response.statusText}`,
      );
    }

    if (!text.trim()) {
      throw new Error("Server returned an empty response.");
    }

    const data = JSON.parse(text);
    if (!response.ok) throw new Error(data.detail || "Request failed");
    handleRunState(data);
  } catch (err) {
    setStatus("Error: " + err.message);
  } finally {
    document.getElementById("startBtn").disabled = false;
  }
}

function handleRunState(data) {
  currentThreadId = data.thread_id;
  lastPayload = data;

  if (data.status === "interrupted") {
    setStatus(`Paused on thread ${data.thread_id} awaiting your answers.`);
    const container = document.getElementById("questionsContainer");
    container.innerHTML = "";
    data.clarifying_questions.forEach((q, idx) => {
      container.innerHTML += `
            <label for="ans_${idx}">${idx + 1}. ${q}</label>
            <input type="text" id="ans_${idx}" class="clarify-answer" placeholder="Your answer..." />
          `;
    });
    document.getElementById("clarifyCard").classList.remove("hidden");
  } else if (data.status === "completed") {
    setStatus(`Completed (thread ${data.thread_id}).`);
    document.getElementById("clarifyCard").classList.add("hidden");
    renderBrief(data.market_brief);
  }
}

async function submitClarification() {
  const inputs = Array.from(document.querySelectorAll(".clarify-answer"));
  const answers = inputs.map((i) => i.value.trim()).filter(Boolean);
  if (!answers.length) return;

  document.getElementById("resumeBtn").disabled = true;
  setStatus("Resuming graph from checkpoint and gathering postings...");

  try {
    const res = await fetch(`/runs/${currentThreadId}/resume`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Resume failed");
    handleRunState(data);
  } catch (err) {
    setStatus("Error: " + err.message);
  } finally {
    document.getElementById("resumeBtn").disabled = false;
  }
}

function renderBrief(b) {
  if (!b) return;
  document.getElementById("briefTitle").textContent =
    `${b.role} — ${b.location}`;
  document.getElementById("outlookBadge").innerHTML =
    `<span class="badge">${b.hiring_outlook}</span> ${b.hiring_outlook_reason}`;
  document.getElementById("summaryText").textContent = b.summary;

  const c = b.compensation;
  const payText =
    c.disclosed_count > 0 && c.median_salary
      ? `${c.currency} ${Math.round(c.median_salary).toLocaleString()} median (IQR: ${Math.round(c.p25_salary).toLocaleString()} – ${Math.round(c.p75_salary).toLocaleString()}, disclosed in ${c.disclosure_rate_pct}% of postings)`
      : c.note || "No salary disclosed";
  document.getElementById("metricsBox").innerHTML = `
        <p><strong>Postings Analyzed:</strong> ${b.run_notes.total_deduplicated_analyzed} unique (${b.run_notes.total_raw_fetched} raw)</p>
        <p><strong>Compensation:</strong> ${payText}</p>
      `;

  document.getElementById("insightsBox").innerHTML = b.insights
    .map(
      (ins) => `
        <div class="insight">
          <strong>[${ins.confidence} | ${ins.supporting_postings_count} postings]</strong> ${ins.claim}
          <div style="color:var(--muted); font-size:0.85rem;">${ins.evidence_note}</div>
        </div>
      `,
    )
    .join("");

  document.getElementById("skillsBody").innerHTML = b.top_skills
    .map(
      (s) => `
        <tr><td>${s.skill}</td><td>${s.posting_count}</td><td>${s.share_pct}%</td></tr>
      `,
    )
    .join("");

  const r = b.recommendations;
  document.getElementById("recBox").innerHTML = `
        <p><strong>Suggested Title:</strong> ${r.suggested_job_title}</p>
        <p><strong>Salary Band:</strong> ${r.recommended_salary_band}</p>
        <p><strong>Lead Skills:</strong> ${r.top_skills_to_lead_with.join(", ")}</p>
        <p><strong>Advice:</strong> ${r.sourcing_advice}</p>
      `;

  const notes = [
    `Search retries used: ${b.run_notes.search_retries_used}`,
    ...(b.run_notes.assumptions_and_caveats || []),
  ];
  document.getElementById("notesList").innerHTML = notes
    .map((n) => `<li>${n}</li>`)
    .join("");
  document.getElementById("resultCard").classList.remove("hidden");
}

function downloadFile(kind) {
  if (!lastPayload) return;
  const content =
    kind === "json"
      ? JSON.stringify(lastPayload.market_brief, null, 2)
      : lastPayload.brief_markdown || "";
  const mime = kind === "json" ? "application/json" : "text/markdown";
  const ext = kind === "json" ? "json" : "md";
  const blob = new Blob([content], { type: mime });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `market_brief_${currentThreadId}.${ext}`;
  a.click();
}
