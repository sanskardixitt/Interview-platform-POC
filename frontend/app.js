const form = {
  textarea: document.querySelector("#source-text"),
  count: document.querySelector("#character-count"),
  button: document.querySelector("#generate-button"),
  status: document.querySelector("#status-message"),
  results: document.querySelector("#results-section"),
  list: document.querySelector("#question-list"),
  resultCount: document.querySelector("#question-count"),
};

const placeholders = {
  job_description: "Paste the job description here…",
  resume: "Paste the resume content here…",
};
let databaseHealthDetail = "Database persistence is unavailable.";
let missingQuestionHealthRequest = null;

async function loadHealth() {
  const warning = document.querySelector("#health-warning");
  try {
    const response = await fetch("/api/health");
    const health = await response.json();
    databaseHealthDetail =
      health.details?.database || "Database persistence is unavailable.";
    if (health.database !== "ok") {
      warning.replaceChildren();
      const message = document.createElement("p");
      message.textContent = `Database ${health.database}: ${databaseHealthDetail}`;
      const steps = document.createElement("pre");
      steps.textContent =
        "Easiest fix: remove the DATABASE_URL line from .env and restart the app.\n" +
        "(The app then saves to a local SQLite file, no Docker needed.)\n\n" +
        "To use PostgreSQL instead:\n" +
        "docker compose up -d postgres\n" +
        "alembic -c migrations/alembic.ini upgrade head";
      warning.append(message, steps);
      warning.hidden = false;
    }
  } catch {
    databaseHealthDetail = "Database health could not be checked.";
    warning.textContent = databaseHealthDetail;
    warning.hidden = false;
  }
}

loadHealth();

document.querySelectorAll('input[name="input-type"]').forEach((input) => {
  input.addEventListener("change", () => {
    form.textarea.placeholder = placeholders[input.value];
  });
});

form.textarea.addEventListener("input", () => {
  const count = form.textarea.value.length;
  form.count.textContent = `${count.toLocaleString()} character${count === 1 ? "" : "s"}`;
});

document.querySelector("#generate-button").addEventListener("click", async () => {
  const content = form.textarea.value.trim();
  if (!content) {
    form.status.textContent = "Paste a job description or resume before generating questions.";
    form.textarea.focus();
    return;
  }

  const inputType = document.querySelector('input[name="input-type"]:checked').value;
  form.button.disabled = true;
  form.button.querySelector("span:first-child").textContent = "Generating…";
  form.status.textContent = "Ollama is generating your questions. This may take a minute.";

  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input_type: inputType, content }),
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      if (response.ok) {
        throw new Error("The server returned an invalid response.");
      }
    }
    if (!response.ok) {
      const detail = payload && payload.detail;
      const message = Array.isArray(detail)
        ? detail.map((item) => (item && item.msg) || String(item)).join("; ")
        : typeof detail === "string"
          ? detail
          : "";
      throw new Error(
        message || `Request failed (${response.status} ${response.statusText}).`,
      );
    }
    form.results.dataset.interviewId = payload.interview_id || "";
    form.list.replaceChildren();
    form.resultCount.textContent = `${payload.questions.length} questions`;
    renderQuestions(payload.questions);
    form.status.textContent = "";
    form.results.hidden = false;
    form.results.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    form.status.textContent = error instanceof Error ? error.message : "An unexpected error occurred.";
  } finally {
    form.button.disabled = false;
    form.button.querySelector("span:first-child").textContent = "Generate questions";
  }
});

function renderQuestions(questions) {
  form.list.replaceChildren();
  form.resultCount.textContent = `${questions.length} questions`;
  questions.forEach((question, index) => {
    const card = document.createElement("article");
    card.className = "question-card";

    const topLine = document.createElement("div");
    topLine.className = "card-topline";
    const category = document.createElement("span");
    category.className = `category-tag category-${question.category.toLowerCase()}`;
    category.textContent = question.category;
    const difficulty = document.createElement("span");
    difficulty.className = "difficulty-tag";
    difficulty.textContent = question.difficulty;
    topLine.append(category, difficulty);

    const title = document.createElement("h3");
    title.textContent = `${String(index + 1).padStart(2, "0")} · ${question.question}`;
    const skill = document.createElement("p");
    skill.className = "skill-line";
    skill.textContent = `Relevant skill · ${question.relevant_skill}`;

    const details = document.createElement("div");
    details.className = "detail-grid";
    details.append(
      makeDetail("Why this question", question.reasoning),
      makeTopics(question.expected_answer_topics),
    );
    card.append(topLine, title, skill, details);
    card.append(createAnswerSection(question));
    form.list.append(card);
  });
}

