const socket = io();
const uiSeed = window.uiSeed || {};
const chatUser = window.chatUser || {};
const role = chatUser.role || uiSeed.role || "client";
const isStaff = role === "staff";
const isClient = !isStaff;
const currentUserId = chatUser.id;

const orgProfile = uiSeed.orgProfile || {};
const orgShortName = orgProfile.short_name || orgProfile.name || "УК";
const orgAvatar = orgProfile.avatar_letter || orgShortName.charAt(0) || "У";
const orgGreeting = (orgProfile.auto_messages && orgProfile.auto_messages.greeting) || "";
const userProfile = window.userProfile || {};

const dialogs = isStaff ? (uiSeed.clients || []).map((dialog) => ({ ...dialog })) : [];
const dialogMeta = new Map(dialogs.map((dialog) => [dialog.id, { ...dialog }]));
const profilesMap = isStaff ? { ...(uiSeed.clientProfiles || {}) } : {};

const state = {
  filter: "Все",
  search: "",
  currentClientId: isStaff
    ? uiSeed.currentClientId || dialogs[0]?.id || null
    : uiSeed.clientProfile?.id || null,
  isClientProfileOpen: false,
  isMobileSidebarOpen: false,
  mobileView: "chat",
};

if (isStaff) {
  state.currentDialog = dialogs.find((dialog) => dialog.id === state.currentClientId) || dialogs[0] || null;
  const initialWidth = typeof window !== "undefined" ? window.innerWidth || document.documentElement?.clientWidth || 0 : 0;
  if (initialWidth <= 768) {
    state.mobileView = "list";
    state.isMobileSidebarOpen = true;
  }
} else {
  state.currentDialog = null;
}

const bodyEl = document.body;
if (bodyEl) {
  bodyEl.dataset.role = role;
  bodyEl.dataset.clientProfileOpen = "false";
  bodyEl.dataset.sidebar = "closed";
  bodyEl.dataset.mobileView = "chat";
}

const chatTitle = document.getElementById("chatTitle");
const chatSubtitle = document.getElementById("chatSubtitle");
const chatStatusIndicator = document.getElementById("chatStatusIndicator");
const chatStatusDot = document.getElementById("chatStatusDot");
const chatStatusText = document.getElementById("chatStatusText");
const chatContact = document.getElementById("chatContact");
const messageList = document.getElementById("messageList");
const messageForm = document.getElementById("messageForm");
const messageInput = document.getElementById("messageInput");
const attachButton = document.getElementById("attachButton");
const fileInput = document.getElementById("fileInput");
const emojiButtons = document.querySelectorAll("#emojiButton");
const dialogList = document.getElementById("dialogList");
const dialogSearch = document.getElementById("dialogSearch");
const filterChips = document.querySelectorAll(".chip");
const themeToggle = document.getElementById("themeToggle");
const avatarButton = document.querySelector("[data-avatar-button]");
const staffChatAvatar = document.getElementById("chatAvatar");
const clientProfilePanel = document.getElementById("clientProfilePanel");
const clientProfileOverlay = document.getElementById("clientProfileOverlay");
const clientProfileClose = document.getElementById("clientProfileClose");
const clientProfileCard = document.getElementById("clientProfileCard");
const clientProfileTitle = document.getElementById("clientProfileTitle");
const clientProfileStatus = document.getElementById("clientProfileStatus");
const clientProfileStatusDot = document.getElementById("clientProfileStatusDot");
const clientProfileStatusText = document.getElementById("clientProfileStatusText");
const selfPanel = document.getElementById("selfPanel");
const selfPanelClose = document.getElementById("selfPanelClose");
const selfPanelBackdrop = document.getElementById("selfPanelBackdrop");
const selfPanelContent = document.getElementById("selfPanelContent");
const settingsLink = document.querySelector(".client-settings-btn")?.getAttribute("href") || "#";
const orgPanel = document.getElementById("orgPanel");
const orgPanelButton = document.getElementById("orgPanelButton");
const orgPanelClose = document.getElementById("orgPanelClose");
const orgPanelBackdrop = document.getElementById("orgPanelBackdrop");
const orgPanelContent = document.getElementById("orgPanelContent");
const mobileSidebarOpenBtn = document.getElementById("mobileSidebarOpen");
const mobileSidebarCloseBtn = document.getElementById("mobileSidebarClose");
const mobileChatBackBtn = document.getElementById("mobileChatBack");
const workspaceOverlay = document.getElementById("workspaceOverlay");

const escapeHTML = (value = "") =>
  String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

const formatAccountLetter = (value) => {
  if (!value) return "К";
  const letter = value.trim().charAt(0);
  return letter ? letter.toUpperCase() : "К";
};

const getActiveProfile = () => {
  if (!isStaff) return null;
  const id = state.currentClientId;
  if (!id) return null;
  if (profilesMap[id]) {
    return profilesMap[id];
  }
  const dialog = dialogs.find((item) => item.id === id);
  if (!dialog) return null;
  const [accountNumber, ...rest] = (dialog.account || "").split(":");
  const fallback = {
    id,
    account: dialog.account || "",
    account_number: (accountNumber || "").trim(),
    last_name: (rest.join(":") || "").trim(),
    initials: "",
    phone: "",
    email: "",
    address: "",
    history: [],
  };
  profilesMap[id] = fallback;
  return fallback;
};

