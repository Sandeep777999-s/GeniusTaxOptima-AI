// Futuristic chat client for the 100% offline rule-based Tax Explanation Assistant.
// Communicates strictly with local Flask endpoint /ai/explain — zero external APIs.

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("aiAskForm");
  const input = document.getElementById("aiQuestionInput");
  const chatWindow = document.getElementById("aiChatWindow");
  const calcSelect = document.getElementById("aiCalcSelect");
  const sendBtn = document.getElementById("aiSendBtn");
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');

  if (!form || !input || !chatWindow) return;

  function appendBubble(text, isUser, metaText = "", isError = false) {
    const emptyHint = document.getElementById("aiEmptyHint");
    if (emptyHint) emptyHint.remove();

    const row = document.createElement("div");
    row.className = `chat-row ${isUser ? "chat-row-user" : ""}`;

    const avatar = document.createElement("div");
    avatar.className = `chat-avatar ${isUser ? "chat-avatar-user" : "chat-avatar-ai"}`;
    avatar.innerHTML = isUser ? '<i class="bi bi-person-fill"></i>' : '<i class="bi bi-stars"></i>';

    const bubble = document.createElement("div");
    bubble.className = `chat-bubble ${isUser ? "chat-bubble-user" : "chat-bubble-ai"}`;
    if (isError) bubble.classList.add("chat-bubble-error");

    const body = document.createElement("div");
    body.textContent = text;
    bubble.appendChild(body);

    if (metaText) {
      const meta = document.createElement("div");
      meta.className = `small mt-2 ${isUser ? "text-light opacity-75" : "text-muted"}`;
      meta.textContent = metaText;
      bubble.appendChild(meta);
    }

    if (isUser) {
      row.appendChild(bubble);
      row.appendChild(avatar);
    } else {
      row.appendChild(avatar);
      row.appendChild(bubble);
    }

    chatWindow.appendChild(row);
    chatWindow.scrollTop = chatWindow.scrollHeight;
  }

  function showTypingIndicator() {
    const row = document.createElement("div");
    row.className = "chat-row";
    row.id = "aiTypingRow";
    row.innerHTML = `
      <div class="chat-avatar chat-avatar-ai"><i class="bi bi-stars"></i></div>
      <div class="chat-bubble chat-bubble-ai">
        <div class="typing-dots"><span></span><span></span><span></span></div>
      </div>
    `;
    chatWindow.appendChild(row);
    chatWindow.scrollTop = chatWindow.scrollHeight;
  }

  function removeTypingIndicator() {
    const existing = document.getElementById("aiTypingRow");
    if (existing) existing.remove();
  }

  async function askQuestion(question) {
    const cleaned = question.trim();
    if (!cleaned) {
      appendBubble(
        "Please type a tax question or click one of the quick-prompt buttons.",
        false,
        "Input Required",
        true
      );
      return;
    }

    appendBubble(cleaned, true);
    input.value = "";
    sendBtn.disabled = true;
    sendBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Processing';
    showTypingIndicator();

    try {
      const resp = await fetch("/ai/explain", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          "X-CSRF-Token": csrfMeta ? csrfMeta.content : "",
        },
        body: JSON.stringify({
          question: cleaned,
          calculation_id: calcSelect && calcSelect.value ? calcSelect.value : null,
        }),
      });

      removeTypingIndicator();

      const contentType = resp.headers.get("content-type") || "";
      if (!contentType.includes("application/json")) {
        const msg =
          resp.status === 401
            ? "Your session has expired. Please log in again."
            : resp.status === 403
            ? "Security token expired. Please refresh the page and try again."
            : `Unexpected server response (HTTP ${resp.status}). Please refresh and retry.`;
        appendBubble(msg, false, "Assistant Error", true);
        return;
      }

      const data = await resp.json();
      if (!resp.ok) {
        appendBubble(
          data.error || `Unable to answer right now (HTTP ${resp.status}).`,
          false,
          resp.status === 401 ? "Session Expired" : "Notice",
          true
        );
        return;
      }

      appendBubble(data.answer, false, `${data.provider} • ${data.notice}`);
    } catch (err) {
      removeTypingIndicator();
      appendBubble(
        "Could not reach the local Flask server. Make sure 'python app.py' is running and try again.",
        false,
        "Local Server Unreachable",
        true
      );
    } finally {
      sendBtn.disabled = false;
      sendBtn.innerHTML = '<i class="bi bi-send-fill me-1"></i>Send';
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    askQuestion(input.value);
  });

  document.querySelectorAll(".quick-prompt-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const prompt = btn.getAttribute("data-prompt");
      if (prompt) askQuestion(prompt);
    });
  });
});