function createAnswerSection(question) {
  const section = document.createElement("section");
  section.className = "answer-section";

  if (!question.question_id) {
    const unavailable = document.createElement("p");
    unavailable.className = "evaluation-status";
    unavailable.setAttribute("role", "status");
    unavailable.setAttribute("aria-live", "polite");
    unavailable.textContent = "Answers cannot be saved right now. Checking database status…";
    section.append(unavailable);
    refreshMissingQuestionStatus(unavailable);
    return section;
  }

  const label = document.createElement("label");
  label.className = "visually-hidden";
  label.htmlFor = `answer-${question.question_id}`;
  label.textContent = "Your answer";
  const textarea = document.createElement("textarea");
  textarea.id = `answer-${question.question_id}`;
  textarea.className = "answer-textarea";
  textarea.maxLength = 5000;
  textarea.rows = 5;
  textarea.placeholder = "Type the candidate's answer…";

  const footer = document.createElement("div");
  footer.className = "answer-footer";
  const counter = document.createElement("span");
  counter.className = "answer-counter";
  const submit = document.createElement("button");
  submit.type = "button";
  submit.className = "submit-answer";
  submit.textContent = "Submit answer";
  const status = document.createElement("p");
  status.className = "evaluation-status";
  status.setAttribute("aria-live", "polite");
  const reportContainer = document.createElement("div");
  reportContainer.className = "evaluation-report";

  const updateCounter = () => {
    const words = textarea.value.trim() ? textarea.value.trim().split(/\s+/).length : 0;
    counter.textContent = `${words} ${words === 1 ? "word" : "words"} · ${textarea.value.length} characters`;
  };
  textarea.addEventListener("input", updateCounter);
  updateCounter();

  submit.addEventListener("click", async () => {
    const answer = textarea.value.trim();
    if (!answer) {
      status.textContent = "Enter an answer before submitting.";
      textarea.focus();
      return;
    }
    const interviewId = form.results.dataset.interviewId;
    if (!interviewId) {
      status.textContent = "The interview could not be identified.";
      return;
    }
    document.querySelectorAll(".submit-answer:not(.answer-unavailable)").forEach((button) => {
      button.disabled = true;
    });
    textarea.readOnly = true;
    submit.textContent = "Evaluating…";
    status.textContent = "Qwen is evaluating this answer locally. This can take up to a minute.";

    try {
      const response = await fetch("/api/evaluate-answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          interview_id: interviewId,
          question_id: question.question_id,
          answer,
        }),
      });
      let payload = null;
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }
      if (!response.ok) {
        const detail = payload && payload.detail;
        const message = Array.isArray(detail)
          ? detail.map((item) => item.msg || String(item)).join("; ")
          : typeof detail === "string"
            ? detail
            : "";
        throw new Error(message || `Request failed (${response.status} ${response.statusText}).`);
      }
      reportContainer.replaceChildren();
      renderEvaluationReport(reportContainer, payload);
      status.textContent = "Evaluation complete.";
      submit.textContent = "Re-evaluate";
    } catch (error) {
      status.textContent = error instanceof Error ? error.message : "Evaluation failed.";
      submit.textContent = "Submit answer";
    } finally {
      textarea.readOnly = false;
      document.querySelectorAll(".submit-answer:not(.answer-unavailable)").forEach((button) => {
        button.disabled = false;
      });
    }
  });

  footer.append(counter, submit);
  section.append(label, textarea, footer, status, reportContainer);
  return section;
}

function refreshMissingQuestionStatus(message) {
  if (!missingQuestionHealthRequest) {
    missingQuestionHealthRequest = fetch("/api/health")
      .then(async (response) => {
        if (!response.ok) throw new Error("Health check failed.");
        const health = await response.json();
        databaseHealthDetail =
          health.details?.database || "Database persistence is unavailable.";
        return health;
      })
      .catch(() => {
        databaseHealthDetail = "Database health could not be checked.";
        return null;
      });
  }
  const request = missingQuestionHealthRequest;
  request.then((health) => {
    message.textContent = health?.database === "ok"
      ? "Questions were generated but not saved. Check the server logs, then generate again."
      : `Answers cannot be saved right now: ${health?.details?.database || databaseHealthDetail}`;
  }).finally(() => {
    if (missingQuestionHealthRequest === request) {
      missingQuestionHealthRequest = null;
    }
  });
}