const formatFullName = (profile) => {
  if (!profile) return "";
  if (profile.last_name && profile.initials) {
    return `${profile.last_name} ${profile.initials}`.trim();
  }
  if (profile.account) {
    const [, ...nameParts] = profile.account.split(":");
    return nameParts.join(":").trim();
  }
  return "";
};

const formatProfileValue = (value) => {
  if (!value) return "—";
  return String(value).trim() || "—";
};

const getViewportWidth = () =>
  window.innerWidth || document.documentElement?.clientWidth || document.body?.clientWidth || 0;

const syncWorkspaceLayout = () => {
  if (!bodyEl || !isStaff) return;
  bodyEl.dataset.sidebar = state.isMobileSidebarOpen ? "open" : "closed";
  bodyEl.dataset.mobileView = state.mobileView || "chat";
};

const handleResponsiveLayout = () => {
  if (!isStaff) return;
  const width = getViewportWidth();
  if (width > 1024) {
    state.isMobileSidebarOpen = false;
    state.mobileView = "chat";
  } else if (width > 768) {
    state.mobileView = "chat";
  } else {
    state.isMobileSidebarOpen = state.mobileView === "list";
  }
  syncWorkspaceLayout();
};

const openSidebarForViewport = () => {
  if (!isStaff) return;
  const width = getViewportWidth();
  if (width <= 768) {
    state.mobileView = "list";
  }
  state.isMobileSidebarOpen = true;
  syncWorkspaceLayout();
};

const closeSidebarForViewport = () => {
  if (!isStaff) return;
  const width = getViewportWidth();
  if (width <= 768) {
    state.mobileView = "chat";
  }
  state.isMobileSidebarOpen = false;
  syncWorkspaceLayout();
};

const goBackToDialogList = () => {
  if (!isStaff) return;
  state.mobileView = "list";
  state.isMobileSidebarOpen = true;
  syncWorkspaceLayout();
};

const showChatOnMobile = () => {
  if (!isStaff) return;
  state.mobileView = "chat";
  state.isMobileSidebarOpen = false;
  syncWorkspaceLayout();
};

const applyAvatarContent = (element, src, fallback = "") => {
  if (!element) return;
  if (src) {
    element.innerHTML = `<img src="${escapeHTML(src)}" alt="Аватар" />`;
  } else {
    element.textContent = fallback;
  }
};

const applyStatusIndicator = (dotEl, textEl, text, isOnline) => {
  if (textEl) {
    textEl.textContent = text;
  }
  if (dotEl) {
    dotEl.classList.toggle("status-dot--offline", !isOnline);
  }
};

const setChatStatus = (text, isOnline) => {
  if (!chatStatusIndicator) return;
  applyStatusIndicator(chatStatusDot, chatStatusText, text, isOnline);
};

const setClientProfileStatus = (text, isOnline) => {
  if (!clientProfileStatus) return;
  applyStatusIndicator(clientProfileStatusDot, clientProfileStatusText, text, isOnline);
};

const renderSelfPanelContent = () => {
  if (!selfPanelContent) return;
  const profile = userProfile || {};
  const accountTitle = profile.account || chatUser.name || "Ваш профиль";
  const fio =
    profile.last_name && profile.initials
      ? `${profile.last_name} ${profile.initials}`
      : accountTitle.split(":").slice(1).join(":").trim() || accountTitle;
  const fieldRows = [
    { label: "Лицевой счёт", value: profile.account_number || accountTitle },
    { label: "ФИО", value: fio },
    { label: "Телефон", value: profile.phone },
    { label: "Email", value: profile.email },
    { label: "Адрес", value: profile.address },
  ];
  const fieldsMarkup = fieldRows
    .map(
      (row) => `
        <div class="self-panel-field">
          <label>${row.label}</label>
          <span>${escapeHTML(formatProfileValue(row.value))}</span>
        </div>
      `
    )
    .join("");
  const greeting = profile.notes?.[0] || "";
  const avatarMarkup = profile.avatar_url
    ? `<div class="avatar avatar--me avatar--xl"><img src="${escapeHTML(profile.avatar_url)}" alt="Аватар профиля" /></div>`
    : `<div class="avatar avatar--me avatar--xl">${formatAccountLetter(accountTitle)}</div>`;
  selfPanelContent.innerHTML = `
    <section class="self-panel-card">
      <div class="self-panel-head">
        ${avatarMarkup}
        <div>
          <h2>${escapeHTML(accountTitle)}</h2>
          <p class="status-text">${escapeHTML(profile.email || profile.phone || "")}</p>
        </div>
      </div>
      <div class="self-panel-fields">
        ${fieldsMarkup}
      </div>
      ${
        greeting
          ? `<p class="status-text">${escapeHTML(greeting)}</p>`
          : ""
      }
      ${
        settingsLink && settingsLink !== "#"
          ? `<a class="self-panel-settings" href="${settingsLink}">Открыть настройки</a>`
          : ""
      }
    </section>
  `;
};

