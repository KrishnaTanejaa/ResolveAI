(() => {
  "use strict";

  const sidebar = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const sidebarOpenBtn = document.getElementById("sidebar-open-btn");
  const sidebarCloseBtn = document.getElementById("sidebar-close-btn");
  const newChatBtn = document.getElementById("new-chat-btn");

  const form = document.getElementById("ask-form");
  const input = document.getElementById("question-input");
  const sendBtn = document.getElementById("send-btn");
  const micBtn = document.getElementById("mic-btn");
  const stopSpeakingBtn = document.getElementById("stop-speaking-btn");
  const autoSpeakToggle = document.getElementById("auto-speak-toggle");
  const voiceSupportNote = document.getElementById("voice-support-note");

  const chatMessages = document.getElementById("chat-messages");
  const emptyState = document.getElementById("empty-state");
  const statusBanner = document.getElementById("status-banner");
  const statusText = document.getElementById("status-text");
  const recordingIndicator = document.getElementById("recording-indicator");
  const errorBanner = document.getElementById("error-banner");
  const exampleButtons = document.querySelectorAll(".example-btn");

  const ROUTE_LABELS = {
    rag: "Policy RAG",
    mcp: "Employee MCP",
    both: "Policy RAG + Employee MCP",
    ticket_draft: "Ticket Draft",
    clarification: "Clarification",
    refusal: "Out-of-Scope Refusal",
    blocked: "Security Guardrail",
  };

  const STATUS_LABELS = {
    answered: "Answered",
    insufficient_context: "Insufficient Context",
    clarification_needed: "Clarification Needed",
    out_of_scope: "Out of Scope",
    blocked: "Blocked",
    confirmation_required: "Awaiting Confirmation",
  };

  const STAGE_LABELS = {
    input_guardrail_deterministic_ms: "Deterministic Guardrail",
    input_guardrail_semantic_ms: "Semantic Security Check",
    route_ms: "Intent Routing",
    embedding_ms: "Query Embedding",
    vector_retrieval_ms: "pgvector Retrieval",
    rag_llm_ms: "Answer Generation (RAG)",
    mcp_ms: "Employee MCP Lookup",
    ticket_draft_ms: "Draft Preparation",
    output_guardrail_ms: "Output PII Redaction",
    total_ms: "Total Backend Duration",
  };

  function getOrCreateDemoSessionId() {
    const key = "resolveai_demo_session_id";
    try {
      let existing = window.sessionStorage.getItem(key);
      if (existing) {
        return existing;
      }
      existing =
        window.crypto && typeof window.crypto.randomUUID === "function"
          ? window.crypto.randomUUID()
          : `sess-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      window.sessionStorage.setItem(key, existing);
      return existing;
    } catch {
      return `sess-${Date.now()}`;
    }
  }

  const demoSessionId = getOrCreateDemoSessionId();

  const SpeechRecognitionCtor =
    window.SpeechRecognition || window.webkitSpeechRecognition || null;
  const speechSynthesisApi =
    "speechSynthesis" in window ? window.speechSynthesis : null;

  let recognition = null;
  let isRecording = false;
  let isSubmitting = false;
  let lastInputFromVoice = false;
  let baseTextBeforeRecording = "";
  let finalizedTranscript = "";
  let activeSpeechTimer = null;
  let availableVoices = [];
  let activeAbortController = null;
  let requestGeneration = 0;

  function autoResizeInput() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  }

  function openSidebar() {
    sidebar.classList.add("is-open");
    sidebarBackdrop.classList.remove("hidden");
    sidebarOpenBtn.setAttribute("aria-expanded", "true");
  }

  function closeSidebar() {
    sidebar.classList.remove("is-open");
    sidebarBackdrop.classList.add("hidden");
    sidebarOpenBtn.setAttribute("aria-expanded", "false");
  }

  function showStatus(text, showRecordingDot = false) {
    statusText.textContent = text;
    if (showRecordingDot) {
      recordingIndicator.classList.remove("hidden");
    } else {
      recordingIndicator.classList.add("hidden");
    }
    statusBanner.classList.remove("hidden");
  }

  function hideStatus() {
    statusText.textContent = "";
    recordingIndicator.classList.add("hidden");
    statusBanner.classList.add("hidden");
  }

  function showError(text) {
    errorBanner.textContent = text;
    errorBanner.classList.remove("hidden");
  }

  function hideError() {
    errorBanner.textContent = "";
    errorBanner.classList.add("hidden");
  }

  function formatDuration(ms) {
    if (typeof ms !== "number" || Number.isNaN(ms)) {
      return "";
    }
    return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
  }

  /* Safe structured text rendering using DOM nodes and textContent only */
  function appendInlineText(parent, text) {
    const parts = text.split(/(`[^`]+`)/g);
    parts.forEach((part) => {
      if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        const codeEl = document.createElement("code");
        codeEl.textContent = part.slice(1, -1);
        parent.appendChild(codeEl);
      } else if (part) {
        parent.appendChild(document.createTextNode(part));
      }
    });
  }

  function renderFormattedText(container, rawText) {
    const blocks = (rawText || "").split(/\n{2,}/);
    blocks.forEach((block) => {
      const trimmed = block.trim();
      if (!trimmed) {
        return;
      }
      const lines = trimmed.split("\n");
      const isBullet = lines.every((l) => /^[-*]\s+/.test(l.trim()));
      const isOrdered = lines.every((l) => /^\d+\.\s+/.test(l.trim()));

      if (isBullet || isOrdered) {
        const listEl = document.createElement(isOrdered ? "ol" : "ul");
        lines.forEach((line) => {
          const li = document.createElement("li");
          const cleaned = line.trim().replace(isOrdered ? /^\d+\.\s+/ : /^[-*]\s+/, "");
          appendInlineText(li, cleaned);
          listEl.appendChild(li);
        });
        container.appendChild(listEl);
        return;
      }

      const p = document.createElement("p");
      lines.forEach((line, idx) => {
        if (idx > 0) {
          p.appendChild(document.createElement("br"));
        }
        appendInlineText(p, line);
      });
      container.appendChild(p);
    });
  }

  /* SpeechSynthesis */
  function refreshVoices() {
    if (!speechSynthesisApi) {
      return;
    }
    availableVoices = speechSynthesisApi.getVoices() || [];
  }

  function selectPreferredVoice() {
    if (!availableVoices.length) {
      refreshVoices();
    }
    return (
      availableVoices.find((v) => v.lang && v.lang.toLowerCase().startsWith("en")) ||
      availableVoices[0] ||
      null
    );
  }

  function cancelSpeech() {
    if (activeSpeechTimer !== null) {
      clearTimeout(activeSpeechTimer);
      activeSpeechTimer = null;
    }
    if (speechSynthesisApi && (speechSynthesisApi.speaking || speechSynthesisApi.pending)) {
      speechSynthesisApi.cancel();
    }
    stopSpeakingBtn.disabled = true;
  }

  function primeSpeechSynthesis() {
    if (!speechSynthesisApi) {
      return;
    }
    try {
      refreshVoices();
      const primer = new SpeechSynthesisUtterance(" ");
      primer.volume = 0;
      primer.rate = 10;
      speechSynthesisApi.speak(primer);
    } catch {
      // Ignore priming errors; fallback UI handles blocked playback.
    }
  }

  function speakAnswer(text, isAutoPlayback = false) {
    if (!speechSynthesisApi) {
      showError("Speech synthesis is unavailable in this browser.");
      return;
    }
    if (!text) {
      return;
    }

    const hadActiveSpeech = speechSynthesisApi.speaking || speechSynthesisApi.pending;
    cancelSpeech();

    const startUtterance = () => {
      activeSpeechTimer = null;
      const utterance = new SpeechSynthesisUtterance(text);
      const preferredVoice = selectPreferredVoice();
      if (preferredVoice) {
        utterance.voice = preferredVoice;
        utterance.lang = preferredVoice.lang;
      } else {
        utterance.lang = "en-US";
      }
      utterance.rate = 1.0;

      utterance.onstart = () => {
        stopSpeakingBtn.disabled = false;
        showStatus("Speaking sanitized assistant response...");
      };
      utterance.onend = () => {
        stopSpeakingBtn.disabled = true;
        if (!isSubmitting && !isRecording) {
          hideStatus();
        }
      };
      utterance.onerror = (event) => {
        stopSpeakingBtn.disabled = true;
        if (!isSubmitting && !isRecording) {
          hideStatus();
        }
        const errCode = event?.error || "unknown";
        if (errCode === "canceled" || errCode === "interrupted") {
          return;
        }
        if (isAutoPlayback && (errCode === "not-allowed" || errCode === "audio-busy")) {
          showError(
            "Automatic voice playback was blocked by browser autoplay rules. Click 'Replay Voice' on the message."
          );
        } else {
          showError(`Voice playback error (${errCode}). Use 'Replay Voice' to retry.`);
        }
      };

      stopSpeakingBtn.disabled = false;
      speechSynthesisApi.speak(utterance);
    };

    if (hadActiveSpeech) {
      activeSpeechTimer = setTimeout(startUtterance, 60);
    } else {
      startUtterance();
    }
  }

  /* Conversation DOM */
  function appendUserMessage(text) {
    if (emptyState) {
      emptyState.classList.add("hidden");
    }
    const row = document.createElement("div");
    row.className = "message-row message-row-user";

    const bubble = document.createElement("div");
    bubble.className = "user-bubble";
    bubble.textContent = text;

    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendLoadingTurn() {
    if (emptyState) {
      emptyState.classList.add("hidden");
    }
    const card = document.createElement("div");
    card.className = "loading-turn";

    const spinner = document.createElement("span");
    spinner.className = "spinner";
    spinner.setAttribute("aria-hidden", "true");

    const label = document.createElement("span");
    label.textContent = "Evaluating security guardrails and agent route (0.0 s)...";

    card.appendChild(spinner);
    card.appendChild(label);
    chatMessages.appendChild(card);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    const startedAt = performance.now();
    const timer = setInterval(() => {
      const elapsed = ((performance.now() - startedAt) / 1000).toFixed(1);
      label.textContent = `Evaluating security guardrails and agent route (${elapsed} s)...`;
    }, 200);

    return () => {
      clearInterval(timer);
      card.remove();
    };
  }

  function buildTicketPreviewCard(draft) {
    const box = document.createElement("div");
    box.className = "ticket-preview-card";

    const header = document.createElement("div");
    header.className = "ticket-preview-header";

    const titleEl = document.createElement("div");
    titleEl.className = "ticket-preview-title";
    titleEl.textContent = draft.title || "Support Ticket Draft";

    const draftPill = document.createElement("span");
    draftPill.className = "meta-pill meta-pill-mono";
    draftPill.textContent = `Draft ${String(draft.draft_id).slice(0, 8)}`;

    header.appendChild(titleEl);
    header.appendChild(draftPill);
    box.appendChild(header);

    const descEl = document.createElement("div");
    descEl.className = "ticket-preview-desc";
    descEl.textContent = draft.description || "";
    box.appendChild(descEl);

    const meta = document.createElement("div");
    meta.className = "ticket-preview-meta";

    const catPill = document.createElement("span");
    catPill.className = "meta-pill";
    catPill.textContent = `Category: ${draft.category}`;

    const prioPill = document.createElement("span");
    prioPill.className = "meta-pill meta-pill-mono";
    prioPill.textContent = `Priority: ${draft.priority}`;

    meta.appendChild(catPill);
    meta.appendChild(prioPill);
    box.appendChild(meta);

    const actions = document.createElement("div");
    actions.className = "ticket-preview-actions";

    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.className = "ticket-confirm-btn";
    confirmBtn.textContent = "Confirm & Create";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "ticket-cancel-btn";
    cancelBtn.textContent = "Cancel";

    const resultBox = document.createElement("div");
    resultBox.className = "ticket-preview-result hidden";

    let actionInFlight = false;

    confirmBtn.addEventListener("click", async () => {
      if (actionInFlight) {
        return;
      }
      actionInFlight = true;
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      confirmBtn.textContent = "Creating...";
      resultBox.classList.add("hidden");
      resultBox.classList.remove("is-error", "is-cancelled");

      try {
        const res = await fetch(
          `/api/v1/assistant/tickets/${encodeURIComponent(draft.draft_id)}/confirm`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: demoSessionId }),
          }
        );
        const body = await res.json().catch(() => null);
        if (!res.ok) {
          const msg = (body && body.detail) || `Confirmation failed (HTTP ${res.status}).`;
          resultBox.textContent = typeof msg === "string" ? msg : "Unable to confirm draft.";
          resultBox.classList.add("is-error");
          resultBox.classList.remove("hidden");
          confirmBtn.textContent = "Confirm & Create";
          if (res.status !== 403 && res.status !== 404 && res.status !== 409 && res.status !== 410) {
            confirmBtn.disabled = false;
            cancelBtn.disabled = false;
          }
          return;
        }
        actions.classList.add("hidden");
        const replayNote = body.idempotent_replay ? " (idempotent replay)" : "";
        resultBox.textContent = `Ticket Created via MCP • ID: ${body.ticket_id} • Status: ${body.status}${replayNote}`;
        resultBox.classList.remove("hidden");
      } catch {
        resultBox.textContent = "Network error while confirming ticket draft.";
        resultBox.classList.add("is-error");
        resultBox.classList.remove("hidden");
        confirmBtn.textContent = "Confirm & Create";
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
      } finally {
        actionInFlight = false;
      }
    });

    cancelBtn.addEventListener("click", async () => {
      if (actionInFlight) {
        return;
      }
      actionInFlight = true;
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      cancelBtn.textContent = "Cancelling...";
      resultBox.classList.add("hidden");
      resultBox.classList.remove("is-error", "is-cancelled");

      try {
        const res = await fetch(
          `/api/v1/assistant/tickets/${encodeURIComponent(draft.draft_id)}/cancel`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: demoSessionId }),
          }
        );
        const body = await res.json().catch(() => null);
        if (!res.ok) {
          const msg = (body && body.detail) || `Cancellation failed (HTTP ${res.status}).`;
          resultBox.textContent = typeof msg === "string" ? msg : "Unable to cancel draft.";
          resultBox.classList.add("is-error");
          resultBox.classList.remove("hidden");
          cancelBtn.textContent = "Cancel";
          confirmBtn.disabled = false;
          cancelBtn.disabled = false;
          return;
        }
        actions.classList.add("hidden");
        resultBox.textContent = "Cancelled — No ticket was created.";
        resultBox.classList.add("is-cancelled");
        resultBox.classList.remove("hidden");
      } catch {
        resultBox.textContent = "Network error while cancelling ticket draft.";
        resultBox.classList.add("is-error");
        resultBox.classList.remove("hidden");
        cancelBtn.textContent = "Cancel";
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
      } finally {
        actionInFlight = false;
      }
    });

    actions.appendChild(confirmBtn);
    actions.appendChild(cancelBtn);
    box.appendChild(actions);
    box.appendChild(resultBox);
    return box;
  }

  function appendAssistantMessage(data) {
    if (emptyState) {
      emptyState.classList.add("hidden");
    }
    const status = data.status || "answered";
    const routeUsed = data.route_used || "rag";

    const card = document.createElement("article");
    card.className = `assistant-turn assistant-turn-${status}`;

    const header = document.createElement("div");
    header.className = "assistant-header";

    const identity = document.createElement("div");
    identity.className = "assistant-identity";

    const sidebarSvg = document.querySelector(".brand-mark-svg");
    const mark = sidebarSvg
      ? sidebarSvg.cloneNode(true)
      : document.createElement("span");
    if (sidebarSvg) {
      mark.setAttribute("width", "20");
      mark.setAttribute("height", "20");
      mark.setAttribute("class", "assistant-mark-svg");
    } else {
      mark.textContent = "R";
    }

    const name = document.createElement("span");
    name.textContent = "ResolveAI";

    identity.appendChild(mark);
    identity.appendChild(name);

    const metaRight = document.createElement("div");
    metaRight.className = "assistant-meta-right";

    const statusPill = document.createElement("span");
    statusPill.className = "meta-pill";
    if (status === "blocked") {
      statusPill.classList.add("meta-pill-blocked");
    } else if (status === "out_of_scope" || status === "insufficient_context") {
      statusPill.classList.add("meta-pill-warning");
    } else if (
      status === "answered" ||
      status === "clarification_needed" ||
      status === "confirmation_required"
    ) {
      statusPill.classList.add("meta-pill-accent");
    }
    statusPill.textContent = STATUS_LABELS[status] || status;
    metaRight.appendChild(statusPill);

    const routePill = document.createElement("span");
    routePill.className = "meta-pill";
    routePill.textContent = ROUTE_LABELS[routeUsed] || routeUsed;
    metaRight.appendChild(routePill);

    if (data.timings_ms && typeof data.timings_ms.total_ms === "number") {
      const timePill = document.createElement("span");
      timePill.className = "meta-pill meta-pill-mono";
      timePill.textContent = formatDuration(data.timings_ms.total_ms);
      metaRight.appendChild(timePill);
    }

    header.appendChild(identity);
    header.appendChild(metaRight);
    card.appendChild(header);

    const body = document.createElement("div");
    body.className = "assistant-body";
    renderFormattedText(body, data.answer || "");
    card.appendChild(body);

    if (data.ticket_draft && data.ticket_draft.draft_id) {
      card.appendChild(buildTicketPreviewCard(data.ticket_draft));
    }

    const actions = document.createElement("div");
    actions.className = "assistant-actions";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "action-btn";
    copyBtn.textContent = "Copy Answer";
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(data.answer || "");
        copyBtn.textContent = "Copied";
        setTimeout(() => {
          copyBtn.textContent = "Copy Answer";
        }, 1500);
      } catch {
        showError("Unable to copy to clipboard in this browser.");
      }
    });
    actions.appendChild(copyBtn);

    if (speechSynthesisApi && data.answer) {
      const replayBtn = document.createElement("button");
      replayBtn.type = "button";
      replayBtn.className = "action-btn";
      replayBtn.textContent = "Replay Voice";
      replayBtn.addEventListener("click", () => speakAnswer(data.answer, false));
      actions.appendChild(replayBtn);
    }

    card.appendChild(actions);

    if (Array.isArray(data.citations) && data.citations.length > 0) {
      const citDetails = document.createElement("details");
      citDetails.className = "details-block citations-details";

      const citSummary = document.createElement("summary");
      citSummary.className = "details-summary";
      citSummary.textContent = `Sources (${data.citations.length})`;
      citDetails.appendChild(citSummary);

      const citList = document.createElement("div");
      citList.className = "citation-list";

      data.citations.forEach((cit) => {
        const item = document.createElement("div");
        item.className = "citation-item";

        const doc = document.createElement("div");
        doc.className = "citation-doc";
        doc.textContent = `${cit.document} — ${cit.section}`;

        const sub = document.createElement("div");
        sub.className = "citation-sub";
        sub.textContent = `${cit.source} • ${cit.chunk_id}`;

        item.appendChild(doc);
        item.appendChild(sub);
        citList.appendChild(item);
      });

      citDetails.appendChild(citList);
      card.appendChild(citDetails);
    }

    const execDetails = document.createElement("details");
    execDetails.className = "details-block exec-details";

    const execSummary = document.createElement("summary");
    execSummary.className = "details-summary";
    execSummary.textContent = "Execution Details";
    execDetails.appendChild(execSummary);

    const execGrid = document.createElement("div");
    execGrid.className = "exec-grid";

    const addExecKV = (label, value) => {
      const box = document.createElement("div");
      box.className = "exec-kv";
      const k = document.createElement("div");
      k.className = "exec-k";
      k.textContent = label;
      const v = document.createElement("div");
      v.className = "exec-v";
      v.textContent = value;
      box.appendChild(k);
      box.appendChild(v);
      execGrid.appendChild(box);
    };

    addExecKV("Status", STATUS_LABELS[status] || status);
    addExecKV("Route Used", ROUTE_LABELS[routeUsed] || routeUsed);
    addExecKV(
      "Tools Used",
      Array.isArray(data.tools_used) && data.tools_used.length > 0
        ? data.tools_used.join(", ")
        : "None"
    );

    if (typeof data.llm_calls === "number") {
      addExecKV("Gemini Calls / Retries", `${data.llm_calls} / ${data.llm_retries || 0}`);
    }

    if (Array.isArray(data.redactions_applied) && data.redactions_applied.length > 0) {
      addExecKV("PII Redactions", data.redactions_applied.join(", "));
    }

    if (data.timings_ms && typeof data.timings_ms === "object") {
      Object.entries(data.timings_ms).forEach(([stageKey, val]) => {
        if (typeof val === "number") {
          addExecKV(STAGE_LABELS[stageKey] || stageKey, formatDuration(val));
        }
      });
    }

    execDetails.appendChild(execGrid);
    card.appendChild(execDetails);

    chatMessages.appendChild(card);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  /* Submission & New Chat */
  async function submitQuestion() {
    if (isSubmitting) {
      return;
    }
    if (isRecording && recognition) {
      recognition.stop();
    }
    hideError();

    const question = input.value.trim();
    if (question.length < 3) {
      showError("Please enter at least 3 characters before sending.");
      return;
    }

    const originatedFromVoice = lastInputFromVoice;
    lastInputFromVoice = false;
    isSubmitting = true;
    sendBtn.disabled = true;
    micBtn.disabled = true;

    if (originatedFromVoice && autoSpeakToggle.checked) {
      primeSpeechSynthesis();
    }

    appendUserMessage(question);
    input.value = "";
    autoResizeInput();

    const removeLoading = appendLoadingTurn();
    const myGeneration = ++requestGeneration;
    activeAbortController = new AbortController();

    try {
      const response = await fetch("/api/v1/assistant/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, session_id: demoSessionId }),
        signal: activeAbortController.signal,
      });

      if (myGeneration !== requestGeneration) {
        return;
      }

      let payload = null;
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }

      if (!response.ok) {
        const detail =
          (payload && payload.detail) || `Request failed with HTTP ${response.status}.`;
        showError(typeof detail === "string" ? detail : "Unable to process request.");
        return;
      }

      removeLoading();
      appendAssistantMessage(payload);
      if (originatedFromVoice && autoSpeakToggle.checked) {
        speakAnswer(payload.answer, true);
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      showError("Network error while contacting ResolveAI backend.");
    } finally {
      removeLoading();
      if (myGeneration === requestGeneration) {
        isSubmitting = false;
        activeAbortController = null;
        sendBtn.disabled = false;
        micBtn.disabled = !SpeechRecognitionCtor;
      }
    }
  }

  function resetChat() {
    requestGeneration += 1;
    if (activeAbortController) {
      activeAbortController.abort();
      activeAbortController = null;
    }
    if (isRecording && recognition) {
      recognition.stop();
    }
    cancelSpeech();
    isSubmitting = false;
    lastInputFromVoice = false;
    sendBtn.disabled = false;
    micBtn.disabled = !SpeechRecognitionCtor;
    hideError();
    hideStatus();

    Array.from(chatMessages.children).forEach((child) => {
      if (child !== emptyState) {
        child.remove();
      }
    });
    if (emptyState) {
      emptyState.classList.remove("hidden");
    }
    closeSidebar();
    input.focus();
  }

  /* Speech-to-Text */
  function setupSpeechControls() {
    const notes = [];
    if (!SpeechRecognitionCtor) {
      micBtn.disabled = true;
      notes.push("Speech-to-text unavailable in this browser (use Google Chrome).");
    }
    if (!speechSynthesisApi) {
      autoSpeakToggle.disabled = true;
      notes.push("Speech synthesis unavailable in this browser.");
    } else {
      refreshVoices();
      if ("onvoiceschanged" in speechSynthesisApi) {
        speechSynthesisApi.addEventListener("voiceschanged", refreshVoices);
      }
    }
    if (notes.length === 0) {
      notes.push("Live voice input and playback ready (Chrome recommended).");
    }
    voiceSupportNote.textContent = notes.join(" ");
  }

  function setRecordingUI(active) {
    isRecording = active;
    micBtn.setAttribute("aria-pressed", String(active));
    if (active) {
      micBtn.classList.add("is-recording");
      showStatus("Listening... Live transcript updates as you speak.", true);
    } else {
      micBtn.classList.remove("is-recording");
      if (!isSubmitting) {
        hideStatus();
      }
    }
  }

  function toggleRecording() {
    if (!SpeechRecognitionCtor || isSubmitting) {
      return;
    }
    hideError();

    if (isRecording && recognition) {
      recognition.stop();
      return;
    }

    cancelSpeech();
    baseTextBeforeRecording = input.value.trim();
    finalizedTranscript = "";

    recognition = new SpeechRecognitionCtor();
    recognition.lang = "en-US";
    recognition.interimResults = true;
    recognition.continuous = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      setRecordingUI(true);
    };

    recognition.onresult = (event) => {
      let interimTranscript = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const piece = result?.[0]?.transcript?.trim() || "";
        if (!piece) {
          continue;
        }
        if (result.isFinal) {
          finalizedTranscript = finalizedTranscript
            ? `${finalizedTranscript} ${piece}`
            : piece;
        } else {
          interimTranscript = interimTranscript
            ? `${interimTranscript} ${piece}`
            : piece;
        }
      }

      const combined = [baseTextBeforeRecording, finalizedTranscript, interimTranscript]
        .filter(Boolean)
        .join(" ");
      input.value = combined;
      autoResizeInput();
      if (finalizedTranscript || interimTranscript) {
        lastInputFromVoice = true;
      }
    };

    recognition.onerror = (event) => {
      const code = event?.error || "unknown";
      if (code === "not-allowed" || code === "service-not-allowed") {
        showError("Microphone permission was denied. Please allow microphone access.");
      } else if (code === "no-speech") {
        showError("No speech detected. Speak clearly or type your question.");
      } else if (code === "audio-capture") {
        showError("No microphone was found on this device.");
      } else if (code === "network") {
        showError(
          "Browser speech recognition network error (some browsers like Brave block remote speech servers). Use Google Chrome for voice or type below."
        );
      } else {
        showError(`Speech recognition error (${code}). You can type your question instead.`);
      }
    };

    recognition.onend = () => {
      const finalCombined = [baseTextBeforeRecording, finalizedTranscript]
        .filter(Boolean)
        .join(" ");
      if (finalCombined) {
        input.value = finalCombined;
        autoResizeInput();
        lastInputFromVoice = true;
      }
      setRecordingUI(false);
    };

    try {
      recognition.start();
    } catch {
      setRecordingUI(false);
      showError("Unable to start microphone recognition.");
    }
  }

  /* Event bindings */
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submitQuestion();
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      submitQuestion();
    }
  });

  input.addEventListener("input", () => {
    autoResizeInput();
    if (!input.value.trim()) {
      lastInputFromVoice = false;
    }
  });

  micBtn.addEventListener("click", toggleRecording);
  stopSpeakingBtn.addEventListener("click", cancelSpeech);
  newChatBtn.addEventListener("click", resetChat);

  sidebarOpenBtn.addEventListener("click", openSidebar);
  sidebarCloseBtn.addEventListener("click", closeSidebar);
  sidebarBackdrop.addEventListener("click", closeSidebar);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
      closeSidebar();
    }
  });

  exampleButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      hideError();
      input.value = btn.dataset.question || "";
      lastInputFromVoice = false;
      autoResizeInput();
      closeSidebar();
      input.focus();
    });
  });

  setupSpeechControls();
})();