function renderEvaluationReport(container, report) {
  const score = document.createElement("div");
  score.className = "evaluation-score";
  const scoreValue = document.createElement("strong");
  scoreValue.textContent = `${report.final_score ?? "—"} / 100`;
  const scoreCaption = document.createElement("p");
  scoreCaption.textContent =
    "Calculated by the backend from rubric weights. Qwen only suggests dimension scores (1 to 5).";
  score.append(scoreValue, scoreCaption);
  container.append(score);

  if (report.requires_human_review) {
    const banner = document.createElement("div");
    banner.className = "review-banner";
    const heading = document.createElement("strong");
    heading.textContent = "Human review recommended";
    banner.append(heading);
    report.review_reasons
      .filter((reason) => reason.severity === "review")
      .forEach((reason) => {
        const item = document.createElement("p");
        item.textContent = `${reason.code}: ${reason.message}`;
        banner.append(item);
      });
    container.append(banner);
  }
  report.review_reasons
    .filter((reason) => reason.severity === "info")
    .forEach((reason) => {
      const notice = document.createElement("p");
      notice.className = "info-notice";
      notice.textContent = `${reason.code}: ${reason.message}`;
      container.append(notice);
    });

  report.dimensions.forEach((dimension) => {
    const row = document.createElement("article");
    row.className = "dimension-row";
    const title = document.createElement("h4");
    title.textContent = `${dimension.label} · ${dimension.suggested_score}/5`;
    const bar = document.createElement("div");
    bar.className = "score-bar";
    for (let index = 1; index <= 5; index += 1) {
      const segment = document.createElement("span");
      if (index <= dimension.suggested_score) segment.className = "filled";
      bar.append(segment);
    }
    const reason = document.createElement("p");
    reason.textContent = `${dimension.reason} Weight: ${dimension.weight}.`;
    row.append(title, bar, reason);
    if (dimension.missing_points.length) {
      const missing = document.createElement("p");
      missing.textContent = `Missing points: ${dimension.missing_points.join("; ")}`;
      row.append(missing);
    }
    dimension.evidence.forEach((evidence) => {
      const quote = document.createElement("blockquote");
      quote.textContent = evidence.quote;
      const badge = document.createElement("span");
      badge.className = evidence.verified ? "evidence-ok" : "evidence-failed";
      badge.textContent = evidence.verified
        ? (evidence.match_type === "exact" ? "Verified" : "Approximate")
        : "Not found in answer";
      row.append(quote, badge);
    });
    container.append(row);
  });

  const summary = document.createElement("div");
  summary.className = "evaluation-summary";
  summary.append(
    makeListBlock("Strengths", report.strengths),
    makeListBlock("Weaknesses", report.weaknesses),
    makeListBlock("Incorrect or contradictory claims", report.incorrect_or_contradictory_claims),
  );
  const completeness = document.createElement("span");
  completeness.className = "completeness-chip";
  completeness.textContent = `Completeness: ${report.answer_completeness || "—"}`;
  summary.append(completeness);
  container.append(summary);

  const footer = document.createElement("footer");
  footer.className = "evaluation-footer";
  footer.textContent =
    `Model: ${report.model || "qwen3:8b"} · Prompt: ${report.prompt_version} · ` +
    `Rubric: ${report.rubric_version} · Scoring: ${report.scoring_version}. ` +
    "Decision support only. The recruiter makes the hiring decision.";
  container.append(footer);
}

function makeListBlock(title, items) {
  const block = document.createElement("section");
  const heading = document.createElement("h4");
  heading.textContent = title;
  block.append(heading);
  if (!items || !items.length) {
    const empty = document.createElement("p");
    empty.textContent = "None recorded.";
    block.append(empty);
  } else {
    const list = document.createElement("ul");
    items.forEach((item) => {
      const listItem = document.createElement("li");
      listItem.textContent = item;
      list.append(listItem);
    });
    block.append(list);
  }
  return block;
}

function makeDetail(label, text) {
  const section = document.createElement("section");
  section.className = "detail-block";
  const heading = document.createElement("h4");
  heading.textContent = label;
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  section.append(heading, paragraph);
  return section;
}

function makeTopics(topics) {
  const section = document.createElement("section");
  section.className = "detail-block";
  const heading = document.createElement("h4");
  heading.textContent = "Expected answer topics";
  const list = document.createElement("ul");
  topics.forEach((topic) => {
    const item = document.createElement("li");
    item.textContent = topic;
    list.append(item);
  });
  section.append(heading, list);
  return section;
}