const openSelfPanel = () => {
  if (!selfPanel) return;
  renderSelfPanelContent();
  selfPanel.classList.add("is-open");
  selfPanelBackdrop?.classList.add("is-visible");
};

const closeSelfPanel = () => {
  selfPanel?.classList.remove("is-open");
  selfPanelBackdrop?.classList.remove("is-visible");
};

const renderClientProfilePanel = () => {
  if (!isStaff || !clientProfileCard) return;
  const profile = getActiveProfile();
  if (!profile) {
    setClientProfileStatus("Оффлайн", false);
    if (clientProfileTitle) {
      clientProfileTitle.textContent = "Профиль клиента";
    }
    clientProfileCard.innerHTML = `<p class="empty-state">Выберите диалог, чтобы открыть карточку клиента</p>`;
    return;
  }
  const fio = formatFullName(profile);
  const accountTitle =
    profile.account ||
    [profile.account_number, fio].filter((chunk) => chunk && chunk.length).join(": ");
  if (clientProfileTitle) {
    clientProfileTitle.textContent = accountTitle || "Профиль клиента";
  }
  setClientProfileStatus("Онлайн", true);
  const addressValue = formatProfileValue(profile.address);
  const profileAvatar = profile.avatar_url
    ? `<div class="client-profile-avatar"><img src="${escapeHTML(profile.avatar_url)}" alt="Аватар клиента" /></div>`
    : `<div class="client-profile-avatar">${formatAccountLetter(profile.account || fio)}</div>`;
  const historyItems = Array.isArray(profile.history) ? profile.history.slice(0, 5) : [];
  const historyMarkup = historyItems.length
    ? `<ul class="client-history__list">
        ${historyItems
          .map((entry, index) => {
            const title =
              entry.title ||
              entry.subject ||
              entry.preview ||
              `Обращение #${entry.id || index + 1}`;
            const metaParts = [
              entry.status,
              entry.date || entry.time || entry.created_at,
            ].filter(Boolean);
            return `
              <li class="client-history__item">
                <p class="client-history__title">${escapeHTML(formatProfileValue(title))}</p>
                ${
                  metaParts.length
                    ? `<p class="client-history__meta">${escapeHTML(metaParts.join(" · "))}</p>`
                    : ""
                }
              </li>
            `;
          })
          .join("")}
      </ul>`
    : `<p class="client-history__empty">История обращений пока отсутствует</p>`;

  const fieldMarkup = (label, value, multiline = false) => `
    <div class="client-field">
      <p class="client-field__label">${label}</p>
      <p class="client-field__value${multiline ? " client-field__value--multiline" : ""}">
        ${multiline ? escapeHTML(value).replace(/\n/g, "<br>") : escapeHTML(value)}
      </p>
    </div>
  `;

  clientProfileCard.innerHTML = `
    <section class="client-card">
      <div class="client-card__header">
        ${profileAvatar}
        <div>
          <p class="client-card__label">Карточка клиента</p>
          <h2>${escapeHTML(accountTitle || "—")}</h2>
        </div>
      </div>
      <div class="client-card__fields">
        ${fieldMarkup("Лицевой счёт", formatProfileValue(profile.account || profile.account_number))}
        ${fieldMarkup("ФИО", fio || "—")}
        ${fieldMarkup("Телефон", formatProfileValue(profile.phone))}
        ${fieldMarkup("Email", formatProfileValue(profile.email))}
        ${fieldMarkup("Адрес проживания", addressValue, true)}
      </div>
      <div class="client-history">
        <p class="client-card__label">История обращений</p>
        ${historyMarkup}
      </div>
    </section>
  `;
};

const setClientProfileState = (isOpen) => {
  if (!isStaff) return;
  state.isClientProfileOpen = isOpen;
  if (bodyEl) {
    bodyEl.dataset.clientProfileOpen = isOpen ? "true" : "false";
  }
  clientProfilePanel?.classList.toggle("is-open", isOpen);
  clientProfilePanel?.setAttribute("aria-hidden", isOpen ? "false" : "true");
  clientProfileOverlay?.classList.toggle("is-visible", isOpen);
  if (isOpen) {
    renderClientProfilePanel();
  }
};

const openClientProfile = () => {
  if (!isStaff || !state.currentClientId) return;
  setClientProfileState(true);
};

const closeClientProfile = () => {
  if (!isStaff) return;
  setClientProfileState(false);
};

const initClientProfileSwipe = () => {
  if (!clientProfilePanel) return;
  let startX = null;
  clientProfilePanel.addEventListener("touchstart", (event) => {
    startX = event.touches[0]?.clientX ?? null;
  });
  clientProfilePanel.addEventListener("touchmove", (event) => {
    if (startX === null) return;
    const deltaX = event.touches[0]?.clientX - startX;
    if (deltaX > 80) {
      startX = null;
      closeClientProfile();
    }
  });
  clientProfilePanel.addEventListener("touchend", () => {
    startX = null;
  });
  clientProfilePanel.addEventListener("touchcancel", () => {
    startX = null;
  });
};

const formatBytes = (size) => {
  if (!size) return "";
  const units = ["Б", "КБ", "МБ", "ГБ"];
  const power = Math.min(Math.floor(Math.log(size) / Math.log(1024)), units.length - 1);
  const value = size / 1024 ** power;
  return `${value.toFixed(value >= 10 || power === 0 ? 0 : 1)} ${units[power]}`;
};

const renderFile = (message, container) => {
  const info = message.file;
  if (!info) return;
  if (message.type === "image") {
    const media = document.createElement("div");
    media.className = "bubble__media";
    const img = document.createElement("img");
    img.src = info.url;
    img.alt = info.name;
    media.appendChild(img);
    container.appendChild(media);
    return;
  }
  if (message.type === "video") {
    const media = document.createElement("div");
    media.className = "bubble__media";
    const video = document.createElement("video");
    video.controls = true;
    video.src = info.url;
    media.appendChild(video);
    container.appendChild(media);
    return;
  }
  if (message.type === "audio") {
    const media = document.createElement("div");
    media.className = "bubble__media";
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.src = info.url;
    media.appendChild(audio);
    container.appendChild(media);
    return;
  }
  const link = document.createElement("a");
  link.href = info.url;
  link.target = "_blank";
  link.rel = "noopener";
  link.className = "bubble__file";
  link.textContent = info.name;
  const size = formatBytes(info.size);
  if (size) {
    const span = document.createElement("span");
    span.textContent = size;
    span.style.marginLeft = "auto";
    span.style.fontSize = "0.8rem";
    span.style.color = "#53676f";
    link.appendChild(span);
  }
  container.appendChild(link);
};

const renderMessage = (message = {}) => {
  if (!messageList) return;
  const bubble = document.createElement("article");
  bubble.className = "bubble";
  const isOwn = message.sender_id && message.sender_id === currentUserId;
  bubble.classList.add(isOwn ? "bubble--outgoing" : "bubble--incoming");

  if (message.author) {
    const author = document.createElement("p");
    author.className = "bubble__author";
    author.textContent = message.author;
    bubble.appendChild(author);
  }

  if (message.type === "text" && message.body) {
    const text = document.createElement("p");
    text.className = "bubble__text";
    text.textContent = message.body;
    bubble.appendChild(text);
  } else if (message.file) {
    renderFile(message, bubble);
  }

  if (message.body && message.file) {
    const caption = document.createElement("p");
    caption.className = "bubble__text";
    caption.textContent = message.body;
    bubble.appendChild(caption);
  }

  const meta = document.createElement("p");
  meta.className = "bubble__meta";
  if (isOwn) {
    const statusIcon = document.createElement("span");
    statusIcon.className = `status-icon status-icon--${message.status || "sent"}`;
    meta.appendChild(statusIcon);
  }
  const time = document.createElement("span");
  time.textContent = message.timestamp || "";
  meta.appendChild(time);
  bubble.appendChild(meta);

  messageList.appendChild(bubble);
  messageList.scrollTop = messageList.scrollHeight;
};

const renderHistory = (history = []) => {
  if (!messageList) return;
  messageList.innerHTML = "";
  history.forEach((item) => renderMessage(item));
};

const getDialogCollection = () => {
  if (!isStaff) return [];
  return dialogs.map((dialog) => ({
    ...dialog,
    ...dialogMeta.get(dialog.id),
  }));
};

const renderDialogs = () => {
  if (!dialogList || !isStaff) {
    if (dialogList) {
      dialogList.innerHTML = "";
    }
    return;
  }
  const query = state.search.trim().toLowerCase();
  const filtered = getDialogCollection().filter((dialog) => {
    const meta = dialogMeta.get(dialog.id) || dialog;
    const matchesFilter =
      state.filter !== "Непрочитанные" || (meta.unread || 0) > 0;
    const haystack = `${dialog.account} ${meta.preview || ""}`.toLowerCase();
    const matchesSearch = !query || haystack.includes(query);
    return matchesFilter && matchesSearch;
  });
  if (!filtered.length) {
    dialogList.innerHTML = `<article class="dialog-card">Диалоги не найдены</article>`;
    return;
  }
  dialogList.innerHTML = "";
  filtered.forEach((dialog) => {
    const meta = dialogMeta.get(dialog.id) || dialog;
    const title = escapeHTML(dialog.account || "");
    const preview = escapeHTML(meta.preview || "Сообщений нет");
    const time = escapeHTML(meta.time || "");
    const statusText = meta.unread ? "Новое сообщение" : preview || "Сообщений нет";
    const statusClass = `dialog-card__status${meta.unread ? " is-unread" : ""}`;
     const profile = profilesMap[dialog.id] || {};
     const avatarSrc = profile.avatar_url || dialog.avatar_url;
     const avatarFallback = formatAccountLetter(dialog.account);
     const avatarMarkup = avatarSrc
       ? `<img src="${escapeHTML(avatarSrc)}" alt="Аватар клиента" />`
       : escapeHTML(avatarFallback);
    const card = document.createElement("article");
    card.className = "dialog-card";
    if (state.currentDialog?.id === dialog.id) {
      card.classList.add("is-active");
    }
    card.dataset.dialogId = dialog.id;
    card.innerHTML = `
      <div class="dialog-card__head">
        <div class="dialog-card__avatar">${avatarMarkup}</div>
        <div class="dialog-card__body">
          <div class="dialog-card__main">
            <p class="dialog-card__title">${title}</p>
            <div class="dialog-card__meta">
              <span>${time || "—"}</span>
              ${meta.unread ? '<span class="unread-dot"></span>' : ""}
            </div>
          </div>
          <p class="${statusClass}">${statusText}</p>
        </div>
      </div>
    `;
    card.addEventListener("click", () => selectDialog(dialog.id));
    dialogList.appendChild(card);
  });
};

const updateChatHeader = () => {
  if (!chatTitle || !chatSubtitle) return;
  if (isClient) {
    if (orgPanelButton) {
      orgPanelButton.textContent = orgAvatar;
    }
    chatTitle.textContent = orgShortName;
    chatSubtitle.textContent = orgGreeting;
    setChatStatus("Онлайн", true);
    return;
  }
  const dialog = state.currentDialog;
  if (!dialog) {
    chatTitle.textContent = "Выберите диалог";
    chatSubtitle.textContent = "Нет активного клиента";
    if (staffChatAvatar) {
      applyAvatarContent(staffChatAvatar, null, "УК");
    }
    setChatStatus("Оффлайн", false);
    return;
  }
  const meta = dialogMeta.get(dialog.id) || dialog;
  const profile = profilesMap[dialog.id] || {};
  const avatarSrc = profile.avatar_url || dialog.avatar_url;
  applyAvatarContent(staffChatAvatar, avatarSrc, formatAccountLetter(dialog.account));
  chatTitle.textContent = dialog.account;
  chatSubtitle.textContent = meta.preview || "Сообщений нет";
  setChatStatus("Онлайн", true);
};

const renderOrgPanelContent = () => {
  if (!orgPanelContent) return;
  const logoMarkup = orgProfile.logo
    ? `<img src="${escapeHTML(orgProfile.logo)}" alt="Логотип" class="org-logo" />`
    : `<div class="org-logo">${orgAvatar}</div>`;
  const contactLines = [];
  if (orgProfile.phone) {
    contactLines.push(`Телефон: ${escapeHTML(orgProfile.phone)}`);
  }
  if (orgProfile.work_phone && orgProfile.work_phone !== orgProfile.phone) {
    contactLines.push(`Рабочий: ${escapeHTML(orgProfile.work_phone)}`);
  }
  if (orgProfile.email) {
    contactLines.push(`Почта: ${escapeHTML(orgProfile.email)}`);
  }
  const weekSchedule = Object.values(orgProfile.hours_week || {});
  const scheduleListMarkup = weekSchedule
    .map((day) => {
      const label = escapeHTML(day.label || "");
      const workStart = day.work_start;
      const workEnd = day.work_end;
      const workRange =
        workStart && workEnd ? `${workStart}–${workEnd}` : "Выходной";
      const breakRange =
        day.break_start && day.break_end
          ? `<span class="org-schedule__break">обед ${day.break_start}–${day.break_end}</span>`
          : "";
      return `<li><span>${label}</span><strong>${workRange}</strong>${breakRange}</li>`;
    })
    .join("");
  const contactMarkup = contactLines.length
    ? `<div class="org-contact">${contactLines.map((line) => `<p>${line}</p>`).join("")}</div>`
    : "";
  const scheduleMarkup = weekSchedule.length
    ? `<button class="ghost-button org-schedule-toggle" type="button" data-schedule-toggle>
        Часы работы
      </button>
      <div class="org-schedule-block" data-schedule-panel>
        <ul class="org-schedule">
          ${scheduleListMarkup}
        </ul>
      </div>`
    : "";
  const extraInfoMarkup = orgProfile.extra_info
    ? `<p class="org-extra">${escapeHTML(orgProfile.extra_info)}</p>`
    : "";
  orgPanelContent.innerHTML = `
    <div class="org-panel-card">
      <div class="organization-head">
        ${logoMarkup}
        <div>
          <strong>${escapeHTML(orgProfile.name || orgShortName)}</strong>
          <p class="org-meta">${escapeHTML(orgProfile.address || "")}</p>
          ${contactMarkup}
        </div>
      </div>
      <p class="org-meta">${escapeHTML(orgGreeting || "")}</p>
      ${scheduleMarkup}
      ${extraInfoMarkup}
    </div>
  `;
};

const initOrgScheduleToggle = () => {
  const toggle = orgPanelContent?.querySelector("[data-schedule-toggle]");
  const panel = orgPanelContent?.querySelector("[data-schedule-panel]");
  if (!toggle || !panel) return;
  toggle.addEventListener("click", () => {
    panel.classList.toggle("is-visible");
  });
};

const openOrgPanel = () => {
  if (!orgPanel) return;
  orgPanel.classList.add("is-open");
  orgPanelBackdrop?.classList.add("is-visible");
  initOrgScheduleToggle();
};

const closeOrgPanel = () => {
  orgPanel?.classList.remove("is-open");
  orgPanelBackdrop?.classList.remove("is-visible");
};

const selectDialog = (clientId) => {
  if (!isStaff) return;
  const dialog = dialogs.find((item) => item.id === clientId);
  if (!dialog) return;
  state.currentDialog = dialog;
  state.currentClientId = dialog.id;
  if (profilesMap[dialog.id]) {
    profilesMap[dialog.id] = { ...profilesMap[dialog.id], account: dialog.account };
  }
  const meta = dialogMeta.get(dialog.id) || {};
  meta.unread = 0;
  dialogMeta.set(dialog.id, { ...dialog, ...meta });
  updateChatHeader();
  renderDialogs();
  socket.emit("request_history", { client_id: dialog.id });
  const width = getViewportWidth();
  if (width <= 768) {
    showChatOnMobile();
  } else if (width <= 1024) {
    closeSidebarForViewport();
  }
};

const autoResize = () => {
  if (!messageInput) return;
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 120)}px`;
};

