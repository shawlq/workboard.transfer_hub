(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  const fileTbody = $("#file-tbody");
  const fileStatus = $("#file-status");
  const filePager = $("#file-pager");
  const msgStatus = $("#msg-status");
  const msgInput = $("#msg-input");
  const msgList = $("#msg-list");
  const msgPager = $("#msg-pager");
  const pendingImagesEl = $("#pending-images");
  const dropzone = $("#dropzone");
  const checkAll = $("#check-all");
  const btnDownload = $("#btn-download-selected");
  const btnDelete = $("#btn-delete-selected");
  const previewDialog = $("#preview-dialog");
  const previewBody = $("#preview-body");
  const previewTitle = $("#preview-title");
  const chatList = $("#chat-list");
  const chatInput = $("#chat-input");
  const chatStatus = $("#chat-status");
  const chatPendingEl = $("#chat-pending");
  const chatUploadMenu = $("#chat-upload-menu");
  const btnChatUpload = $("#btn-chat-upload");
  const btnChatBottom = $("#btn-chat-bottom");

  const PAGE_SIZE = 50;
  const CHAT_PAGE_SIZE = 50;
  let filesCache = [];
  let messagesCache = [];
  let tempMessagesCache = [];
  let msgPage = 1;
  let filePage = 1;
  let messageHistoryLimit = 1000;
  let chatLoadedCount = CHAT_PAGE_SIZE;
  let chatLoadingOlder = false;
  let chatNearBottom = true;
  /** @type {{ id: string, file: File, url: string }[]} */
  let pendingImages = [];
  /** @type {{ id: string, file: File, url: string }[]} */
  let chatPendingImages = [];

  const IMAGE_MIME_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "image/bmp": "bmp",
  };

  function setStatus(el, text, kind = "") {
    el.textContent = text || "";
    el.className = "status" + (kind ? ` ${kind}` : "");
  }

  function formatSize(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
  }

  async function api(url, options = {}) {
    const res = await fetch(url, options);
    const ct = res.headers.get("content-type") || "";
    if (!res.ok) {
      let detail = res.statusText;
      if (ct.includes("application/json")) {
        const j = await res.json().catch(() => null);
        if (j && j.detail) detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
      }
      throw new Error(detail);
    }
    if (ct.includes("application/json")) return res.json();
    return res;
  }

  function selectedPaths() {
    return [...fileTbody.querySelectorAll('input.row-check:checked')].map((el) => el.value);
  }

  function syncSelectionButtons() {
    const n = selectedPaths().length;
    btnDownload.disabled = n === 0;
    btnDelete.disabled = n === 0;
  }

  /** @type {Set<string>} */
  let highlightPaths = new Set();

  function totalPages(count) {
    return Math.max(1, Math.ceil(count / PAGE_SIZE));
  }

  function clampPage(page, count) {
    return Math.min(Math.max(1, page), totalPages(count));
  }

  function renderPager(el, page, count, onPage) {
    if (!el) return;
    const pages = totalPages(count);
    if (count <= PAGE_SIZE) {
      el.hidden = true;
      el.innerHTML = "";
      el.onclick = null;
      return;
    }
    el.hidden = false;
    const buttons = [];
    for (let i = 1; i <= pages; i += 1) {
      buttons.push(
        `<button type="button" class="pager-btn${i === page ? " active" : ""}" data-page="${i}"${
          i === page ? " disabled" : ""
        }>${i}</button>`
      );
    }
    el.innerHTML = `${buttons.join("")}<span class="pager-info">共 ${count} 条</span>`;
    el.onclick = (e) => {
      const btn = e.target.closest(".pager-btn");
      if (!btn || btn.disabled) return;
      const next = Number(btn.dataset.page);
      if (!Number.isFinite(next)) return;
      onPage(next);
    };
  }

  function renderFiles(files, opts = {}) {
    const highlight = opts.highlightPaths || [];
    if (highlight.length) {
      highlightPaths = new Set(highlight);
      filePage = 1;
    }
    // 新上传在上，避免中文文件名被字母序挤到表底误以为「没保存」
    const sorted = [...(files || [])].sort((a, b) => String(b.mtime || "").localeCompare(String(a.mtime || "")));
    filesCache = sorted;
    filePage = clampPage(filePage, sorted.length);
    renderPager(filePager, filePage, sorted.length, (p) => {
      filePage = p;
      renderFiles(filesCache);
    });
    if (!sorted.length) {
      fileTbody.innerHTML = '<tr><td colspan="5" class="empty">暂无文件</td></tr>';
      checkAll.checked = false;
      syncSelectionButtons();
      return;
    }
    const start = (filePage - 1) * PAGE_SIZE;
    const pageItems = sorted.slice(start, start + PAGE_SIZE);
    fileTbody.innerHTML = pageItems
      .map((f) => {
        const canPreview = f.kind === "image" || f.kind === "text";
        const hi = highlightPaths.has(f.path) ? " file-row-new" : "";
        return `<tr class="${hi.trim()}">
          <td class="col-check"><input type="checkbox" class="row-check" value="${escapeAttr(f.path)}" /></td>
          <td><span class="path-name">${escapeHtml(f.path)}</span></td>
          <td class="col-size">${formatSize(f.size)}</td>
          <td class="col-time">${escapeHtml(f.mtime)}</td>
          <td class="col-ops">
            <button type="button" class="linkish" data-act="dl" data-path="${escapeAttr(f.path)}">下载</button>
            ${canPreview ? `<button type="button" class="linkish" data-act="pv" data-path="${escapeAttr(f.path)}" data-kind="${f.kind}">预览</button>` : ""}
          </td>
        </tr>`;
      })
      .join("");
    checkAll.checked = false;
    syncSelectionButtons();
    const wrap = fileTbody.closest(".table-wrap");
    if (wrap && highlightPaths.size) wrap.scrollTop = 0;
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeAttr(s) {
    return escapeHtml(s).replace(/'/g, "&#39;");
  }

  async function refreshFiles(opts = {}) {
    setStatus(fileStatus, "加载中…");
    try {
      const data = await api("/api/files");
      renderFiles(data.files || [], opts);
      const n = (data.files || []).length;
      const hi = opts.highlightPaths || [];
      if (hi.length) {
        setStatus(fileStatus, `已保存到文件管理：${hi.length} 个（共 ${n}）`, "ok");
      } else {
        setStatus(fileStatus, `共 ${n} 个文件`, "ok");
      }
    } catch (e) {
      setStatus(fileStatus, e.message, "error");
    }
  }

  async function uploadFileList(fileList, pathMap, statusEl = fileStatus) {
    const files = [...fileList];
    if (!files.length) return [];
    const fd = new FormData();
    for (const f of files) {
      const rel = (pathMap && pathMap.get(f)) || f.webkitRelativePath || f.name;
      fd.append("files", f, f.name);
      fd.append("relative_paths", rel.replace(/\\/g, "/"));
    }
    setStatus(statusEl, `正在上传 ${files.length} 个文件…`);
    try {
      const data = await api("/api/files/upload", { method: "POST", body: fd });
      const saved = data.saved || [];
      setStatus(statusEl, `已上传 ${saved.length} 个文件到文件管理`, "ok");
      await refreshFiles({ highlightPaths: saved });
      return saved;
    } catch (e) {
      setStatus(statusEl, e.message, "error");
      throw e;
    }
  }

  function readEntries(reader) {
    return new Promise((resolve, reject) => {
      const all = [];
      const pump = () => {
        reader.readEntries((entries) => {
          if (!entries.length) resolve(all);
          else {
            all.push(...entries);
            pump();
          }
        }, reject);
      };
      pump();
    });
  }

  async function traverseEntry(entry, basePath, out) {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      const rel = basePath ? `${basePath}/${file.name}` : file.name;
      out.push({ file, rel });
      return;
    }
    if (entry.isDirectory) {
      const reader = entry.createReader();
      const entries = await readEntries(reader);
      const next = basePath ? `${basePath}/${entry.name}` : entry.name;
      for (const child of entries) {
        await traverseEntry(child, next, out);
      }
    }
  }

  async function handleDropItems(dataTransfer) {
    const items = [...(dataTransfer.items || [])];
    const collected = [];
    let usedEntries = false;
    for (const item of items) {
      if (item.kind !== "file") continue;
      const entry = item.webkitGetAsEntry && item.webkitGetAsEntry();
      if (entry) {
        usedEntries = true;
        await traverseEntry(entry, "", collected);
      }
    }
    if (usedEntries && collected.length) {
      const map = new Map();
      const files = [];
      for (const { file, rel } of collected) {
        files.push(file);
        map.set(file, rel);
      }
      await uploadFileList(files, map);
      return;
    }
    await uploadFileList(dataTransfer.files);
  }

  function fileBasename(path) {
    const parts = String(path || "").replace(/\\/g, "/").split("/");
    return parts[parts.length - 1] || "download";
  }

  function downloadUrlFor(path) {
    const name = fileBasename(path);
    return `/api/files/download/${encodeURIComponent(name)}?path=${encodeURIComponent(path)}`;
  }

  function isTouchLike() {
    return window.matchMedia("(hover: none), (pointer: coarse)").matches
      || navigator.maxTouchPoints > 0
      || /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "");
  }

  function isWeChat() {
    return /MicroMessenger/i.test(navigator.userAgent || "");
  }

  function hapDownloader() {
    const native = window.MyBoardNative;
    if (native && typeof native.downloadFile === "function") return native;
    return null;
  }

  async function waitNativeDownload(native, started) {
    if (started && typeof started.then === "function") {
      return await started;
    }
    const begin = Date.now();
    while (Date.now() - begin < 10 * 60 * 1000) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      if (typeof native.getDownloadState !== "function") break;
      const state = native.getDownloadState();
      if (state === "ok" || state === "cancelled" || state === "error") return state;
    }
    throw new Error("下载超时");
  }

  function absoluteUrl(path) {
    return new URL(path, window.location.href).href;
  }

  function triggerBlobDownload(blob, filename) {
    // Client-side name wins → keeps 向日葵.docx on Chrome / Edge / Firefox / most Android browsers.
    // Do NOT use hidden iframes — Chrome blocks those downloads as "下载失败".
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename || "download";
    a.rel = "noopener";
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 15000);
  }

  async function saveBlobAs(blob, filename) {
    const type = blob.type && blob.type !== ""
      ? blob.type
      : "application/octet-stream";
    const file = new File([blob], filename, { type });

    // Mobile: system share sheet →「存储到文件 / Downloads」, keeps Chinese name
    if (isTouchLike() && navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: filename });
        return "shared";
      } catch (err) {
        if (err && err.name === "AbortError") return "aborted";
        // fall through to anchor download
      }
    }

    triggerBlobDownload(blob, filename);
    return "blob";
  }

  async function downloadOne(path) {
    const name = fileBasename(path);
    const url = downloadUrlFor(path);

    if (isWeChat()) {
      setStatus(
        fileStatus,
        "微信内无法可靠下载文件：请点右上角 ··· →「在浏览器中打开」后再下载",
        "error",
      );
      return;
    }

    setStatus(fileStatus, `正在下载 ${name}…`);
    try {
      const native = hapDownloader();
      if (native) {
        setStatus(fileStatus, `请在保存框中确认保存 ${name}`);
        const started = native.downloadFile(absoluteUrl(url), name);
        const result = await waitNativeDownload(native, started);
        if (result === "cancelled") {
          setStatus(fileStatus, "已取消保存", "");
          return;
        }
        if (result === "error") {
          throw new Error("保存失败");
        }
        setStatus(fileStatus, `已下载 ${name}`, "ok");
        return;
      }
      const res = await fetch(url);
      if (!res.ok) {
        let detail = res.statusText;
        const ct = res.headers.get("content-type") || "";
        if (ct.includes("application/json")) {
          const j = await res.json().catch(() => null);
          if (j && j.detail) detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
        }
        throw new Error(detail || "下载失败");
      }
      const blob = await res.blob();
      const mode = await saveBlobAs(blob, name);
      if (mode === "aborted") {
        setStatus(fileStatus, "已取消", "");
        return;
      }
      setStatus(
        fileStatus,
        mode === "shared" ? `请在分享面板选择「存储到文件」保存 ${name}` : `已下载 ${name}`,
        "ok",
      );
    } catch (e) {
      setStatus(fileStatus, e.message || "下载失败", "error");
    }
  }

  async function downloadSelected() {
    const paths = selectedPaths();
    if (!paths.length) return;
    if (paths.length === 1) {
      await downloadOne(paths[0]);
      return;
    }
    if (isWeChat()) {
      setStatus(
        fileStatus,
        "微信内无法可靠下载文件：请点右上角 ··· →「在浏览器中打开」后再下载",
        "error",
      );
      return;
    }
    setStatus(fileStatus, "正在打包…");
    try {
      const native = hapDownloader();
      if (native && typeof native.downloadPost === "function") {
        setStatus(fileStatus, "请在保存框中确认保存 transfer-hub.zip");
        const started = native.downloadPost(
          absoluteUrl("/api/files/download-zip"),
          "transfer-hub.zip",
          JSON.stringify({ paths }),
        );
        const result = await waitNativeDownload(native, started);
        if (result === "cancelled") {
          setStatus(fileStatus, "已取消保存", "");
          return;
        }
        if (result === "error") {
          throw new Error("保存失败");
        }
        setStatus(fileStatus, `已下载 ${paths.length} 项`, "ok");
        return;
      }
      const res = await api("/api/files/download-zip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths }),
      });
      const blob = await res.blob();
      const mode = await saveBlobAs(blob, "transfer-hub.zip");
      if (mode === "aborted") {
        setStatus(fileStatus, "已取消", "");
        return;
      }
      setStatus(fileStatus, `已下载 ${paths.length} 项`, "ok");
    } catch (e) {
      setStatus(fileStatus, e.message, "error");
    }
  }

  async function deleteSelected() {
    const paths = selectedPaths();
    if (!paths.length) return;
    if (!confirm(`确认删除选中的 ${paths.length} 项？`)) return;
    try {
      await api("/api/files", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths }),
      });
      setStatus(fileStatus, `已删除 ${paths.length} 项`, "ok");
      await refreshFiles();
    } catch (e) {
      setStatus(fileStatus, e.message, "error");
    }
  }

  const previewBar = $("#preview-bar");
  const previewResize = $("#preview-resize");
  const btnMaxPreview = $("#btn-max-preview");
  let previewMaximized = false;
  let previewGeom = null;

  function clampPreviewPos(left, top, width, height) {
    const maxL = Math.max(0, window.innerWidth - Math.min(width, window.innerWidth));
    const maxT = Math.max(0, window.innerHeight - Math.min(height, window.innerHeight));
    return {
      left: Math.min(Math.max(0, left), maxL),
      top: Math.min(Math.max(0, top), maxT),
    };
  }

  function applyPreviewGeom(g) {
    previewDialog.style.left = `${g.left}px`;
    previewDialog.style.top = `${g.top}px`;
    previewDialog.style.width = `${g.width}px`;
    previewDialog.style.height = `${g.height}px`;
  }

  function defaultPreviewGeom() {
    const width = Math.min(720, Math.floor(window.innerWidth * 0.92));
    const height = Math.min(560, Math.floor(window.innerHeight * 0.8));
    return {
      left: Math.max(0, Math.floor((window.innerWidth - width) / 2)),
      top: Math.max(0, Math.floor((window.innerHeight - height) / 2)),
      width,
      height,
    };
  }

  function setPreviewMaximized(on) {
    previewMaximized = on;
    previewDialog.classList.toggle("maximized", on);
    btnMaxPreview.textContent = on ? "−" : "+";
    btnMaxPreview.title = on ? "还原" : "最大化";
    btnMaxPreview.setAttribute("aria-label", on ? "还原" : "最大化");
    if (on) {
      previewDialog.style.left = "0px";
      previewDialog.style.top = "0px";
      previewDialog.style.width = "100vw";
      previewDialog.style.height = "100vh";
    } else {
      applyPreviewGeom(previewGeom || defaultPreviewGeom());
    }
  }

  function openPreviewWindow() {
    if (!previewGeom) previewGeom = defaultPreviewGeom();
    previewDialog.showModal();
    setPreviewMaximized(false);
    applyPreviewGeom(previewGeom);
  }

  async function previewFile(path, kind) {
    previewTitle.textContent = path;
    previewBody.innerHTML = "<p>加载中…</p>";
    openPreviewWindow();
    try {
      if (kind === "image") {
        previewBody.innerHTML = `<img src="/api/files/raw?path=${encodeURIComponent(path)}" alt="${escapeAttr(path)}" />`;
        return;
      }
      const data = await api(`/api/files/preview?path=${encodeURIComponent(path)}`);
      previewBody.innerHTML = `<pre>${escapeHtml(data.content || "")}</pre>`;
    } catch (e) {
      previewBody.innerHTML = `<p class="status error">${escapeHtml(e.message)}</p>`;
    }
  }

  function bindPreviewWindowControls() {
    let drag = null;
    let resize = null;

    previewBar.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      if (previewMaximized) return;
      const rect = previewDialog.getBoundingClientRect();
      drag = {
        ox: e.clientX - rect.left,
        oy: e.clientY - rect.top,
        width: rect.width,
        height: rect.height,
        pointerId: e.pointerId,
      };
      previewBar.setPointerCapture(e.pointerId);
      e.preventDefault();
    });

    previewBar.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.pointerId) return;
      const pos = clampPreviewPos(e.clientX - drag.ox, e.clientY - drag.oy, drag.width, drag.height);
      previewGeom = { left: pos.left, top: pos.top, width: drag.width, height: drag.height };
      applyPreviewGeom(previewGeom);
    });

    const endDrag = (e) => {
      if (drag && e.pointerId === drag.pointerId) drag = null;
    };
    previewBar.addEventListener("pointerup", endDrag);
    previewBar.addEventListener("pointercancel", endDrag);

    previewBar.addEventListener("dblclick", (e) => {
      if (e.target.closest("button")) return;
      setPreviewMaximized(!previewMaximized);
    });

    btnMaxPreview.addEventListener("click", () => setPreviewMaximized(!previewMaximized));

    previewResize.addEventListener("pointerdown", (e) => {
      if (previewMaximized) return;
      const rect = previewDialog.getBoundingClientRect();
      resize = {
        startX: e.clientX,
        startY: e.clientY,
        left: rect.left,
        top: rect.top,
        width: rect.width,
        height: rect.height,
        pointerId: e.pointerId,
      };
      previewResize.setPointerCapture(e.pointerId);
      e.preventDefault();
      e.stopPropagation();
    });

    previewResize.addEventListener("pointermove", (e) => {
      if (!resize || e.pointerId !== resize.pointerId) return;
      const minW = 320;
      const minH = 240;
      const width = Math.max(minW, Math.min(window.innerWidth - resize.left, resize.width + (e.clientX - resize.startX)));
      const height = Math.max(minH, Math.min(window.innerHeight - resize.top, resize.height + (e.clientY - resize.startY)));
      previewGeom = { left: resize.left, top: resize.top, width, height };
      applyPreviewGeom(previewGeom);
    });

    const endResize = (e) => {
      if (resize && e.pointerId === resize.pointerId) resize = null;
    };
    previewResize.addEventListener("pointerup", endResize);
    previewResize.addEventListener("pointercancel", endResize);

    previewDialog.addEventListener("close", () => {
      previewMaximized = false;
      previewDialog.classList.remove("maximized");
      btnMaxPreview.textContent = "+";
      btnMaxPreview.title = "最大化";
      btnMaxPreview.setAttribute("aria-label", "最大化");
      previewBody.innerHTML = "";
    });
  }

  bindPreviewWindowControls();

  function renderPendingList(el, list) {
    if (!list.length) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.hidden = false;
    el.innerHTML = list
      .map(
        (p) => `<div class="pending-item">
          <img src="${p.url}" alt="待发送图片" />
          <button type="button" class="pending-remove" data-pid="${escapeAttr(p.id)}" title="移除">×</button>
        </div>`
      )
      .join("");
  }

  function renderPendingImages() {
    renderPendingList(pendingImagesEl, pendingImages);
  }

  function renderChatPending() {
    renderPendingList(chatPendingEl, chatPendingImages);
  }

  function clearPendingImages() {
    for (const p of pendingImages) URL.revokeObjectURL(p.url);
    pendingImages = [];
    renderPendingImages();
  }

  function clearChatPending() {
    for (const p of chatPendingImages) URL.revokeObjectURL(p.url);
    chatPendingImages = [];
    renderChatPending();
  }

  function addPendingImage(file) {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const url = URL.createObjectURL(file);
    pendingImages.push({ id, file, url });
    renderPendingImages();
  }

  function addChatPendingImage(file) {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const url = URL.createObjectURL(file);
    chatPendingImages.push({ id, file, url });
    renderChatPending();
  }

  function messageFilePaths(m) {
    if (Array.isArray(m.paths) && m.paths.length) return m.paths;
    if (m.path) return [m.path];
    return [];
  }

  function copyPayloadForMessage(m) {
    if (!m) return "";
    if (m.kind === "image" && m.path) return m.path;
    if (m.kind === "file") {
      const paths = messageFilePaths(m);
      return paths.join("\n") || m.text || "";
    }
    return m.text || "";
  }

  /**
   * @typedef {{ role?: 'user'|'agent', kind?: string, text?: string, path?: string, paths?: string[] }} ChatPayload
   */

  function notifyCacheFullIfNeeded(trimmed) {
    if (!trimmed) return;
    alert(
      `临时消息缓存已满（上限 ${messageHistoryLimit} 条），最旧消息已被覆盖。` +
        `可在 config.json 中修改 message_history_limit 调整缓存大小。`
    );
  }

  async function postChatMessage(payload) {
    const body = {
      text: payload.text || "",
      kind: payload.kind || "text",
      role: payload.role || "user",
    };
    if (payload.path) body.path = payload.path;
    if (payload.paths && payload.paths.length) body.paths = payload.paths;
    const data = await api("/api/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return { message: data.message, trimmed: !!data.trimmed };
  }

  /** 下一步：把用户消息交给 agent；当前为空实现 */
  async function dispatchToAgent(_userEntry) {
    return null;
  }

  /** 下一步：agent 回复写入左侧气泡 */
  async function appendAgentReply(text, extra = {}) {
    const { message: entry, trimmed } = await postChatMessage({
      role: "agent",
      kind: extra.kind || "text",
      text,
      path: extra.path,
      paths: extra.paths,
    });
    await refreshMessages({ quiet: true });
    notifyCacheFullIfNeeded(trimmed);
    return entry;
  }

  const IMAGE_EXTS = new Set(["png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico", "avif"]);
  const TEXT_EXTS = new Set([
    "txt", "md", "markdown", "json", "jsonl", "csv", "tsv", "log", "yml", "yaml",
    "xml", "html", "htm", "css", "js", "ts", "tsx", "jsx", "py", "sh", "bash",
    "zsh", "toml", "ini", "cfg", "conf", "env", "sql", "rs", "go", "java", "c",
    "h", "cpp", "hpp", "cc", "rb", "php", "swift", "kt", "r", "pl", "lua",
  ]);

  function guessFileKind(path) {
    const cached = filesCache.find((f) => f.path === path);
    if (cached && cached.kind) return cached.kind;
    const ext = String(path).split(".").pop()?.toLowerCase() || "";
    if (IMAGE_EXTS.has(ext)) return "image";
    if (TEXT_EXTS.has(ext)) return "text";
    return "binary";
  }

  async function probeFileExists(path) {
    try {
      const res = await fetch(`/api/files/preview?path=${encodeURIComponent(path)}`);
      // 404：文件已删；200 可预览 / 400 不支持预览但文件仍在
      return res.status !== 404;
    } catch (_) {
      return false;
    }
  }

  function notifyFileMissing(statusEl = chatStatus) {
    alert("已无法找到该文件");
    if (statusEl) setStatus(statusEl, "已无法找到该文件", "error");
  }

  async function openChatFile(path, statusEl = chatStatus) {
    if (!path) return;
    const exists = await probeFileExists(path);
    if (!exists) {
      notifyFileMissing(statusEl);
      return;
    }
    const kind = guessFileKind(path);
    if (kind === "image" || kind === "text") {
      await previewFile(path, kind);
      if (statusEl) setStatus(statusEl, `已打开 ${path}`, "ok");
      return;
    }
    try {
      const data = await api(`/api/files/preview?path=${encodeURIComponent(path)}`);
      if (data.kind === "image") {
        await previewFile(path, "image");
      } else if (data.kind === "text") {
        previewTitle.textContent = path;
        previewBody.innerHTML = `<pre>${escapeHtml(data.content || "")}</pre>`;
        openPreviewWindow();
      } else {
        await downloadOne(path);
      }
      if (statusEl) setStatus(statusEl, `已打开 ${path}`, "ok");
    } catch (err) {
      const msg = String(err && err.message ? err.message : err);
      if (/不存在|404|not found/i.test(msg)) {
        notifyFileMissing(statusEl);
        return;
      }
      await downloadOne(path);
    }
  }

  function renderChatBubbleBody(m) {
    if (m.kind === "image" && m.path) {
      return `${m.text ? `<div class="chat-bubble-text">${escapeHtml(m.text)}</div>` : ""}
        <img class="chat-bubble-image" src="/api/files/raw?path=${encodeURIComponent(m.path)}" alt="${escapeAttr(m.path)}" data-path="${escapeAttr(m.path)}" />
        <span class="msg-image-path">${escapeHtml(m.path)}</span>`;
    }
    if (m.kind === "file") {
      const paths = messageFilePaths(m);
      const title = m.text || (paths.length === 1 ? paths[0] : `已上传 ${paths.length} 个文件`);
      const list = paths
        .slice(0, 20)
        .map(
          (p) =>
            `<li><button type="button" class="chat-file-link" data-act="open-file" data-path="${escapeAttr(p)}">${escapeHtml(p)}</button></li>`
        )
        .join("");
      const more = paths.length > 20 ? `<li>…共 ${paths.length} 个</li>` : "";
      return `<div class="chat-file-card">
        <div class="chat-bubble-text">${escapeHtml(title)}</div>
        <ul>${list}${more}</ul>
      </div>`;
    }
    return `<div class="chat-bubble-text">${escapeHtml(m.text || "")}</div>`;
  }

  function isChatNearBottom(threshold = 48) {
    if (!chatList) return true;
    return chatList.scrollHeight - chatList.scrollTop - chatList.clientHeight <= threshold;
  }

  function updateChatJumpBottomBtn() {
    if (!btnChatBottom) return;
    const show = messagesCache.length > 0 && !isChatNearBottom();
    btnChatBottom.hidden = !show;
  }

  function jumpChatToBottom() {
    chatLoadedCount = CHAT_PAGE_SIZE;
    chatNearBottom = true;
    renderChat(messagesCache, { reset: true, scrollToBottom: true });
  }

  function loadOlderChat() {
    if (!chatList || chatLoadingOlder) return;
    if (chatLoadedCount >= messagesCache.length) return;
    chatLoadingOlder = true;
    const prevHeight = chatList.scrollHeight;
    const prevTop = chatList.scrollTop;
    chatLoadedCount = Math.min(messagesCache.length, chatLoadedCount + CHAT_PAGE_SIZE);
    renderChat(messagesCache, {
      preserveScroll: true,
      prevHeight,
      prevTop,
    });
    chatLoadingOlder = false;
  }

  function renderChat(messages, opts = {}) {
    if (!chatList) return;
    const list = messages || [];
    if (opts.reset) {
      chatLoadedCount = CHAT_PAGE_SIZE;
    }
    if (!list.length) {
      chatLoadedCount = CHAT_PAGE_SIZE;
      chatList.innerHTML = '<div class="chat-empty">暂无对话，发送消息或上传文件开始</div>';
      updateChatJumpBottomBtn();
      return;
    }
    chatLoadedCount = Math.min(Math.max(CHAT_PAGE_SIZE, chatLoadedCount), list.length);
    const start = Math.max(0, list.length - chatLoadedCount);
    const visible = list.slice(start);
    const hasOlder = start > 0;
    const rows = visible
      .map((m, i) => {
        const idx = start + i;
        const role = m.role === "agent" ? "agent" : "user";
        const label = role === "agent" ? "Agent" : "我";
        const action =
          m.kind === "file"
            ? `<button type="button" class="msg-use" data-act="open" data-idx="${idx}">打开</button>`
            : `<button type="button" class="msg-use" data-act="copy" data-idx="${idx}">复制</button>`;
        const delBtn = m.id
          ? `<button type="button" class="msg-use msg-del" data-act="del" data-id="${escapeAttr(m.id)}">删除</button>`
          : "";
        return `<div class="chat-row ${role}">
          <div class="chat-bubble" data-idx="${idx}">
            <div class="chat-bubble-meta">
              <span>${escapeHtml(label)} · ${escapeHtml(m.created_at || "")}</span>
              <span class="chat-bubble-actions">
                ${action}
                ${delBtn}
              </span>
            </div>
            ${renderChatBubbleBody(m)}
          </div>
        </div>`;
      })
      .join("");
    const hint = hasOlder
      ? `<div class="chat-load-hint">向上滚动加载更早消息（已显示 ${visible.length}/${list.length}）</div>`
      : list.length > CHAT_PAGE_SIZE
        ? `<div class="chat-load-hint">已显示全部 ${list.length} 条</div>`
        : "";
    chatList.innerHTML = hint + rows;
    if (opts.preserveScroll) {
      const prevHeight = opts.prevHeight || 0;
      const prevTop = opts.prevTop || 0;
      chatList.scrollTop = chatList.scrollHeight - prevHeight + prevTop;
    } else if (opts.scrollToBottom || chatNearBottom) {
      chatList.scrollTop = chatList.scrollHeight;
      chatNearBottom = true;
    }
    updateChatJumpBottomBtn();
  }

  function clipboardFileName(file, index) {
    const now = new Date();
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    const stamp =
      `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_` +
      `${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}_` +
      `${pad(now.getMilliseconds(), 3)}`;
    const ext = IMAGE_MIME_EXT[file.type] || "png";
    const suffix = index > 0 ? `_${index + 1}` : "";
    return `clipboard/${stamp}${suffix}.${ext}`;
  }

  function renderMessages(messages, opts = {}) {
    messagesCache = messages || [];
    renderChat(messagesCache, {
      reset: !!opts.resetPage,
      scrollToBottom: !!opts.resetPage || chatNearBottom,
    });
    // 临时消息仅展示文本/图片；上传的文件走文件管理，不在此面板列出
    const tempMessages = messagesCache.filter((m) => m.kind !== "file");
    tempMessagesCache = [...tempMessages].reverse();
    if (opts.resetPage) msgPage = 1;
    msgPage = clampPage(msgPage, tempMessagesCache.length);
    renderPager(msgPager, msgPage, tempMessagesCache.length, (p) => {
      msgPage = p;
      renderMessages(messagesCache);
    });
    if (!tempMessagesCache.length) {
      msgList.innerHTML = '<li class="empty">暂无消息</li>';
      return;
    }
    const start = (msgPage - 1) * PAGE_SIZE;
    const pageItems = tempMessagesCache.slice(start, start + PAGE_SIZE);
    msgList.innerHTML = pageItems
      .map((m) => {
        const idx = messagesCache.indexOf(m);
        const isImage = m.kind === "image" && m.path;
        const body = isImage
          ? `${m.text ? `<div class="msg-text">${escapeHtml(m.text)}</div>` : ""}
             <img class="msg-image" src="/api/files/raw?path=${encodeURIComponent(m.path)}" alt="${escapeAttr(m.path)}" data-path="${escapeAttr(m.path)}" />
             <span class="msg-image-path">${escapeHtml(m.path)}</span>`
          : `<div class="msg-text">${escapeHtml(m.text || "")}</div>`;
        const roleHint = m.role === "agent" ? " · agent" : "";
        return `<li>
          <div class="msg-meta">
            <span>${escapeHtml(m.created_at || "")}${roleHint}</span>
            <span class="msg-meta-actions">
              <button type="button" class="msg-use" data-act="copy" data-idx="${idx}">一键复制</button>
              <button type="button" class="msg-use msg-del" data-act="del" data-id="${escapeAttr(m.id || "")}">删除</button>
            </span>
          </div>
          ${body}
        </li>`;
      })
      .join("");
  }

  async function refreshMessages(opts = {}) {
    const quiet = !!opts.quiet;
    if (!quiet) setStatus(msgStatus, "接收中…");
    try {
      const data = await api("/api/messages");
      renderMessages(data.messages || [], { resetPage: !!opts.resetPage });
      if (!quiet) setStatus(msgStatus, `已接收 ${data.messages.length} 条`, "ok");
    } catch (e) {
      setStatus(msgStatus, e.message, "error");
      if (chatStatus) setStatus(chatStatus, e.message, "error");
    }
  }

  async function uploadClipboardImages(images) {
    if (!images.length) return [];
    const fd = new FormData();
    images.forEach((item, i) => {
      const rel = clipboardFileName(item.file, i);
      fd.append("files", item.file, item.file.name || `paste.${IMAGE_MIME_EXT[item.file.type] || "png"}`);
      fd.append("relative_paths", rel);
    });
    const up = await api("/api/files/upload", { method: "POST", body: fd });
    return up.saved || [];
  }

  async function sendTextAndImages({ text, images, statusEl, onClear }) {
    if (!text.trim() && !images.length) {
      setStatus(statusEl, "没有可发送的内容", "error");
      return null;
    }
    setStatus(statusEl, "发送中…");
    const savedPaths = await uploadClipboardImages(images);
    let lastEntry = null;
    let trimmedAny = false;

    for (const path of savedPaths) {
      const { message, trimmed } = await postChatMessage({
        text: text.trim() && savedPaths.length === 1 ? text : "",
        kind: "image",
        path,
        role: "user",
      });
      lastEntry = message;
      if (trimmed) trimmedAny = true;
    }

    if (text.trim() && (savedPaths.length === 0 || savedPaths.length > 1)) {
      const { message, trimmed } = await postChatMessage({ text, kind: "text", role: "user" });
      lastEntry = message;
      if (trimmed) trimmedAny = true;
    }

    onClear();
    setStatus(statusEl, savedPaths.length ? "已发送（图片已存入文件管理）" : "已发送", "ok");
    await Promise.all([
      refreshMessages({ quiet: true, resetPage: true }),
      savedPaths.length ? refreshFiles() : Promise.resolve(),
    ]);
    notifyCacheFullIfNeeded(trimmedAny);
    if (lastEntry) {
      try {
        await dispatchToAgent(lastEntry);
      } catch (_) {
        /* agent stub / future errors must not break send */
      }
    }
    return lastEntry;
  }

  async function sendMessage() {
    try {
      await sendTextAndImages({
        text: msgInput.value,
        images: [...pendingImages],
        statusEl: msgStatus,
        onClear: () => {
          msgInput.value = "";
          clearPendingImages();
        },
      });
    } catch (e) {
      setStatus(msgStatus, e.message, "error");
    }
  }

  async function sendChatMessage() {
    try {
      await sendTextAndImages({
        text: chatInput.value,
        images: [...chatPendingImages],
        statusEl: chatStatus,
        onClear: () => {
          chatInput.value = "";
          clearChatPending();
        },
      });
    } catch (e) {
      setStatus(chatStatus, e.message, "error");
    }
  }

  function folderLabelFromPaths(paths) {
    if (!paths.length) return "已上传文件";
    const first = paths[0].replace(/\\/g, "/");
    const parts = first.split("/");
    if (parts.length > 1) return `已上传文件夹 ${parts[0]}（${paths.length} 个文件）`;
    if (paths.length === 1) return paths[0];
    return `已上传 ${paths.length} 个文件`;
  }

  async function sendChatUpload(fileList) {
    const files = [...fileList];
    if (!files.length) return;
    try {
      const saved = await uploadFileList(files, null, chatStatus);
      if (!saved.length) return;
      const { message: entry, trimmed } = await postChatMessage({
        kind: "file",
        role: "user",
        text: folderLabelFromPaths(saved),
        paths: saved,
      });
      setStatus(chatStatus, `已上传并记录 ${saved.length} 个文件`, "ok");
      await refreshMessages({ quiet: true, resetPage: true });
      notifyCacheFullIfNeeded(trimmed);
      try {
        await dispatchToAgent(entry);
      } catch (_) {
        /* ignore */
      }
    } catch (e) {
      setStatus(chatStatus, e.message, "error");
    }
  }

  function setChatUploadMenuOpen(open) {
    if (!chatUploadMenu || !btnChatUpload) return;
    chatUploadMenu.hidden = !open;
    btnChatUpload.setAttribute("aria-expanded", open ? "true" : "false");
  }

  async function copyMessage() {
    try {
      await copyText(msgInput.value);
      setStatus(msgStatus, "已复制到剪贴板", "ok");
    } catch (e) {
      setStatus(msgStatus, "复制失败，请手动选择复制", "error");
    }
  }

  // Events
  $("#file-input").addEventListener("change", async (e) => {
    try {
      await uploadFileList(e.target.files);
    } catch (_) {
      /* status already set */
    }
    e.target.value = "";
  });
  $("#folder-input").addEventListener("change", async (e) => {
    try {
      await uploadFileList(e.target.files);
    } catch (_) {
      /* status already set */
    }
    e.target.value = "";
  });
  $("#btn-refresh-files").addEventListener("click", refreshFiles);
  $("#btn-download-selected").addEventListener("click", downloadSelected);
  $("#btn-delete-selected").addEventListener("click", deleteSelected);

  $("#btn-chat-send").addEventListener("click", sendChatMessage);
  chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      sendChatMessage();
    }
  });
  chatInput.addEventListener("paste", (e) => {
    const items = [...(e.clipboardData?.items || [])];
    const imageItems = items.filter((it) => it.kind === "file" && it.type.startsWith("image/"));
    if (!imageItems.length) return;
    e.preventDefault();
    for (const it of imageItems) {
      const file = it.getAsFile();
      if (file) addChatPendingImage(file);
    }
    setStatus(chatStatus, `已粘贴 ${imageItems.length} 张图片，点击发送上传`, "ok");
  });

  btnChatUpload.addEventListener("click", (e) => {
    e.stopPropagation();
    setChatUploadMenuOpen(chatUploadMenu.hidden);
  });
  $("#btn-chat-upload-file").addEventListener("click", () => {
    setChatUploadMenuOpen(false);
    $("#chat-file-input").click();
  });
  $("#btn-chat-upload-folder").addEventListener("click", () => {
    setChatUploadMenuOpen(false);
    $("#chat-folder-input").click();
  });
  $("#chat-file-input").addEventListener("change", async (e) => {
    await sendChatUpload(e.target.files);
    e.target.value = "";
  });
  $("#chat-folder-input").addEventListener("change", async (e) => {
    await sendChatUpload(e.target.files);
    e.target.value = "";
  });
  document.addEventListener("click", (e) => {
    if (!chatUploadMenu || chatUploadMenu.hidden) return;
    if (e.target.closest(".chat-upload-wrap")) return;
    setChatUploadMenuOpen(false);
  });

  chatPendingEl.addEventListener("click", (e) => {
    const btn = e.target.closest(".pending-remove");
    if (!btn) return;
    const id = btn.dataset.pid;
    const idx = chatPendingImages.findIndex((p) => p.id === id);
    if (idx < 0) return;
    URL.revokeObjectURL(chatPendingImages[idx].url);
    chatPendingImages.splice(idx, 1);
    renderChatPending();
  });

  if (chatList) {
    chatList.addEventListener("scroll", () => {
      chatNearBottom = isChatNearBottom();
      updateChatJumpBottomBtn();
      if (chatList.scrollTop <= 12) {
        loadOlderChat();
      }
    });
  }
  if (btnChatBottom) {
    btnChatBottom.addEventListener("click", () => jumpChatToBottom());
  }

  chatList.addEventListener("click", async (e) => {
    const img = e.target.closest(".chat-bubble-image");
    if (img && img.dataset.path) {
      previewFile(img.dataset.path, "image");
      return;
    }
    const fileLink = e.target.closest("[data-act='open-file']");
    if (fileLink && fileLink.dataset.path) {
      try {
        await openChatFile(fileLink.dataset.path);
      } catch (err) {
        setStatus(chatStatus, err.message || "打开失败", "error");
      }
      return;
    }
    const btn = e.target.closest(".msg-use");
    if (!btn) return;
    if (btn.dataset.act === "del") {
      try {
        await deleteMessageById(btn.dataset.id, chatStatus);
      } catch (err) {
        setStatus(chatStatus, err.message || "删除失败", "error");
      }
      return;
    }
    const idx = Number(btn.dataset.idx);
    const m = messagesCache[idx];
    if (!m) return;
    if (btn.dataset.act === "open") {
      const paths = messageFilePaths(m);
      if (!paths.length) {
        setStatus(chatStatus, "没有可打开的文件", "error");
        return;
      }
      try {
        await openChatFile(paths[0]);
        if (paths.length > 1) {
          setStatus(chatStatus, `已打开 ${paths[0]}（共 ${paths.length} 个，可点列表中的文件名打开其它）`, "ok");
        }
      } catch (err) {
        setStatus(chatStatus, err.message || "打开失败", "error");
      }
      return;
    }
    if (btn.dataset.act !== "copy") return;
    try {
      await copyText(copyPayloadForMessage(m));
      setStatus(chatStatus, m.kind === "image" ? "已复制图片路径" : "已复制", "ok");
    } catch (_) {
      setStatus(chatStatus, "复制失败，请手动选择复制", "error");
    }
  });

  checkAll.addEventListener("change", () => {
    fileTbody.querySelectorAll("input.row-check").forEach((el) => {
      el.checked = checkAll.checked;
    });
    syncSelectionButtons();
  });

  fileTbody.addEventListener("change", (e) => {
    if (e.target.classList.contains("row-check")) syncSelectionButtons();
  });

  fileTbody.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const path = btn.dataset.path;
    if (btn.dataset.act === "dl") {
      downloadOne(path);
    } else if (btn.dataset.act === "pv") {
      previewFile(path, btn.dataset.kind);
    }
  });

  ["dragenter", "dragover"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((ev) => {
    dropzone.addEventListener(ev, (e) => {
      e.preventDefault();
      if (ev === "dragleave") dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", async (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    try {
      await handleDropItems(e.dataTransfer);
    } catch (_) {
      /* status already set in uploadFileList */
    }
  });

  $("#btn-send").addEventListener("click", sendMessage);
  $("#btn-recv").addEventListener("click", refreshMessages);
  $("#btn-copy").addEventListener("click", copyMessage);
  $("#btn-clear").addEventListener("click", () => {
    msgInput.value = "";
    clearPendingImages();
    setStatus(msgStatus, "已清空输入框");
  });

  msgInput.addEventListener("paste", (e) => {
    const items = [...(e.clipboardData?.items || [])];
    const imageItems = items.filter((it) => it.kind === "file" && it.type.startsWith("image/"));
    if (!imageItems.length) return;
    e.preventDefault();
    for (const it of imageItems) {
      const file = it.getAsFile();
      if (file) addPendingImage(file);
    }
    setStatus(msgStatus, `已粘贴 ${imageItems.length} 张图片，点击发送上传`, "ok");
  });

  pendingImagesEl.addEventListener("click", (e) => {
    const btn = e.target.closest(".pending-remove");
    if (!btn) return;
    const id = btn.dataset.pid;
    const idx = pendingImages.findIndex((p) => p.id === id);
    if (idx < 0) return;
    URL.revokeObjectURL(pendingImages[idx].url);
    pendingImages.splice(idx, 1);
    renderPendingImages();
  });

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }

  async function deleteMessageById(id, statusEl = msgStatus) {
    if (!id) return false;
    if (!confirm("确认删除该条消息？")) return false;
    const result = await api(`/api/messages/${encodeURIComponent(id)}`, { method: "DELETE" });
    setStatus(
      statusEl,
      result.deleted_file ? `已删除（并移除文件 ${result.deleted_file}）` : "已删除",
      "ok"
    );
    const data = await api("/api/messages");
    renderMessages(data.messages || []);
    if (result.deleted_file) await refreshFiles();
    return true;
  }

  msgList.addEventListener("click", async (e) => {
    const img = e.target.closest(".msg-image");
    if (img && img.dataset.path) {
      previewFile(img.dataset.path, "image");
      return;
    }

    const textEl = e.target.closest(".msg-text");
    if (textEl && !e.target.closest(".msg-use")) {
      textEl.classList.toggle("expanded");
      return;
    }

    const btn = e.target.closest(".msg-use");
    if (!btn) return;
    const act = btn.dataset.act;
    if (act === "copy") {
      const idx = Number(btn.dataset.idx);
      const m = messagesCache[idx];
      if (!m) return;
      try {
        await copyText(copyPayloadForMessage(m));
        setStatus(
          msgStatus,
          m.kind === "image" ? "已复制图片路径" : m.kind === "file" ? "已复制文件路径" : "已复制该条消息",
          "ok"
        );
      } catch (_) {
        setStatus(msgStatus, "复制失败，请手动选择复制", "error");
      }
      return;
    }
    if (act === "del") {
      try {
        await deleteMessageById(btn.dataset.id, msgStatus);
      } catch (err) {
        setStatus(msgStatus, err.message, "error");
      }
    }
  });

  $("#btn-clear-history").addEventListener("click", async () => {
    if (!confirm("确认清除全部历史消息？")) return;
    try {
      await api("/api/messages", { method: "DELETE" });
      msgPage = 1;
      chatLoadedCount = CHAT_PAGE_SIZE;
      chatNearBottom = true;
      renderMessages([]);
      setStatus(msgStatus, "已清除全部历史", "ok");
      if (chatStatus) setStatus(chatStatus, "已清除全部历史", "ok");
    } catch (err) {
      setStatus(msgStatus, err.message, "error");
    }
  });

  $("#btn-close-preview").addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (previewDialog.open) previewDialog.close();
  });
  window.addEventListener("resize", () => {
    if (!previewDialog.open || previewMaximized || !previewGeom) return;
    const pos = clampPreviewPos(previewGeom.left, previewGeom.top, previewGeom.width, previewGeom.height);
    previewGeom = { ...previewGeom, ...pos };
    applyPreviewGeom(previewGeom);
  });

  const VIEW_KEY = "transfer-hub-view";
  const VIEW_LABELS = { chat: "对话", admin: "后台" };
  const btnViewSwitch = $("#btn-view-switch");
  const viewMenu = $("#view-menu");
  const viewCurrent = $("#view-current");

  function closeViewMenu() {
    if (!viewMenu || !btnViewSwitch) return;
    viewMenu.hidden = true;
    btnViewSwitch.setAttribute("aria-expanded", "false");
  }

  function setView(view, { persist = true } = {}) {
    const next = view === "admin" ? "admin" : "chat";
    document.body.dataset.view = next;
    if (viewCurrent) viewCurrent.textContent = VIEW_LABELS[next];
    if (viewMenu) {
      viewMenu.querySelectorAll("[data-view]").forEach((el) => {
        el.setAttribute("aria-selected", el.dataset.view === next ? "true" : "false");
      });
    }
    if (persist) {
      try {
        localStorage.setItem(VIEW_KEY, next);
      } catch (_) {
        /* ignore */
      }
    }
    closeViewMenu();
  }

  function initViewSwitch() {
    let saved = "chat";
    try {
      const v = localStorage.getItem(VIEW_KEY);
      if (v === "chat" || v === "admin") saved = v;
    } catch (_) {
      /* ignore */
    }
    setView(saved, { persist: false });

    if (!btnViewSwitch || !viewMenu) return;

    btnViewSwitch.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = viewMenu.hidden;
      viewMenu.hidden = !open;
      btnViewSwitch.setAttribute("aria-expanded", open ? "true" : "false");
    });

    viewMenu.addEventListener("click", (e) => {
      const opt = e.target.closest("[data-view]");
      if (!opt) return;
      setView(opt.dataset.view);
    });

    document.addEventListener("click", (e) => {
      if (!viewMenu.hidden && !e.target.closest("#view-switch")) closeViewMenu();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeViewMenu();
    });
  }

  async function init() {
    initViewSwitch();
    const tip = $("#wechat-tip");
    if (tip && isWeChat()) tip.hidden = false;
    try {
      const cfg = await api("/api/config");
      messageHistoryLimit = Number(cfg.message_history_limit) || messageHistoryLimit;
      $("#msg-limit-hint").textContent = `（保留 ${messageHistoryLimit} 条）`;
    } catch (_) {
      /* ignore */
    }
    await Promise.all([refreshFiles(), refreshMessages()]);
  }

  init();
})();
