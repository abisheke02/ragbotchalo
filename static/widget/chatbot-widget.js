/**
 * Chalo Schools Chatbot Widget — Modern Edition
 * 
 * Usage: Add this to any page:
 *   <script src="http://YOUR_SERVER/static/widget/chatbot-widget.js"
 *     data-school-id="SCH001"
 *     data-jwt="eyJ..."
 *     data-color="#2563eb"
 *     data-title="School Assistant"
 *     data-welcome="Hi! I can help you with school information."
 *     data-student-name="Rahul Kumar"
 *   ></script>
 */
(function() {
  'use strict';

  const script = document.currentScript;
  const CONFIG = {
    serverUrl: script.src.replace('/static/widget/chatbot-widget.js', ''),
    schoolId: script.getAttribute('data-school-id') || '',
    jwt: script.getAttribute('data-jwt') || '',
    color: script.getAttribute('data-color') || '#2563eb',
    title: script.getAttribute('data-title') || 'School Assistant',
    welcome: script.getAttribute('data-welcome') || 'Hi! 👋 I can help you with school information. Ask me about fees, holidays, exams, transport, or anything else.',
    position: script.getAttribute('data-position') || 'right',
    studentName: script.getAttribute('data-student-name') || '',
    studentClass: script.getAttribute('data-class') || '',
    section: script.getAttribute('data-section') || '',
    branch: script.getAttribute('data-branch') || '',
    admissionNo: script.getAttribute('data-admission-no') || '',
  };

  const STORAGE_KEY = `csc_widget_session_${CONFIG.schoolId}`;
  let SESSION_ID = localStorage.getItem(STORAGE_KEY) || ('sess_' + Math.random().toString(36).substring(2, 15));
  localStorage.setItem(STORAGE_KEY, SESSION_ID);

  // ─── Inject Styles ─────────────────────────────────────────────
  const styles = document.createElement('style');
  styles.textContent = `
    @keyframes csc-pulse {
      0% { box-shadow: 0 4px 20px rgba(37,99,235,0.3); }
      50% { box-shadow: 0 4px 20px rgba(37,99,235,0.5), 0 0 0 8px rgba(37,99,235,0.08); }
      100% { box-shadow: 0 4px 20px rgba(37,99,235,0.3); }
    }
    @keyframes csc-slide-up {
      from { opacity: 0; transform: translateY(16px) scale(0.96); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }
    @keyframes csc-bounce {
      0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }
      40% { transform: scale(1); opacity: 1; }
    }
    @keyframes csc-msg-in {
      from { opacity: 0; transform: translateY(6px); }
      to { opacity: 1; transform: none; }
    }

    .csc-bubble {
      position: fixed;
      bottom: 24px;
      ${CONFIG.position === 'left' ? 'left: 24px;' : 'right: 24px;'}
      width: 60px;
      height: 60px;
      border-radius: 50%;
      background: ${CONFIG.color};
      color: white;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      box-shadow: 0 4px 20px rgba(37,99,235,0.3);
      z-index: 99999;
      transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      border: none;
      font-size: 24px;
      animation: csc-pulse 3s ease-in-out infinite;
    }
    .csc-bubble:hover {
      transform: scale(1.08);
      box-shadow: 0 6px 28px rgba(37,99,235,0.4);
    }
    .csc-bubble.open {
      transform: scale(0.9) rotate(180deg);
      animation: none;
      box-shadow: 0 4px 16px rgba(37,99,235,0.2);
    }

    .csc-container {
      position: fixed;
      bottom: 100px;
      ${CONFIG.position === 'left' ? 'left: 24px;' : 'right: 24px;'}
      width: 400px;
      height: 580px;
      max-height: calc(100vh - 130px);
      border-radius: 20px;
      overflow: hidden;
      box-shadow: 0 12px 48px rgba(0,0,0,0.12), 0 0 0 1px rgba(0,0,0,0.04);
      z-index: 99998;
      display: none;
      flex-direction: column;
      background: #f8fafc;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      animation: csc-slide-up 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      -webkit-font-smoothing: antialiased;
    }
    .csc-container.open { display: flex; }

    @media (max-width: 480px) {
      .csc-container {
        width: 100vw;
        height: 100vh;
        max-height: 100vh;
        bottom: 0;
        right: 0;
        left: 0;
        border-radius: 0;
      }
      .csc-bubble.open { display: none; }
    }

    .csc-header {
      background: ${CONFIG.color};
      color: white;
      padding: 18px 22px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .csc-header-info { display: flex; align-items: center; gap: 12px; }
    .csc-header-avatar {
      width: 36px;
      height: 36px;
      border-radius: 50%;
      background: rgba(255,255,255,0.2);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 18px;
    }
    .csc-header-title { font-size: 15px; font-weight: 600; }
    .csc-header-sub { font-size: 11px; opacity: 0.8; margin-top: 1px; display: flex; align-items: center; gap: 5px; }
    .csc-header-sub::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: #86efac; }
    .csc-close {
      background: rgba(255,255,255,0.15);
      border: none;
      color: white;
      width: 30px;
      height: 30px;
      border-radius: 50%;
      cursor: pointer;
      font-size: 14px;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: background 0.2s;
    }
    .csc-close:hover { background: rgba(255,255,255,0.3); }

    .csc-messages {
      flex: 1;
      overflow-y: auto;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .csc-messages::-webkit-scrollbar { width: 3px; }
    .csc-messages::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 3px; }

    .csc-msg {
      max-width: 85%;
      padding: 11px 15px;
      border-radius: 16px;
      font-size: 13.5px;
      line-height: 1.55;
      word-wrap: break-word;
      animation: csc-msg-in 0.25s ease-out;
    }
    .csc-msg-bot {
      background: #ffffff;
      color: #0f172a;
      align-self: flex-start;
      border-bottom-left-radius: 5px;
      border: 1px solid #e2e8f0;
      box-shadow: 0 1px 3px rgba(0,0,0,0.04);
    }
    .csc-msg-user {
      background: ${CONFIG.color};
      color: white;
      align-self: flex-end;
      border-bottom-right-radius: 5px;
      box-shadow: 0 2px 8px rgba(37,99,235,0.2);
    }
    .csc-msg-bot ul, .csc-msg-bot ol { margin: 4px 0 4px 16px; }
    .csc-msg-bot li { margin: 3px 0; }
    .csc-msg-bot strong { font-weight: 600; }

    .csc-feedback {
      margin-top: 6px;
      padding-top: 6px;
      border-top: 1px solid #f1f5f9;
      display: flex;
      gap: 4px;
      opacity: 0;
      transition: opacity 0.2s;
    }
    .csc-msg-bot:hover .csc-feedback { opacity: 1; }
    .csc-fb-btn {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      cursor: pointer;
      font-size: 12px;
      padding: 3px 7px;
      border-radius: 100px;
      transition: all 0.2s;
    }
    .csc-fb-btn:hover { background: #eff6ff; border-color: #bfdbfe; transform: scale(1.1); }

    .csc-typing {
      align-self: flex-start;
      padding: 11px 15px;
      background: white;
      border: 1px solid #e2e8f0;
      border-radius: 16px;
      border-bottom-left-radius: 5px;
      display: none;
      gap: 5px;
      align-items: center;
      box-shadow: 0 1px 3px rgba(0,0,0,0.04);
    }
    .csc-typing.show { display: flex; }
    .csc-typing-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #94a3b8;
      animation: csc-bounce 1.4s infinite ease-in-out;
    }
    .csc-typing-dot:nth-child(2) { animation-delay: 0.2s; }
    .csc-typing-dot:nth-child(3) { animation-delay: 0.4s; }

    .csc-input-area {
      padding: 14px 18px;
      border-top: 1px solid #e2e8f0;
      display: flex;
      gap: 10px;
      align-items: center;
      background: #ffffff;
    }
    .csc-input-area input {
      flex: 1;
      border: 1.5px solid #e2e8f0;
      border-radius: 100px;
      padding: 11px 18px;
      font-size: 13.5px;
      outline: none;
      background: #f8fafc;
      font-family: inherit;
      transition: all 0.2s;
    }
    .csc-input-area input:focus { border-color: ${CONFIG.color}; background: white; box-shadow: 0 0 0 3px rgba(37,99,235,0.08); }
    .csc-input-area input::placeholder { color: #94a3b8; }
    .csc-input-area button {
      width: 38px;
      height: 38px;
      border-radius: 50%;
      background: ${CONFIG.color};
      color: white;
      border: none;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 15px;
      flex-shrink: 0;
      transition: all 0.2s;
      box-shadow: 0 2px 8px rgba(37,99,235,0.25);
    }
    .csc-input-area button:disabled { opacity: 0.4; cursor: not-allowed; box-shadow: none; }
    .csc-input-area button:hover:not(:disabled) { transform: scale(1.05); }
    .csc-input-area button:active:not(:disabled) { transform: scale(0.92); }

    .csc-suggestion-btn {
      display: block;
      width: 100%;
      text-align: left;
      background: white;
      border: 1px solid #fde68a;
      border-radius: 8px;
      padding: 8px 12px;
      margin: 4px 0;
      font-size: 12px;
      cursor: pointer;
      color: #92400e;
      font-family: inherit;
      transition: all 0.2s;
    }
    .csc-suggestion-btn:hover { background: #fef3c7; transform: translateX(3px); }
  `;
  document.head.appendChild(styles);

  // ─── Create DOM ────────────────────────────────────────────────
  const bubble = document.createElement('button');
  bubble.className = 'csc-bubble';
  bubble.innerHTML = '💬';
  bubble.setAttribute('aria-label', 'Open chat');
  document.body.appendChild(bubble);

  const container = document.createElement('div');
  container.className = 'csc-container';
  container.innerHTML = `
    <div class="csc-header">
      <div class="csc-header-info">
        <div class="csc-header-avatar">🎓</div>
        <div>
          <div class="csc-header-title">${escHtml(CONFIG.title)}</div>
          <div class="csc-header-sub">Online • Always here to help</div>
        </div>
      </div>
      <button class="csc-close" aria-label="Close chat">✕</button>
    </div>
    <div class="csc-messages" id="cscMessages"></div>
    <div class="csc-typing" id="cscTyping">
      <div class="csc-typing-dot"></div>
      <div class="csc-typing-dot"></div>
      <div class="csc-typing-dot"></div>
    </div>
    <div class="csc-input-area">
      <input type="text" id="cscInput" placeholder="Type your question..." autocomplete="off">
      <button id="cscSend" aria-label="Send">➤</button>
    </div>
  `;
  document.body.appendChild(container);

  // ─── Elements ──────────────────────────────────────────────────
  const messagesEl = container.querySelector('#cscMessages');
  const typingEl = container.querySelector('#cscTyping');
  const inputEl = container.querySelector('#cscInput');
  const sendBtn = container.querySelector('#cscSend');
  const closeBtn = container.querySelector('.csc-close');

  let isOpen = false;
  let isSending = false;
  let lastQ = '';

  // ─── Toggle ────────────────────────────────────────────────────
  function toggle() {
    isOpen = !isOpen;
    container.classList.toggle('open', isOpen);
    bubble.classList.toggle('open', isOpen);
    bubble.innerHTML = isOpen ? '✕' : '💬';
    if (isOpen) {
      if (messagesEl.children.length === 0) {
        if (!CONFIG.jwt) {
          // No login token passed in (data-jwt attribute) — refuse to run
          // rather than falling back to a shared key sitting in this file's
          // source. The embedding page must supply a real login token.
          addBotMessage('This chat needs to know who you are to work. Please open it from your parent portal login.');
          inputEl.disabled = true;
          inputEl.placeholder = 'Please open this chat from your parent portal…';
          sendBtn.disabled = true;
          return;
        }
        addBotMessage(CONFIG.welcome);
      }
      inputEl.focus();
    }
  }
  bubble.addEventListener('click', toggle);
  closeBtn.addEventListener('click', toggle);

  // ─── Send Message ──────────────────────────────────────────────
  async function sendMessage() {
    lastQ = inputEl.value.trim();
    const text = inputEl.value.trim();
    if (!text || isSending) return;

    addUserMessage(text);
    inputEl.value = '';
    isSending = true;
    sendBtn.disabled = true;
    showTyping(true);

    try {
      const response = await fetch(`${CONFIG.serverUrl}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${CONFIG.jwt}`
        },
        body: JSON.stringify({
          message: text,
          school_id: CONFIG.schoolId,
          session_id: SESSION_ID,
          role: 'parent',
          metadata: { class: CONFIG.studentClass, section: CONFIG.section, branch: CONFIG.branch, admission_no: CONFIG.admissionNo, student_name: CONFIG.studentName }
        })
      });

      if (!response.ok) throw new Error(`Server error (${response.status})`);
      const data = await response.json();
      showTyping(false);
      addBotMessage(data.answer || data.response || 'Sorry, I could not process that.');
      if (data.suggestions && data.suggestions.length > 0) {
        addSuggestions(data.suggestions);
      }
    } catch (err) {
      showTyping(false);
      addBotMessage("Sorry, I'm having trouble connecting. Please try again.");
      console.error('[Chatbot Widget]', err);
    } finally {
      isSending = false;
      sendBtn.disabled = false;
    }
  }

  sendBtn.addEventListener('click', sendMessage);
  inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });

  // ─── Message Rendering ─────────────────────────────────────────
  function addUserMessage(text) {
    const div = document.createElement('div');
    div.className = 'csc-msg csc-msg-user';
    div.textContent = text;
    messagesEl.appendChild(div);
    scrollToBottom();
  }

  function addBotMessage(text) {
    const div = document.createElement('div');
    div.className = 'csc-msg csc-msg-bot';
    const fbId = 'wfb_' + Date.now() + Math.random().toString(36).substr(2,3);
    div.innerHTML = formatText(text) +
      `<div class="csc-feedback" id="${fbId}">
        <button class="csc-fb-btn" onclick="cscFeedback(1,'${fbId}',this)" title="Helpful">👍</button>
        <button class="csc-fb-btn" onclick="cscFeedback(-1,'${fbId}',this)" title="Not helpful">👎</button>
      </div>`;
    div.dataset.q = lastQ;
    div.dataset.a = text;
    messagesEl.appendChild(div);
    scrollToBottom();
  }

  // Feedback handler (global for onclick)
  window.cscFeedback = function(rating, fbId, btn) {
    const msgDiv = btn.closest('.csc-msg');
    const q = msgDiv?.dataset?.q || '';
    const a = msgDiv?.dataset?.a || '';
    const fbDiv = document.getElementById(fbId);
    fetch(CONFIG.serverUrl + '/chat/feedback', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + CONFIG.jwt},
      body: JSON.stringify({session_id: SESSION_ID, question: q, answer: a, rating: rating})
    }).then(() => {
      fbDiv.innerHTML = '<span style="font-size:10px;color:#94a3b8;">Thanks! ✓</span>';
    }).catch(() => {
      fbDiv.innerHTML = '<span style="font-size:10px;color:#94a3b8;">✓</span>';
    });
  };

  function addSuggestions(suggestions) {
    const div = document.createElement('div');
    div.className = 'csc-msg csc-msg-bot';
    div.style.maxWidth = '90%';
    let btns = suggestions.map(s =>
      `<button class="csc-suggestion-btn" onclick="document.getElementById('cscInput').value='${s.replace(/'/g, "\\'")}';document.getElementById('cscSend').click();">${escHtml(s)}</button>`
    ).join('');
    div.innerHTML = `
      <div style="background:#fffbeb;border:1px solid #fde68a;border-radius:14px;border-bottom-left-radius:5px;padding:12px 14px;">
        <p style="font-size:11px;color:#92400e;margin-bottom:6px;font-weight:600;">Did you mean:</p>
        ${btns}
      </div>
    `;
    messagesEl.appendChild(div);
    scrollToBottom();
  }

  function showTyping(show) { typingEl.classList.toggle('show', show); if (show) scrollToBottom(); }
  function scrollToBottom() { requestAnimationFrame(() => { messagesEl.scrollTop = messagesEl.scrollHeight; }); }

  // ─── Text Formatting ───────────────────────────────────────────
  function formatText(text) {
    if (!text) return '';
    text = text.replace(/(\w) (\w) (\w) /g, (m) => m.replace(/ /g, ''));
    text = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/\*(.+?)\*/g, '<em>$1</em>');
    text = text.replace(/^[-•]\s*(.+)$/gm, '<li>$1</li>');
    text = text.replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>');
    text = text.replace(/^\d+\.\s*(.+)$/gm, '<li>$1</li>');
    text = text.replace(/\n/g, '<br>');
    text = text.replace(/<br><ul>/g, '<ul>').replace(/<\/ul><br>/g, '</ul>');
    return text;
  }

  function escHtml(str) { const d = document.createElement('div'); d.textContent = str; return d.innerHTML; }
})();