const uploadFile = async (file) => {
  if (!file) return;
  if (isStaff && !state.currentClientId) {
    alert("Выберите диалог клиента");
    return;
  }
  const formData = new FormData();
  formData.append("file", file);
  if (isStaff) {
    formData.append("client_id", state.currentClientId || "");
  }
  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      body: formData,
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      alert(data.error || "Не удалось загрузить файл");
    }
  } catch (error) {
    alert("Ошибка сети при загрузке файла");
  }
};

const handleMessageSubmit = (event) => {
  event.preventDefault();
  if (isStaff && !state.currentClientId) {
    alert("Выберите диалог клиента");
    return;
  }
  const body = (messageInput?.value || "").trim();
  if (!body) return;
  const payload = { body };
  if (isStaff) {
    payload.client_id = state.currentClientId;
  }
  socket.emit("send_message", payload);
  if (messageInput) {
    messageInput.value = "";
    autoResize();
  }
};

const applyTheme = (theme) => {
  if (!bodyEl) return;
  bodyEl.dataset.theme = theme;
  localStorage.setItem("messenger-theme", theme);
  themeToggle?.setAttribute(
    "aria-label",
    theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему"
  );
};

const initTheme = () => {
  const stored = localStorage.getItem("messenger-theme");
  const initial = stored || bodyEl?.dataset.theme || "light";
  applyTheme(initial);
};

