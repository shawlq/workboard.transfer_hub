(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  const fileTbody = $("#file-tbody");
  const fileStatus = $("#file-status");
  const msgStatus = $("#msg-status");
  const msgInput = $("#msg-input");
  const msgList = $("#msg-list");
  const pendingImagesEl = $("#pending-images");
  const dropzone = $("#dropzone");
  const checkAll = $("#check-all");
  const btnDownload = $("#btn-download-selected");
  const btnDelete = $("#btn-delete-selected");
  const previewDialog = $("#preview-dialog");
  const previewBody = $("#preview-body");
  const previewTitle = $("#preview-title");

  let filesCache = [];
  let messagesCache = [];
  /** @type {{ id: string, file: File, url: string }[]} */
  let pendingImages = [];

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

  function renderFiles(files) {
    filesCache = files;
    if (!files.length) {
      fileTbody.innerHTML = '<tr><td colspan="5" class="empty">暂无文件</td></tr>';
      checkAll.checked = false;
      syncSelectionButtons();
      return;
    }
    fileTbody.innerHTML = files
      .map((f) => {
        const canPreview = f.kind === "image" || f.kind === "text";
        return `<tr>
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

  async function refreshFiles() {
    setStatus(fileStatus, "加载中…");
    try {
      const data = await api("/api/files");
      renderFiles(data.files || []);
      setStatus(fileStatus, `共 ${data.files.length} 个文件`, "ok");
    } catch (e) {
      setStatus(fileStatus, e.message, "error");
    }
  }

  async function uploadFileList(fileList, pathMap) {
    const files = [...fileList];
    if (!files.length) return;
    const fd = new FormData();
    for (const f of files) {
      const rel = (pathMap && pathMap.get(f)) || f.webkitRelativePath || f.name;
      fd.append("files", f, f.name);
      fd.append("relative_paths", rel.replace(/\\/g, "/"));
    }
    setStatus(fileStatus, `正在上传 ${files.length} 个文件…`);
    try {
      const data = await api("/api/files/upload", { method: "POST", body: fd });
      setStatus(fileStatus, `已上传 ${data.saved.length} 个文件`, "ok");
      await refreshFiles();
    } catch (e) {
      setStatus(fileStatus, e.message, "error");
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

  function renderPendingImages() {
    if (!pendingImages.length) {
      pendingImagesEl.hidden = true;
      pendingImagesEl.innerHTML = "";
      return;
    }
    pendingImagesEl.hidden = false;
    pendingImagesEl.innerHTML = pendingImages
      .map(
        (p) => `<div class="pending-item">
          <img src="${p.url}" alt="待发送图片" />
          <button type="button" class="pending-remove" data-pid="${escapeAttr(p.id)}" title="移除">×</button>
        </div>`
      )
      .join("");
  }

  function clearPendingImages() {
    for (const p of pendingImages) URL.revokeObjectURL(p.url);
    pendingImages = [];
    renderPendingImages();
  }

  function addPendingImage(file) {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const url = URL.createObjectURL(file);
    pendingImages.push({ id, file, url });
    renderPendingImages();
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

  function renderMessages(messages) {
    messagesCache = messages || [];
    if (!messagesCache.length) {
      msgList.innerHTML = '<li class="empty">暂无消息</li>';
      return;
    }
    const ordered = [...messagesCache].reverse();
    msgList.innerHTML = ordered
      .map((m, i) => {
        const idx = messagesCache.length - 1 - i;
        const isImage = m.kind === "image" && m.path;
        const body = isImage
          ? `${m.text ? `<div class="msg-text">${escapeHtml(m.text)}</div>` : ""}
             <img class="msg-image" src="/api/files/raw?path=${encodeURIComponent(m.path)}" alt="${escapeAttr(m.path)}" data-path="${escapeAttr(m.path)}" />
             <span class="msg-image-path">${escapeHtml(m.path)}</span>`
          : `<div class="msg-text">${escapeHtml(m.text || "")}</div>`;
        return `<li>
          <div class="msg-meta">
            <span>${escapeHtml(m.created_at || "")}</span>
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

  async function refreshMessages() {
    setStatus(msgStatus, "接收中…");
    try {
      const data = await api("/api/messages");
      renderMessages(data.messages || []);
      setStatus(msgStatus, `已接收 ${data.messages.length} 条`, "ok");
    } catch (e) {
      setStatus(msgStatus, e.message, "error");
    }
  }

  async function sendMessage() {
    const text = msgInput.value;
    const images = [...pendingImages];
    if (!text.trim() && !images.length) {
      setStatus(msgStatus, "没有可发送的内容", "error");
      return;
    }
    try {
      setStatus(msgStatus, "发送中…");
      const savedPaths = [];
      if (images.length) {
        const fd = new FormData();
        images.forEach((item, i) => {
          const rel = clipboardFileName(item.file, i);
          fd.append("files", item.file, item.file.name || `paste.${IMAGE_MIME_EXT[item.file.type] || "png"}`);
          fd.append("relative_paths", rel);
        });
        const up = await api("/api/files/upload", { method: "POST", body: fd });
        savedPaths.push(...(up.saved || []));
      }

      for (const path of savedPaths) {
        await api("/api/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: text.trim() && savedPaths.length === 1 ? text : "",
            kind: "image",
            path,
          }),
        });
      }

      if (text.trim() && (savedPaths.length === 0 || savedPaths.length > 1)) {
        await api("/api/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, kind: "text" }),
        });
      }

      msgInput.value = "";
      clearPendingImages();
      setStatus(msgStatus, savedPaths.length ? `已发送（图片已存入文件管理）` : "已发送", "ok");
      await Promise.all([refreshMessages(), refreshFiles()]);
    } catch (e) {
      setStatus(msgStatus, e.message, "error");
    }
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
  $("#file-input").addEventListener("change", (e) => {
    uploadFileList(e.target.files);
    e.target.value = "";
  });
  $("#folder-input").addEventListener("change", (e) => {
    uploadFileList(e.target.files);
    e.target.value = "";
  });
  $("#btn-refresh-files").addEventListener("click", refreshFiles);
  $("#btn-download-selected").addEventListener("click", downloadSelected);
  $("#btn-delete-selected").addEventListener("click", deleteSelected);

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
    await handleDropItems(e.dataTransfer);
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
        const payload = m.kind === "image" && m.path ? m.path : m.text || "";
        await copyText(payload);
        setStatus(msgStatus, m.kind === "image" ? "已复制图片路径" : "已复制该条消息", "ok");
      } catch (_) {
        setStatus(msgStatus, "复制失败，请手动选择复制", "error");
      }
      return;
    }
    if (act === "del") {
      const id = btn.dataset.id;
      if (!id) return;
      if (!confirm("确认删除该条消息？")) return;
      try {
        const result = await api(`/api/messages/${encodeURIComponent(id)}`, { method: "DELETE" });
        setStatus(
          msgStatus,
          result.deleted_file ? `已删除（并移除文件 ${result.deleted_file}）` : "已删除",
          "ok"
        );
        const data = await api("/api/messages");
        renderMessages(data.messages || []);
        if (result.deleted_file) await refreshFiles();
      } catch (err) {
        setStatus(msgStatus, err.message, "error");
      }
    }
  });

  $("#btn-clear-history").addEventListener("click", async () => {
    if (!confirm("确认清除全部历史消息？")) return;
    try {
      await api("/api/messages", { method: "DELETE" });
      renderMessages([]);
      setStatus(msgStatus, "已清除全部历史", "ok");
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

  async function init() {
    const tip = $("#wechat-tip");
    if (tip && isWeChat()) tip.hidden = false;
    try {
      const cfg = await api("/api/config");
      $("#msg-limit-hint").textContent = `（保留 ${cfg.message_history_limit} 条）`;
    } catch (_) {
      /* ignore */
    }
    await Promise.all([refreshFiles(), refreshMessages()]);
  }

  init();
})();
