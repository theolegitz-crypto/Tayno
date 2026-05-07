(() => {
  if (typeof window.__taynoMessengerCleanup === 'function') {
    window.__taynoMessengerCleanup();
  }

  if (!window.MaxApp || !document.getElementById('chat-list')) return;

  const socket = window.MaxApp.socket;
  const chatList = document.getElementById('chat-list');
  const dialogSearchEl = document.getElementById('dialog-search');
  const messagesEl = document.getElementById('messages');
  const titleEl = document.getElementById('active-chat-title');
  const titleLinkEl = document.getElementById('active-chat-title-link');
  const messageSearchEl = document.getElementById('message-search-input');
  const avatarEl = document.getElementById('active-chat-avatar');
  const typingEl = document.getElementById('typing-indicator');
  const formEl = document.getElementById('message-form');
  const bodyEl = document.getElementById('message-body');
  const attachEl = document.getElementById('message-attachment');
  const pickerInline = document.getElementById('dialog-picker-inline');
  const pickerInlineList = document.getElementById('dialog-picker-inline-list');
  const selectBar = document.getElementById('message-select-bar');
  const selectCountEl = document.getElementById('message-select-count');
  const selectClearBtn = document.getElementById('message-select-clear');
  const selectMenuTrigger = document.getElementById('message-select-menu-trigger');
  const selectMenu = document.getElementById('message-select-menu');
  const reportSelectedBtn = document.getElementById('message-report-selected');
  const deleteSelectedBtn = document.getElementById('message-delete-selected');
  const forwardHereBtn = document.getElementById('message-forward-here-btn');
  const forwardOtherBtn = document.getElementById('message-forward-other-btn');
  const forwardModal = document.getElementById('message-forward-modal');
  const forwardList = document.getElementById('message-forward-list');
  const forwardClose = document.getElementById('message-forward-close');
  const forwardCancel = document.getElementById('message-forward-cancel');
  const forwardSend = document.getElementById('message-forward-send');

  let activeChatId = null;
  let typingTimeout = null;
  const typingUsers = new Map();
  const selectedMessageIds = new Set();
  let forwardTargetsCache = null;
  const currentUserId = Number(document.body.dataset.userId || 0);
  const currentUserIsAdmin = document.body.dataset.isAdmin === '1';

  const escapeHtml = (value) => String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

  const safeLocalUrl = (value, fallback = '#') => {
    if (typeof value !== 'string') return fallback;
    if (/^\/[A-Za-z0-9_./?%#=&-]+$/.test(value)) return value;
    if (/^https:\/\/[A-Za-z0-9.-]+\//.test(value)) return value;
    return fallback;
  };

  function closeAllMessageMenus() {
    messagesEl?.querySelectorAll('.message-menu').forEach((m) => m.setAttribute('hidden', ''));
  }

  function showPickerInline() {
    if (!pickerInline) return;
    pickerInline.removeAttribute('hidden');
  }

  function hidePickerInline() {
    if (!pickerInline) return;
    pickerInline.setAttribute('hidden', '');
  }

  function updateChatUiState() {
    const hasActiveChat = Number.isInteger(activeChatId) && activeChatId > 0;
    if (messagesEl) messagesEl.style.display = hasActiveChat ? 'flex' : 'none';
    if (formEl) formEl.style.display = hasActiveChat ? 'grid' : 'none';
    if (hasActiveChat) hidePickerInline();
    else showPickerInline();
  }

  function formatTime(value) {
    const d = new Date(value);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  function updateSelectionUi() {
    if (!selectBar || !selectCountEl) return;
    const count = selectedMessageIds.size;
    if (count <= 0) {
      selectBar.setAttribute('hidden', '');
      selectCountEl.textContent = '0 сообщений';
      return;
    }
    selectBar.removeAttribute('hidden');
    selectCountEl.textContent = `${count} сообщений`;
  }

  function clearSelection() {
    selectedMessageIds.clear();
    messagesEl?.querySelectorAll('.message.selected').forEach((row) => row.classList.remove('selected'));
    updateSelectionUi();
  }

  async function postForward(targetChatIds) {
    if (!activeChatId || selectedMessageIds.size <= 0) return false;
    const response = await window.MaxApp.fetchWithCsrf('/chats/share-messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_chat_id: activeChatId,
        message_ids: Array.from(selectedMessageIds),
        target_chat_ids: targetChatIds,
      }),
    });
    if (!response.ok) return false;
    return true;
  }

  function closeForwardModal() {
    forwardModal?.setAttribute('hidden', '');
    if (forwardList) forwardList.innerHTML = '';
  }

  function renderForwardTargets(targets) {
    if (!forwardList) return;
    if (!Array.isArray(targets) || targets.length === 0) {
      forwardList.innerHTML = '<div class="empty-note">Нет доступных диалогов.</div>';
      return;
    }
    forwardList.innerHTML = '';
    targets.forEach((target) => {
      const item = document.createElement('div');
      item.className = 'track-share-item';
      const kind = target.is_group ? 'Группа' : 'Личный чат';
      item.innerHTML = `
        <div class="track-share-meta">
          <div class="track-share-name">${target.title}</div>
          <div class="track-share-kind">${kind}</div>
        </div>
        <label class="checkbox">
          <input type="checkbox" class="message-forward-check" value="${target.id}">
          Выбрать
        </label>
      `;
      forwardList.appendChild(item);
    });
  }

  async function openForwardModal() {
    if (!forwardModal || !forwardList) return;
    forwardModal.removeAttribute('hidden');
    forwardList.innerHTML = '<div class="empty-note">Загрузка диалогов...</div>';
    try {
      if (!Array.isArray(forwardTargetsCache)) {
        const response = await fetch('/chats/share/targets');
        if (!response.ok) throw new Error('targets');
        forwardTargetsCache = await response.json();
      }
      const targets = forwardTargetsCache.filter((row) => Number(row.id) !== Number(activeChatId));
      renderForwardTargets(targets);
    } catch (e) {
      forwardList.innerHTML = '<div class="empty-note">Не удалось загрузить диалоги.</div>';
    }
  }

  function parseTrackPayload(body) {
    if (typeof body !== 'string') return null;
    if (!body.startsWith('[TRACK]') || !body.endsWith('[/TRACK]')) return null;
    try {
      const raw = body.slice(7, -8);
      const payload = JSON.parse(raw);
      if (!payload || typeof payload !== 'object') return null;
      if (!payload.title || !payload.src) return null;
      return payload;
    } catch (e) {
      return null;
    }
  }

  function formatChatPreview(message) {
    if (!message) return 'Нет сообщений';
    if (message.is_deleted) return 'Сообщение удалено';

    const trackPayload = parseTrackPayload(message.body);
    if (trackPayload) return 'Музыкальный трек';

    const text = String(message.body || '').replace(/\s+/g, ' ').trim();
    if (text) return text.length > 80 ? `${text.slice(0, 77).trimEnd()}...` : text;
    if (message.attachment_type === 'image') return 'Фотография';
    if (message.attachment) return 'Вложение';
    return 'Сообщение';
  }

  function formatChatListTime(value) {
    if (!value) return '';
    const date = new Date(value);
    const now = new Date();
    if (Number.isNaN(date.getTime())) return '';
    const sameDay = date.getFullYear() === now.getFullYear()
      && date.getMonth() === now.getMonth()
      && date.getDate() === now.getDate();
    if (sameDay) {
      return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }
    return date.toLocaleDateString([], { day: '2-digit', month: '2-digit' });
  }

  function getChatElements(chatId) {
    return {
      chatItem: chatList?.querySelector(`.chat-item[data-chat-id='${chatId}']`) || null,
      pickerItem: pickerInlineList?.querySelector(`.dialog-picker-item[data-chat-id='${chatId}']`) || null,
    };
  }

  function setUnreadBadge(container, count) {
    if (!container) return;
    container.dataset.chatUnreadCount = String(count);
    let badge = container.querySelector('.chat-unread');
    if (count > 0) {
      if (!badge) {
        badge = document.createElement('span');
        badge.className = 'chat-unread';
        const row = container.querySelector('.chat-preview-row');
        row?.appendChild(badge);
      }
      badge.textContent = String(count > 99 ? '99+' : count);
      return;
    }
    badge?.remove();
  }

  function updateChatSummary(chatId, { preview, time, unreadCount } = {}) {
    const { chatItem, pickerItem } = getChatElements(chatId);
    [chatItem, pickerItem].forEach((container) => {
      if (!container) return;
      if (typeof preview === 'string') {
        const previewEl = container.querySelector('.chat-preview');
        if (previewEl) previewEl.textContent = preview;
      }
      if (typeof time === 'string') {
        let timeEl = container.querySelector('.chat-time');
        if (!timeEl && time) {
          timeEl = document.createElement('small');
          timeEl.className = 'chat-time';
          const row = container.querySelector('.chat-title-row');
          row?.appendChild(timeEl);
        }
        if (timeEl) {
          if (time) timeEl.textContent = time;
          else timeEl.remove();
        }
      }
      if (typeof unreadCount === 'number') {
        setUnreadBadge(container, unreadCount);
      }
    });
  }

  function getUnreadCount(chatId) {
    const { chatItem, pickerItem } = getChatElements(chatId);
    const raw = chatItem?.dataset.chatUnreadCount || pickerItem?.dataset.chatUnreadCount || '0';
    const value = Number(raw);
    return Number.isFinite(value) && value > 0 ? value : 0;
  }

  function moveChatToTop(chatId) {
    const { chatItem, pickerItem } = getChatElements(chatId);
    if (chatItem?.parentElement) {
      chatItem.parentElement.prepend(chatItem);
    }
    if (pickerItem?.parentElement) {
      pickerItem.parentElement.prepend(pickerItem);
    }
  }

  function renderMessage(message) {
    const isMine = message.user_id === currentUserId;
    const item = document.createElement('div');
    item.className = `message ${isMine ? 'mine' : 'theirs'}`;
    item.dataset.messageId = message.id;

    let attachmentHtml = '';
    if (message.attachment) {
      const fileUrl = safeLocalUrl(`/static/uploads/${message.attachment}`, '/static/uploads/default-avatar.svg');
      attachmentHtml = message.attachment_type === 'image'
        ? `<div><img src="${fileUrl}" style="max-width:220px;border-radius:10px" alt="attachment"></div>`
        : `<div><a href="${fileUrl}" target="_blank" rel="noopener noreferrer">Вложение</a></div>`;
    }

    const edited = message.edited_at ? ' (изменено)' : '';
    const pinBadge = message.is_pinned ? ' [ЗАКРЕП]' : '';

    const trackPayload = parseTrackPayload(message.body);
    let bodyHtml = `<div class="body">${escapeHtml(message.body || '')}${edited}</div>`;
    if (trackPayload) {
      const coverUrl = safeLocalUrl(trackPayload.cover, '');
      const coverHtml = coverUrl
        ? `<img src="${coverUrl}" alt="cover" style="width:40px;height:40px;border-radius:8px;object-fit:cover;border:1px solid rgba(42,127,255,.24)">`
        : `<div style="width:40px;height:40px;border-radius:8px;background:linear-gradient(145deg,#6fb5ff,#2a7fff);display:grid;place-items:center;color:#fff;font-weight:800">♪</div>`;
      const duration = trackPayload.duration ? `<small style="color:#6f8199">${escapeHtml(trackPayload.duration)}</small>` : '';
      bodyHtml = `
        <div class="body" style="margin-top:4px">
          <div style="display:grid;grid-template-columns:auto 1fr auto;gap:8px;align-items:center;padding:8px;border:1px solid rgba(42,127,255,.2);border-radius:10px;background:rgba(255,255,255,.45)">
            ${coverHtml}
            <div style="min-width:0">
              <div style="font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(trackPayload.title)}</div>
              <small style="color:#6f8199">Музыкальный трек</small>
            </div>
            ${duration}
          </div>
        </div>
      `;
      attachmentHtml = '';
    }

    const author = escapeHtml(message.author_name || message.username || 'Пользователь');
    const avatarSrc = message.avatar
      ? safeLocalUrl(`/static/uploads/${message.avatar}`, '/static/uploads/default-avatar.svg')
      : '/static/uploads/default-avatar.svg';
    const profileUrl = safeLocalUrl(message.author_profile_url || '#');
    const canDelete = (isMine || currentUserIsAdmin) && !message.is_deleted;
    item.innerHTML = `
      <div class="message-row">
        <button type="button" class="message-select-toggle" data-message-id="${message.id}" aria-label="Выбрать сообщение">
          <i class="fa-solid fa-check"></i>
        </button>
        <img class="message-avatar" src="${avatarSrc}" alt="avatar">
        <div class="message-content">
          <div class="message-head-row">
            <a class="message-author" href="${profileUrl}"><strong>${author}</strong></a>${pinBadge}
            <div class="message-menu-wrap">
              <button type="button" class="message-menu-trigger" aria-label="Меню сообщения"><i class="fa-solid fa-ellipsis"></i></button>
              <div class="message-menu" hidden>
                <button type="button" class="message-menu-item" data-action="report" data-message-id="${message.id}"><i class="fa-regular fa-flag"></i> Пожаловаться</button>
                ${canDelete ? `<button type="button" class="message-menu-item danger" data-action="delete" data-message-id="${message.id}"><i class="fa-regular fa-trash-can"></i> Удалить</button>` : ''}
              </div>
            </div>
          </div>
          ${bodyHtml}
          ${attachmentHtml}
        </div>
        <div class="meta">${formatTime(message.created_at)}</div>
      </div>
    `;

    const toggleSelection = () => {
      if (selectedMessageIds.has(message.id)) {
        selectedMessageIds.delete(message.id);
        item.classList.remove('selected');
      } else {
        selectedMessageIds.add(message.id);
        item.classList.add('selected');
      }
      updateSelectionUi();
    };

    const selectToggle = item.querySelector('.message-select-toggle');
    selectToggle?.addEventListener('click', (event) => {
      event.stopPropagation();
      toggleSelection();
    });

    const menuTrigger = item.querySelector('.message-menu-trigger');
    const menu = item.querySelector('.message-menu');
    menuTrigger?.addEventListener('click', (event) => {
      event.stopPropagation();
      const isHidden = menu?.hasAttribute('hidden');
      closeAllMessageMenus();
      if (isHidden) menu?.removeAttribute('hidden');
      else menu?.setAttribute('hidden', '');
    });

    item.querySelectorAll('.message-menu-item').forEach((btn) => {
      btn.addEventListener('click', async (event) => {
        event.stopPropagation();
        const action = btn.getAttribute('data-action');
        if (action === 'report') {
          showGlassToast('Жалоба отправлена');
        }
        if (action === 'delete') {
          await window.MaxApp.fetchWithCsrf(`/chats/message/delete/${message.id}`, { method: 'POST' });
        }
        menu?.setAttribute('hidden', '');
      });
    });

    item.addEventListener('click', (event) => {
      if (event.target.closest('a, button, input, textarea, select, label, .message-menu, .message-menu-wrap')) {
        return;
      }
      toggleSelection();
    });

    return item;
  }

  async function loadMessages(chatId) {
    const response = await fetch(`/chats/messages/${chatId}`);
    if (!response.ok) return;
    const data = await response.json();
    clearSelection();
    closeAllMessageMenus();
    messagesEl.innerHTML = '';
    data.forEach((message) => messagesEl.appendChild(renderMessage(message)));
    messagesEl.scrollTop = messagesEl.scrollHeight;

    if (socket) {
      data.forEach((m) => socket.emit('read_message', { message_id: m.id }));
    }
    updateChatSummary(chatId, { unreadCount: 0 });
  }

  function activateChat(chatItem) {
    [...document.querySelectorAll('.chat-item')].forEach((el) => el.classList.remove('active'));
    chatItem.classList.add('active');
    activeChatId = Number(chatItem.dataset.chatId);
    titleEl.textContent = chatItem.dataset.chatTitle || chatItem.querySelector('.chat-title')?.textContent || `Чат ${activeChatId}`;
    if (titleLinkEl) titleLinkEl.href = chatItem.dataset.chatProfileUrl || '#';
    if (avatarEl) avatarEl.src = chatItem.dataset.chatAvatar || '/static/uploads/default-avatar.svg';
    if (messageSearchEl) messageSearchEl.value = '';

    typingUsers.clear();
    if (typingEl) typingEl.textContent = '';

    hidePickerInline();
    closeAllMessageMenus();
    updateChatUiState();
    updateChatSummary(activeChatId, { unreadCount: 0 });
    loadMessages(activeChatId);
    if (socket) socket.emit('join_chat', { chat_id: activeChatId });
  }

  chatList.addEventListener('click', (event) => {
    const item = event.target.closest('.chat-item');
    if (!item) return;
    activateChat(item);
  });

  pickerInlineList?.addEventListener('click', (event) => {
    const item = event.target.closest('.dialog-picker-item');
    if (!item) return;
    const chatId = item.dataset.chatId;
    if (!chatId) return;
    const chatItem = chatList.querySelector(`.chat-item[data-chat-id='${chatId}']`);
    if (chatItem) activateChat(chatItem);
  });

  dialogSearchEl?.addEventListener('input', () => {
    const query = dialogSearchEl.value.trim().toLowerCase();
    [...chatList.querySelectorAll('.chat-item')].forEach((item) => {
      const title = item.querySelector('.chat-title')?.textContent?.toLowerCase() || '';
      const kind = item.querySelector('.chat-kind')?.textContent?.toLowerCase() || '';
      const preview = item.querySelector('.chat-preview')?.textContent?.toLowerCase() || '';
      item.style.display = title.includes(query) || kind.includes(query) || preview.includes(query) ? '' : 'none';
    });
  });

  formEl?.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!activeChatId) return;

    const formData = new FormData();
    formData.append('csrf_token', window.MaxApp.csrfToken);
    formData.append('body', bodyEl.value);
    if (attachEl.files[0]) formData.append('attachment', attachEl.files[0]);

    const response = await fetch(`/chats/message/${activeChatId}`, {
      method: 'POST',
      body: formData,
      headers: { 'X-CSRFToken': window.MaxApp.csrfToken },
    });

    if (response.ok) {
      bodyEl.value = '';
      attachEl.value = '';
    }
  });

  bodyEl?.addEventListener('input', () => {
    if (!socket || !activeChatId) return;
    socket.emit('typing', { chat_id: activeChatId, is_typing: true });
    if (typingTimeout) clearTimeout(typingTimeout);
    typingTimeout = setTimeout(() => {
      socket.emit('typing', { chat_id: activeChatId, is_typing: false });
    }, 800);
  });

  const socketHandlers = [];
  const bindSocket = (eventName, handler) => {
    if (!socket) return;
    socket.on(eventName, handler);
    socketHandlers.push([eventName, handler]);
  };

  bindSocket('new_message', (message) => {
    const preview = formatChatPreview(message);
    const time = formatChatListTime(message.created_at);
    const nextUnread = message.chat_id === activeChatId || message.user_id === currentUserId
      ? 0
      : getUnreadCount(message.chat_id) + 1;

    updateChatSummary(message.chat_id, { preview, time, unreadCount: nextUnread });
    moveChatToTop(message.chat_id);

    if (message.chat_id !== activeChatId) return;
    messagesEl.appendChild(renderMessage(message));
    messagesEl.scrollTop = messagesEl.scrollHeight;
    socket?.emit('read_message', { message_id: message.id });
  });

  bindSocket('message_edited', (message) => {
    if (message.chat_id !== activeChatId) return;
    loadMessages(activeChatId);
  });

  bindSocket('message_deleted', (payload) => {
    if (payload.chat_id !== activeChatId) return;
    selectedMessageIds.delete(payload.id);
    loadMessages(activeChatId);
  });

  bindSocket('message_pinned', (message) => {
    if (message.chat_id !== activeChatId) return;
    loadMessages(activeChatId);
  });

  bindSocket('typing', (payload) => {
    if (payload.chat_id !== activeChatId) return;
    if (!typingEl) return;

    if (payload.is_typing) {
      typingUsers.set(payload.user_id, payload.username);
    } else {
      typingUsers.delete(payload.user_id);
    }

    const users = Array.from(typingUsers.values());
    if (users.length === 0) {
      typingEl.textContent = '';
    } else {
      typingEl.textContent = users.length === 1 ? `${users[0]} печатает...` : `${users.join(', ')} печатают...`;
    }
  });

  window.__taynoMessengerCleanup = () => {
    if (!socket) return;
    socketHandlers.forEach(([eventName, handler]) => socket.off(eventName, handler));
  };

  messagesEl?.addEventListener('click', (event) => {
    if (event.target.closest('.message-menu-wrap')) return;
    closeAllMessageMenus();
  });

  messagesEl?.addEventListener('scroll', () => {
    closeAllMessageMenus();
  });

  document.addEventListener('click', (event) => {
    if (event.target.closest('.message-menu-wrap')) return;
    if (event.target.closest('#message-select-menu')) return;
    closeAllMessageMenus();
  });

  selectClearBtn?.addEventListener('click', () => {
    clearSelection();
    selectMenu?.setAttribute('hidden', '');
  });

  selectMenuTrigger?.addEventListener('click', () => {
    if (!selectMenu) return;
    if (selectMenu.hasAttribute('hidden')) selectMenu.removeAttribute('hidden');
    else selectMenu.setAttribute('hidden', '');
  });

  reportSelectedBtn?.addEventListener('click', () => {
    if (selectedMessageIds.size <= 0) return;
    showGlassToast(`Жалоба отправлена (${selectedMessageIds.size})`);
    selectMenu?.setAttribute('hidden', '');
  });

  deleteSelectedBtn?.addEventListener('click', async () => {
    if (selectedMessageIds.size <= 0) return;
    const ids = Array.from(selectedMessageIds);
    for (const messageId of ids) {
      await window.MaxApp.fetchWithCsrf(`/chats/message/delete/${messageId}`, { method: 'POST' });
    }
    clearSelection();
    selectMenu?.setAttribute('hidden', '');
  });

  forwardHereBtn?.addEventListener('click', async () => {
    if (selectedMessageIds.size <= 0 || !activeChatId) return;
    const ok = await postForward([activeChatId]);
    if (!ok) {
      showGlassToast('Не удалось переслать');
      return;
    }
    showGlassToast('Сообщения пересланы');
    clearSelection();
    selectMenu?.setAttribute('hidden', '');
  });

  forwardOtherBtn?.addEventListener('click', () => {
    if (selectedMessageIds.size <= 0) return;
    openForwardModal();
  });

  forwardClose?.addEventListener('click', closeForwardModal);
  forwardCancel?.addEventListener('click', closeForwardModal);
  forwardModal?.addEventListener('click', (event) => {
    if (event.target === forwardModal) closeForwardModal();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeForwardModal();
  });

  forwardSend?.addEventListener('click', async () => {
    if (!forwardList) return;
    const checked = Array.from(forwardList.querySelectorAll('.message-forward-check:checked'));
    const targetIds = checked.map((node) => Number(node.value)).filter((value) => Number.isInteger(value) && value > 0);
    if (!targetIds.length) {
      showGlassToast('Выберите хотя бы один диалог');
      return;
    }
    const ok = await postForward(targetIds);
    if (!ok) {
      showGlassToast('Не удалось переслать');
      return;
    }
    showGlassToast('Сообщения пересланы');
    clearSelection();
    selectMenu?.setAttribute('hidden', '');
    closeForwardModal();
  });

  const initialId = window.TAYNO_INITIAL_CHAT_ID;
  if (initialId) {
    const candidate = document.querySelector(`.chat-item[data-chat-id='${initialId}']`);
    if (candidate) {
      activateChat(candidate);
      return;
    }
  }

  activeChatId = null;
  titleEl.textContent = '';
  if (titleLinkEl) titleLinkEl.href = '#';
  updateChatUiState();

  messageSearchEl?.addEventListener('input', () => {
    const query = messageSearchEl.value.trim().toLowerCase();
    const rows = messagesEl?.querySelectorAll('.message') || [];
    rows.forEach((row) => {
      const text = (row.textContent || '').toLowerCase();
      row.style.display = !query || text.includes(query) ? '' : 'none';
    });
  });
})();