const initializeInterface = async () => {
  renderDialogs();
  updateChatHeader();
  renderOrgPanelContent();
  if (isStaff && state.currentClientId) {
    socket.emit("request_history", { client_id: state.currentClientId });
  }
  initTheme();
  autoResize();
};

filterChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    filterChips.forEach((item) => item.classList.remove("is-active"));
    chip.classList.add("is-active");
    state.filter = chip.dataset.filter || "Все";
    renderDialogs();
  });
});

dialogSearch?.addEventListener("input", (event) => {
  state.search = event.target.value;
  renderDialogs();
});

themeToggle?.addEventListener("click", () => {
  const nextTheme = bodyEl.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(nextTheme);
});

const handleAvatarActivate = () => {
  if (isClient) {
    openSelfPanel();
  } else {
    renderOrgPanelContent();
    openOrgPanel();
  }
};

avatarButton?.addEventListener("click", handleAvatarActivate);
avatarButton?.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    handleAvatarActivate();
  }
});

chatContact?.addEventListener("click", () => {
  if (isStaff && state.currentClientId) {
    openClientProfile();
  }
});

chatContact?.addEventListener("keydown", (event) => {
  if ((event.key === "Enter" || event.key === " ") && isStaff && state.currentClientId) {
    event.preventDefault();
    openClientProfile();
  }
});

orgPanelButton?.addEventListener("click", () => {
  renderOrgPanelContent();
  openOrgPanel();
});

orgPanelClose?.addEventListener("click", closeOrgPanel);
orgPanelBackdrop?.addEventListener("click", closeOrgPanel);

clientProfileClose?.addEventListener("click", closeClientProfile);
clientProfileOverlay?.addEventListener("click", closeClientProfile);

selfPanelClose?.addEventListener("click", closeSelfPanel);
selfPanelBackdrop?.addEventListener("click", closeSelfPanel);

if (isStaff) {
  initClientProfileSwipe();
}

window.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeAllEmojiPickers();
    closeOrgPanel();
    closeClientProfile();
    closeSelfPanel();
  }
});

// Стандартный набор эмодзи
const emojiSet = [
  // Смайлики
  "😀", "😃", "😄", "😁", "😆", "😅", "😂", "🤣", "😊", "😇",
  "🙂", "🙃", "😉", "😌", "😍", "🥰", "😘", "😗", "😙", "😚",
  "😋", "😛", "😝", "😜", "🤪", "🤨", "🧐", "🤓", "😎", "🤩",
  // Эмоции
  "🥳", "😏", "😒", "😞", "😔", "😟", "😕", "🙁", "☹️", "😣",
  "😖", "😫", "😩", "🥺", "😢", "😭", "😤", "😠", "😡", "🤬",
  "🤯", "😳", "🥵", "🥶", "😱", "😨", "😰", "😥", "😓", "🤗",
  // Жесты
  "🤔", "🤭", "🤫", "🤥", "😶", "😐", "😑", "😬", "🙄", "😯",
  "😦", "😧", "😮", "😲", "🥱", "😴", "🤤", "😪", "😵", "🤐",
  // Руки
  "👋", "🤚", "🖐️", "✋", "🖖", "👌", "🤌", "🤏", "✌️", "🤞",
  "🤟", "🤘", "🤙", "👈", "👉", "👆", "🖕", "👇", "☝️", "👍",
  "👎", "✊", "👊", "🤛", "🤜", "👏", "🙌", "👐", "🤲", "🤝",
  // Сердца
  "❤️", "🧡", "💛", "💚", "💙", "💜", "🖤", "🤍", "🤎", "💔",
  "❤️‍🔥", "❤️‍🩹", "💕", "💞", "💓", "💗", "💖", "💘", "💝", "💟",
  // Предметы
  "✅", "❌", "⭐", "🌟", "💫", "✨", "🔥", "💥", "💢", "💯",
  "💤", "💨", "🎉", "🎊", "🎈", "🎁", "🏆", "🥇", "🥈", "🥉",
  // Еда
  "🍎", "🍊", "🍋", "🍌", "🍉", "🍇", "🍓", "🍈", "🍒", "🍑",
  "🥭", "🍍", "🥥", "🥝", "🍅", "🍆", "🥑", "🥦", "🥬", "🥒",
  "🌶️", "🌽", "🥕", "🥔", "🍠", "🥐", "🥯", "🍞", "🥖", "🥨",
  // Напитки
  "🥛", "🍼", "☕", "🍵", "🧃", "🥤", "🧋", "🍶", "🍺", "🍻",
  "🥂", "🍷", "🥃", "🍸", "🍹", "🧉", "🍾", "🧊",
  // Разное
  "👍", "👎", "👏", "🙏", "💪", "🤝", "🤞", "✌️", "🤟", "🤘",
  "👌", "🤏", "👈", "👉", "👆", "👇", "☝️", "✊", "👊", "🤛",
  "🤜", "🤲", "🙌", "👐", "🤗", "🤝", "🙏", "✍️", "💅", "🤳",
  "💃", "🕺", "👯", "🧘", "🧑‍🤝‍🧑", "👭", "👫", "👬", "💏", "💑",
  "👪", "👨‍👩‍👧", "👨‍👩‍👧‍👦", "👨‍👩‍👦‍👦", "👨‍👩‍👧‍👧", "👩‍👩‍👦", "👩‍👩‍👧", "👩‍👩‍👧‍👦",
  "👩‍👩‍👦‍👦", "👩‍👩‍👧‍👧", "👨‍👨‍👦", "👨‍👨‍👧", "👨‍👨‍👧‍👦", "👨‍👨‍👦‍👦", "👨‍👨‍👧‍👧",
];

// Функция для рендеринга эмодзи
const renderEmojiPicker = (pickerBody) => {
  if (!pickerBody) return;
  
  pickerBody.innerHTML = "";
  
  emojiSet.forEach((emoji) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "emoji-item";
    button.textContent = emoji;
    button.setAttribute("aria-label", `Вставить эмодзи ${emoji}`);
    button.addEventListener("click", () => insertEmoji(emoji));
    pickerBody.appendChild(button);
  });
};

// Функция для вставки эмодзи в поле ввода
const insertEmoji = (emoji) => {
  if (!messageInput) return;
  
  const start = messageInput.selectionStart || 0;
  const end = messageInput.selectionEnd || 0;
  const text = messageInput.value;
  const newText = text.substring(0, start) + emoji + text.substring(end);
  
  messageInput.value = newText;
  messageInput.focus();
  
  // Устанавливаем курсор после вставленного эмодзи
  const newPosition = start + emoji.length;
  messageInput.setSelectionRange(newPosition, newPosition);
  
  autoResize();
  closeEmojiPicker();
};

// Функции для открытия/закрытия панели эмодзи
const openEmojiPicker = (picker, pickerBody) => {
  if (!picker || !pickerBody) return;
  picker.setAttribute("aria-hidden", "false");
  renderEmojiPicker(pickerBody);
};

const closeEmojiPicker = (picker) => {
  if (!picker) return;
  picker.setAttribute("aria-hidden", "true");
};

const closeAllEmojiPickers = () => {
  document.querySelectorAll(".emoji-picker").forEach((picker) => {
    picker.setAttribute("aria-hidden", "true");
  });
};

// Обработчики событий для панели эмодзи
emojiButtons.forEach((emojiButton) => {
  emojiButton.addEventListener("click", (e) => {
    e.stopPropagation();
    e.preventDefault();
    
    // Находим ближайшую панель эмодзи относительно кнопки
    const composer = emojiButton.closest(".composer");
    if (!composer) {
      console.warn("Composer not found for emoji button");
      return;
    }
    
    // Ищем панель эмодзи после composer
    let picker = composer.nextElementSibling;
    if (!picker || !picker.classList.contains("emoji-picker")) {
      // Если не найдено, ищем в родительском контейнере
      const parent = composer.parentElement;
      if (parent) {
        picker = parent.querySelector(".emoji-picker");
      }
    }
    
    if (!picker || !picker.classList.contains("emoji-picker")) {
      console.warn("Emoji picker not found");
      return;
    }
    
    const pickerBody = picker.querySelector(".emoji-picker__body");
    if (!pickerBody) {
      console.warn("Emoji picker body not found");
      return;
    }
    
    const isHidden = picker.getAttribute("aria-hidden") === "true";
    
    if (isHidden) {
      closeAllEmojiPickers(); // Закрываем все другие панели
      openEmojiPicker(picker, pickerBody);
    } else {
      closeEmojiPicker(picker);
    }
  });
});

// Обработчики для кнопок закрытия
document.querySelectorAll(".emoji-picker__close").forEach((closeBtn) => {
  closeBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const picker = closeBtn.closest(".emoji-picker");
    if (picker) {
      closeEmojiPicker(picker);
    }
  });
});

// Закрытие панели при клике вне её
document.addEventListener("click", (e) => {
  if (e.target.closest(".emoji-picker") || e.target.closest("#emojiButton")) {
    return;
  }
  closeAllEmojiPickers();
});

attachButton?.addEventListener("click", () => {
  if (isStaff && !state.currentClientId) {
    alert("Выберите диалог клиента");
    return;
  }
  fileInput?.click();
});

fileInput?.addEventListener("change", () => {
  Array.from(fileInput.files).forEach((file) => uploadFile(file));
  fileInput.value = "";
});

if (isStaff) {
  mobileSidebarOpenBtn?.addEventListener("click", openSidebarForViewport);
  mobileSidebarCloseBtn?.addEventListener("click", closeSidebarForViewport);
  workspaceOverlay?.addEventListener("click", closeSidebarForViewport);
  mobileChatBackBtn?.addEventListener("click", goBackToDialogList);
}

messageInput?.addEventListener("input", autoResize);
messageForm?.addEventListener("submit", handleMessageSubmit);

socket.on("chat_history", (payload = {}) => {
  const clientId = payload.client_id;
  const history = payload.messages || [];
  if (isStaff) {
    if (clientId !== state.currentClientId) {
      return;
    }
  } else {
    state.currentClientId = clientId;
  }
  renderHistory(history);
});

socket.on("new_message", (message = {}) => {
  const targetId = message.client_id;
  if (!targetId) return;
  if (isStaff && targetId !== state.currentClientId) {
    const meta = dialogMeta.get(targetId) || {};
    meta.preview = message.body || message.file?.name || "Вложение";
    meta.time = message.timestamp;
    if (message.sender_role === "client") {
      meta.unread = (meta.unread || 0) + 1;
    }
    dialogMeta.set(targetId, { ...dialogMeta.get(targetId), ...meta });
    renderDialogs();
    return;
  }
  if (isClient && targetId !== state.currentClientId) {
    return;
  }
  renderMessage(message);
  if (isStaff) {
    const meta = dialogMeta.get(targetId) || {};
    meta.preview = message.body || message.file?.name || "Вложение";
    meta.time = message.timestamp;
    meta.unread = 0;
    dialogMeta.set(targetId, { ...dialogMeta.get(targetId), ...meta });
    renderDialogs();
  }
});

socket.on("dialog_update", (payload = {}) => {
  if (!payload.id) return;
  const index = dialogs.findIndex((dialog) => dialog.id === payload.id);
  if (index >= 0) {
    dialogs[index] = { ...dialogs[index], ...payload };
  } else {
    dialogs.push({ ...payload });
  }
  dialogMeta.set(payload.id, { ...dialogMeta.get(payload.id), ...payload });
  if (profilesMap[payload.id] && payload.account) {
    profilesMap[payload.id] = { ...profilesMap[payload.id], account: payload.account };
    if (state.isClientProfileOpen && state.currentClientId === payload.id) {
      renderClientProfilePanel();
    }
  }
  if (isStaff) {
    renderDialogs();
    if (state.currentDialog?.id === payload.id) {
      state.currentDialog = { ...state.currentDialog, ...payload };
      updateChatHeader();
    }
  }
});

socket.on("staff_ready", (payload = {}) => {
  if (!isStaff) return;
  const incoming = Array.isArray(payload.dialogs) ? payload.dialogs : [];
  dialogs.splice(0, dialogs.length, ...incoming);
  incoming.forEach((dialog) => dialogMeta.set(dialog.id, { ...dialog }));
  if (!state.currentDialog && dialogs.length) {
    state.currentDialog = dialogs[0];
    state.currentClientId = dialogs[0].id;
    socket.emit("request_history", { client_id: state.currentClientId });
  }
  renderDialogs();
});

if (isStaff) {
  handleResponsiveLayout();
  window.addEventListener("resize", handleResponsiveLayout);
} else {
  syncWorkspaceLayout();
}

initializeInterface();
