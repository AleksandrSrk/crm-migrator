define(["jquery"], function ($) {
  "use strict";

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k === "html") node.innerHTML = attrs[k];
        else node.setAttribute(k, attrs[k]);
      });
    }
    if (children && children.length) {
      children.forEach(function (c) {
        if (c == null) return;
        if (typeof c === "string") node.appendChild(document.createTextNode(c));
        else node.appendChild(c);
      });
    }
    return node;
  }

  function formatDate(iso) {
    try {
      var d = new Date(iso);
      return d.toLocaleString();
    } catch (e) {
      return iso || "";
    }
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function apiFetch(baseUrl, apiKey, path, opts) {
    opts = opts || {};
    opts.headers = opts.headers || {};
    opts.headers["X-API-Key"] = apiKey;
    // Бесплатный ngrok: иначе вместо JSON отдаётся HTML с кнопкой Visit Site
    if (/\.ngrok-free\.(app|dev)\b/i.test(baseUrl) || /\.ngrok\.io\b/i.test(baseUrl)) {
      opts.headers["ngrok-skip-browser-warning"] = "1";
    }
    if (opts.body && !opts.headers["Content-Type"]) {
      opts.headers["Content-Type"] = "application/json";
    }
    return fetch(baseUrl.replace(/\/$/, "") + path, opts).then(function (r) {
      if (!r.ok) {
        return r.text().then(function (t) {
          throw new Error("HTTP " + r.status + " " + t);
        });
      }
      if (r.status === 204) return null;
      return r.json();
    });
  }

  function markdownFromToolbar(textarea, before, after) {
    var start = textarea.selectionStart || 0;
    var end = textarea.selectionEnd || 0;
    var val = textarea.value || "";
    var selected = val.slice(start, end);
    var next = val.slice(0, start) + before + selected + after + val.slice(end);
    textarea.value = next;
    var cursor = start + before.length + selected.length + after.length;
    textarea.focus();
    textarea.setSelectionRange(cursor, cursor);
  }

  function CustomWidget() {
    var self = this;

    self._modalObserver = null;
    self._modalPollTimer = null;
    self._modalDebounce = null;
    self._lastModalTaskId = null;
    self._modalHostNode = null;
    self._settingsPinged = false;
    self._cssLoaded = false;
    self._globalClickBound = false;

    self._openOverlay = function (forcedTaskId) {
      try {
        self._ensureCss();
        var s0 = self.get_settings ? self.get_settings() : {};
        var widgetVer0 = (s0 && s0.version) || (self.params && self.params.version) || "";

        var prev = document.getElementById("crm-migrator-overlay");
        if (prev && prev.parentNode) prev.parentNode.removeChild(prev);

        var ov = document.createElement("div");
        ov.id = "crm-migrator-overlay";
        ov.style.position = "fixed";
        ov.style.left = "0";
        ov.style.top = "0";
        ov.style.right = "0";
        ov.style.bottom = "0";
        ov.style.background = "rgba(0,0,0,0.55)";
        ov.style.zIndex = "99999";
        ov.style.display = "flex";
        ov.style.alignItems = "flex-start";
        ov.style.justifyContent = "center";
        ov.style.padding = "20px";

        var box = document.createElement("div");
        box.style.background = "#fff";
        box.style.borderRadius = "12px";
        box.style.maxWidth = "980px";
        box.style.width = "100%";
        box.style.maxHeight = "85vh";
        box.style.overflow = "auto";
        box.style.boxShadow = "0 20px 60px rgba(0,0,0,0.25)";
        box.style.marginTop = "10px";

        var head = document.createElement("div");
        head.style.display = "flex";
        head.style.alignItems = "center";
        head.style.justifyContent = "space-between";
        head.style.gap = "10px";
        head.style.padding = "12px 14px";
        // Avoid double separators: keep content clean, rely on inner layout.
        head.style.borderBottom = "0";
        head.innerHTML =
          '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">' +
          '<a href="#" class="js-migrator-overlay-entity crm-migrator-entity-link" style="font-weight:700">Загрузка…</a>' +
          "</div>";

        var btnClose = document.createElement("button");
        btnClose.type = "button";
        btnClose.className = "crm-btn crm-btn--ghost";
        btnClose.textContent = "Закрыть";
        btnClose.addEventListener("click", function () {
          try {
            if (ov && ov.parentNode) ov.parentNode.removeChild(ov);
          } catch (e) {}
        });
        head.appendChild(btnClose);

        var mount = document.createElement("div");
        mount.style.padding = "10px 14px 14px";

        box.appendChild(head);
        box.appendChild(mount);
        ov.appendChild(box);
        document.body.appendChild(ov);

        ov.addEventListener("click", function (e) {
          if (e && e.target === ov) btnClose.click();
        });

        self._mountCommentsUi($(mount), forcedTaskId != null ? forcedTaskId : null);
        return true;
      } catch (e) {
        return false;
      }
    };

    self._bindGlobalTaskClick = function () {
      if (self._globalClickBound) return;
      self._globalClickBound = true;

      document.addEventListener(
        "click",
        function (e) {
          try {
            var t = e && e.target;
            if (!t) return;
            // Ignore our own overlay clicks
            if (t.closest && t.closest("#crm-migrator-overlay")) return;

            var node = t;
            for (var i = 0; i < 6 && node; i++) {
              if (node.getAttribute) {
                var rawId = node.getAttribute("data-task-id") || node.getAttribute("data-id");
                var cls = (node.className || "").toString().toLowerCase();
                if (rawId && /^\d+$/.test(String(rawId)) && (cls.indexOf("todo") >= 0 || cls.indexOf("task") >= 0)) {
                  // Let normal click happen unless user holds ctrl/shift
                  if (e.ctrlKey || e.metaKey || e.shiftKey) return;
                  e.preventDefault();
                  e.stopPropagation();
                  self._openOverlay(parseInt(String(rawId), 10));
                  return;
                }
              }
              if (node.tagName && node.tagName.toLowerCase() === "a" && node.href) {
                var href = String(node.href);
                var m = href.match(/(?:todo|tasks).*?(\d{5,})/i);
                if (m && m[1]) {
                  if (e.ctrlKey || e.metaKey || e.shiftKey) return;
                  e.preventDefault();
                  e.stopPropagation();
                  self._openOverlay(parseInt(m[1], 10));
                  return;
                }
              }
              node = node.parentNode;
            }
          } catch (e2) {}
        },
        true
      );
    };

    self._ensureCss = function () {
      if (self._cssLoaded) return;
      try {
        var s = self.get_settings ? self.get_settings() : {};
        var basePath = (s && s.path) || (self.params && self.params.path) || "";
        var ver = (s && s.version) || (self.params && self.params.version) || "";
        if (!basePath) return;
        // basePath usually ends with '/', but don't rely on it.
        if (!/\/$/.test(basePath)) basePath = basePath + "/";
        var href = basePath + "style.css" + (ver ? "?v=" + encodeURIComponent(String(ver)) : "");

        // Avoid duplicates (amo may rerender widgets).
        if (document.querySelector('link[href="' + href + '"]')) {
          self._cssLoaded = true;
          return;
        }
        var l = document.createElement("link");
        l.rel = "stylesheet";
        l.type = "text/css";
        l.href = href;
        (document.head || document.documentElement).appendChild(l);
        self._cssLoaded = true;
      } catch (e) {}
    };

    self._pingSettingsApi = function () {
      if (self._settingsPinged) return;
      self._settingsPinged = true;
      try {
        var s = self.get_settings ? self.get_settings() : {};
        var baseUrl = (s && s.api_base_url) || "";
        var apiKey = s && s.api_key;
        if (!baseUrl || !apiKey) return;
        // Fire-and-forget ping so we can see server logs.
        apiFetch(baseUrl, apiKey, "/widget/health", { method: "GET" })
          .then(function () {})
          .catch(function () {});
      } catch (e) {}
    };

    self.callbacks = {
      settings: function () {
        self._ensureCss();
        self._pingSettingsApi();
        return true;
      },
      onSave: function () {
        // Installation/settings screen may keep spinning until onSave returns true.
        // Do NOT validate via get_settings() here: amo may call onSave before values are available there.
        // Returning false can break save UX; we validate later when actually calling the API.
        return true;
      },
      init: function () {
        self._ensureCss();
        self._pingSettingsApi();
        return true;
      },
      bind_actions: function () {
        self._ensureCss();
        self._bindGlobalTaskClick();
        self._modalObserver = new MutationObserver(function () {
          if (self._modalDebounce) clearTimeout(self._modalDebounce);
          self._modalDebounce = setTimeout(function () {
            self._syncModalComments();
          }, 120);
        });
        self._modalObserver.observe(document.body, {
          childList: true,
          subtree: true,
          attributes: true,
          attributeFilter: ["style", "class", "hidden"]
        });
        self._modalPollTimer = setInterval(function () {
          self._syncModalComments();
        }, 700);
        return true;
      },
      render: function () {
        // Max compatibility: use jQuery html(string) and delegated handlers.
        try {
          self._ensureCss();
          self._pingSettingsApi();
          var area = "unknown";
          try {
            if (typeof self.system === "function") {
              var sys = self.system();
              if (sys && sys.area) area = String(sys.area);
            }
          } catch (eArea) {}

          // Do not render anything into amo right sidebar except settings screen.
          // We rely on overlay + click interception instead.
          if (area && area !== "settings") {
            return true;
          }

          var s = self.get_settings ? self.get_settings() : {};
          var baseUrl = (s && s.api_base_url) || "";
          var hasKey = !!(s && s.api_key);
          var ver = (s && s.version) || (self.params && self.params.version) || "";

          var html =
            '<div class="crm-migrator-mini">' +
            '<div class="crm-migrator-mini__row">' +
            '<div><b>CRM Migrator</b> <span class="crm-migrator-mini__muted">Task Comments</span> ' +
            (ver ? '<span class="crm-migrator-mini__muted">v' + escapeHtml(ver) + "</span>" : "") +
            "</div>" +
            "</div>" +
            '<div class="crm-migrator-mini__muted">API Base URL: ' +
            (baseUrl ? "<code>" + escapeHtml(baseUrl) + "</code>" : "<i>не задан</i>") +
            "</div>" +
            '<div class="crm-migrator-mini__muted">API Key: ' +
            (hasKey ? "задан" : "<i>не задан</i>") +
            "</div>" +
            "</div>";

          if (self.$el && self.$el.html) self.$el.html(html);
        } catch (e) {
          try {
            if (window && window.console && console.error) console.error("CRM Migrator widget render failed", e);
          } catch (e2) {}
        }
        return true;
      },
      destroy: function () {
        if (self._modalObserver) {
          self._modalObserver.disconnect();
          self._modalObserver = null;
        }
        if (self._modalPollTimer) {
          clearInterval(self._modalPollTimer);
          self._modalPollTimer = null;
        }
        if (self._modalDebounce) clearTimeout(self._modalDebounce);
        self._tearModalHost();
        return true;
      },
      todo: {
        selected: function () {
          // In task list multiactions, amo may not provide self.$el.
          // Show our UI in a simple overlay to avoid relying on amo modal APIs.
          try {
            self._openOverlay(null);
          } catch (e) {}
          return true;
        }
      }
    };

    self._insertHostInTaskModal = function (ctx, host) {
      try {
        var modal = ctx && ctx.modal;
        if (!modal) return false;

        // Find best body container.
        var body =
          modal.querySelector(".modal-body") ||
          modal.querySelector(".modal__inner .modal-body") ||
          modal.querySelector(".js-modal-body") ||
          modal.querySelector(".modal__body") ||
          modal;

        // Try to insert after the task header (keep title/description above widget).
        var header =
          modal.querySelector(".modal__head") ||
          modal.querySelector(".modal-todo__head") ||
          modal.querySelector(".todo-form__header") ||
          modal.querySelector(".todo-form__head") ||
          modal.querySelector("h1, h2");

        if (header && header.parentNode) {
          if (header.nextSibling) header.parentNode.insertBefore(host, header.nextSibling);
          else header.parentNode.appendChild(host);
        } else {
          if (body && body.firstChild) body.insertBefore(host, body.firstChild);
          else if (body) body.appendChild(host);
          else modal.appendChild(host);
        }

        // Make sure user sees the top part of modal after we inject.
        try {
          if (body && typeof body.scrollTop === "number") body.scrollTop = 0;
          if (modal && typeof modal.scrollTop === "number") modal.scrollTop = 0;
        } catch (eScroll) {}

        return true;
      } catch (e) {
        return false;
      }
    };

    self._elementVisible = function (node) {
      if (!node || !node.getBoundingClientRect) return false;
      var r = node.getBoundingClientRect();
      return r.width > 2 && r.height > 2;
    };

    self._findTaskModalContext = function () {
      var ta =
        document.querySelector(".modal.modal-todo textarea.js-task-result-textarea") ||
        document.querySelector(".modal-todo textarea[placeholder*=\"результат\"]") ||
        document.querySelector(".modal-todo textarea[placeholder*=\"Результат\"]");
      if (ta) {
        var mp = ta.closest(".modal");
        if (mp && self._elementVisible(mp)) return { modal: mp, anchor: ta };
      }
      var selectors = [".modal.modal-todo", ".modal", ".control-modal", "[role=\"dialog\"]", ".js-modal"];
      var i, j, nodes, m, ta2;
      for (i = 0; i < selectors.length; i++) {
        nodes = document.querySelectorAll(selectors[i]);
        for (j = 0; j < nodes.length; j++) {
          m = nodes[j];
          if (!self._elementVisible(m)) continue;
          ta2 =
            m.querySelector("textarea[placeholder*=\"результат\"]") ||
            m.querySelector("textarea[placeholder*=\"Результат\"]") ||
            m.querySelector("textarea[placeholder*=\"result\"]") ||
            m.querySelector("textarea[placeholder*=\"Add result\"]");
          if (ta2) return { modal: m, anchor: ta2 };
        }
      }
      return null;
    };

    self._taskIdFromModalContext = function (modal) {
      try {
        if (typeof AMOCRM !== "undefined" && AMOCRM.data && AMOCRM.data.current_task && AMOCRM.data.current_task.id) {
          return Number(AMOCRM.data.current_task.id);
        }
      } catch (e) {}
      try {
        if (typeof APP !== "undefined" && APP.data && APP.data.current_task && APP.data.current_task.id) {
          return Number(APP.data.current_task.id);
        }
      } catch (e2) {}
      try {
        if (modal) {
          var todoForm =
            modal.querySelector(".todo-form[data-id]") ||
            modal.querySelector("form.todo-form[data-id]") ||
            modal.querySelector(".todo-form");
          if (todoForm) {
            var tidForm = todoForm.getAttribute("data-id");
            if (tidForm && /^\d+$/.test(String(tidForm).trim())) {
              return parseInt(String(tidForm).trim(), 10);
            }
          }
          var inp = modal.querySelector("input[name=\"id\"], input[name=\"task_id\"]");
          if (inp && inp.value && /^\d+$/.test(String(inp.value).trim())) {
            return parseInt(inp.value.trim(), 10);
          }
          var dEl =
            modal.querySelector("[data-task-id]") ||
            modal.querySelector("[data-id][data-entity-type=\"task\"]") ||
            modal.querySelector("[data-element-id]");
          if (dEl) {
            var raw = dEl.getAttribute("data-task-id") || dEl.getAttribute("data-element-id") || dEl.getAttribute("data-id");
            if (raw && /^\d+$/.test(String(raw).trim())) return parseInt(String(raw).trim(), 10);
          }
        }
      } catch (e3) {}
      return null;
    };

    self._tearModalHost = function () {
      if (self._modalHostNode && self._modalHostNode.parentNode) {
        try {
          self._modalHostNode.parentNode.removeChild(self._modalHostNode);
        } catch (e) {}
      }
      self._modalHostNode = null;
      self._lastModalTaskId = null;
    };

    self._syncModalComments = function () {
      var apiBaseUrl = self.get_settings().api_base_url;
      var apiKey = self.get_settings().api_key;

      var ctx = self._findTaskModalContext();
      if (!ctx) {
        self._tearModalHost();
        return;
      }

      var tid = self._taskIdFromModalContext(ctx.modal);
      if (!tid) return;

      if (!apiBaseUrl || !apiKey) {
        if (
          self._lastModalTaskId === tid &&
          self._modalHostNode &&
          document.body.contains(self._modalHostNode) &&
          self._modalHostNode.getAttribute("data-migrator-stub") === "1"
        ) {
          return;
        }
        self._tearModalHost();
        self._lastModalTaskId = tid;
        var stub = document.createElement("div");
        stub.className = "crm-migrator-comments-mount";
        stub.setAttribute("data-migrator-stub", "1");
        stub.innerHTML =
          '<div class="crm-widget__empty">В настройках виджета (amoМаркет → интеграция) укажите <b>API Base URL</b> и <b>API Key</b> — тот же ключ, что <b>WIDGET_API_KEY</b> в .env на сервере.</div>';
        var bodyStub =
          ctx.modal.querySelector(".modal-body") ||
          ctx.modal.querySelector(".modal__inner .modal-body") ||
          ctx.modal.querySelector(".js-modal-body") ||
          ctx.modal.querySelector(".modal__body") ||
          ctx.modal;
        bodyStub.appendChild(stub);
        self._modalHostNode = stub;
        return;
      }

      if (
        self._lastModalTaskId === tid &&
        self._modalHostNode &&
        document.body.contains(self._modalHostNode)
      ) {
        return;
      }

      self._tearModalHost();
      self._lastModalTaskId = tid;

      var host = document.createElement("div");
      host.className = "crm-migrator-comments-mount crm-migrator-comments-mount--inline";
      if (!self._insertHostInTaskModal(ctx, host)) {
        try { ctx.modal.appendChild(host); } catch (eIns2) {}
      }
      self._modalHostNode = host;

      // IMPORTANT: don't inject full UI into amo task modal (it breaks layout).
      // Show a compact launcher that opens our own overlay on top.
      try {
        host.innerHTML =
          '<div class="crm-widget__empty">' +
          '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px">' +
          "<div><b>Комментарии к задаче</b> <span style=\"color:#667085\">ID: " +
          String(tid) +
          "</span></div>" +
          '<button type="button" class="crm-btn js-migrator-open-overlay">Открыть</button>' +
          "</div>" +
          "</div>";
        host.addEventListener(
          "click",
          function (e) {
            try {
              var btn = e && e.target && e.target.closest && e.target.closest(".js-migrator-open-overlay");
              if (!btn) return;
              e.preventDefault();
              e.stopPropagation();
              self._openOverlay(tid);
            } catch (e2) {}
          },
          true
        );
      } catch (eMount) {}
    };

    self._resolveAmoTaskId = function () {
      try {
        if (typeof self.list_selected === "function") {
          var ls = self.list_selected();
          var sel = ls && ls.selected;
          if (sel && sel.length && sel[0] && sel[0].id) {
            return sel[0].id;
          }
        }
      } catch (e) {}
      try {
        if (typeof AMOCRM !== "undefined" && AMOCRM.data && AMOCRM.data.current_task && AMOCRM.data.current_task.id) {
          return AMOCRM.data.current_task.id;
        }
      } catch (e2) {}
      try {
        if (typeof APP !== "undefined" && APP.data && APP.data.current_task && APP.data.current_task.id) {
          return APP.data.current_task.id;
        }
      } catch (e3) {}
      return null;
    };

    self._renderPanel = function () {
      // self.$el might be undefined in some areas (e.g. multiactions menu).
      var $t = self.$el;
      if (!$t || !$t.html) {
        try {
          $t = $("<div/>");
        } catch (e) {}
      }
      return self._mountCommentsUi($t, null);
    };

    self._mountCommentsUi = function ($target, forcedTaskId) {
      self._ensureCss();
      var apiBaseUrl = self.get_settings().api_base_url;
      var apiKey = self.get_settings().api_key;
      if (!apiBaseUrl || !apiKey) {
        $target.html(
          '<div class="crm-widget__empty">Настройте <b>API Base URL</b> и <b>API Key</b> в настройках интеграции.</div>'
        );
        return true;
      }

      var currentUserId = null;
      try {
        currentUserId = AMOCRM.constant("user").id;
      } catch (e) {}

      var amoTaskId = forcedTaskId != null ? forcedTaskId : self._resolveAmoTaskId();

      if (!amoTaskId) {
        $target.html(
          '<div class="crm-widget__empty">Отметь задачу в списке галочкой → на панели выделения «Ещё» → название виджета. Либо открой задачу — комментарии появятся внизу окна.</div>'
        );
        return true;
      }

      var root = el("div", { class: "crm-widget" }, []);
      if (forcedTaskId != null) root.classList.add("crm-widget--in-modal");

      var s = self.get_settings ? self.get_settings() : {};
      var widgetVer = (s && s.version) || (self.params && self.params.version) || "";

      var taskTitleEl = el("div", { class: "crm-widget__tasktitle", text: "" }, []);
      var taskDescEl = el("div", { class: "crm-widget__taskdesc", text: "" }, []);
      var headerTitle = el("div", { class: "crm-widget__title", text: "Комментарии к задаче" }, []);
      var headerMeta = el("div", { class: "crm-widget__subtitle", text: "" }, []);
      headerMeta.style.marginTop = "6px";

      var header = el("div", { class: "crm-widget__header" }, [taskTitleEl, taskDescEl, headerTitle, headerMeta]);

      var taskBar = el("div", { class: "crm-widget__taskbar" }, []);
      var btnRefresh = el("button", { class: "crm-btn crm-btn--ghost", type: "button", text: "Обновить" }, []);
      var btnEditTask = el("button", { class: "crm-btn crm-btn--ghost", type: "button", text: "Редактировать задачу" }, []);
      var btnDeleteTask = el("button", { class: "crm-btn crm-btn--danger", type: "button", text: "Удалить задачу" }, []);
      taskBar.appendChild(btnRefresh);
      taskBar.appendChild(btnEditTask);
      taskBar.appendChild(btnDeleteTask);

      var taskEditor = el("div", { class: "crm-widget__taskeditor crm-hidden" }, []);
      var taskTextarea = el("textarea", { class: "crm-textarea", rows: "4", placeholder: "Текст задачи (первая строка — заголовок)" }, []);
      var taskActions = el("div", { class: "crm-widget__row" }, []);
      var btnTaskSave = el("button", { class: "crm-btn", type: "button", text: "Сохранить" }, []);
      var btnTaskCancel = el("button", { class: "crm-btn crm-btn--ghost", type: "button", text: "Отмена" }, []);
      taskActions.appendChild(btnTaskSave);
      taskActions.appendChild(btnTaskCancel);
      taskEditor.appendChild(taskTextarea);
      taskEditor.appendChild(taskActions);

      var list = el("div", { class: "crm-widget__list" }, []);
      var composer = el("div", { class: "crm-widget__composer" }, []);
      var toolbar = el("div", { class: "crm-widget__toolbar" }, []);
      var btnBold = el("button", { class: "crm-btn crm-btn--tool", type: "button", text: "B" }, []);
      var btnItalic = el("button", { class: "crm-btn crm-btn--tool", type: "button", text: "I" }, []);
      var btnLink = el("button", { class: "crm-btn crm-btn--tool", type: "button", text: "Link" }, []);
      toolbar.appendChild(btnBold);
      toolbar.appendChild(btnItalic);
      toolbar.appendChild(btnLink);

      var textarea = el("textarea", { class: "crm-textarea", rows: "3", placeholder: "Напишите комментарий…" }, []);
      var actions = el("div", { class: "crm-widget__row" }, []);
      var btnSend = el("button", { class: "crm-btn", type: "button", text: "Отправить" }, []);
      actions.appendChild(btnSend);

      composer.appendChild(toolbar);
      composer.appendChild(textarea);
      composer.appendChild(actions);

      var state = {
        loading: false,
        editingId: null,
        beforeId: null
      };

      function renderComment(item) {
        var isMine = currentUserId && item.author_id && Number(item.author_id) === Number(currentUserId);
        var card = el("div", { class: "crm-comment" + (isMine ? " crm-comment--mine" : "") }, []);
        var meta = el("div", { class: "crm-comment__meta" }, [
          el(
            "div",
            { class: "crm-comment__author", text: (item.author_name || (item.author_id ? ("User " + item.author_id) : "—")) },
            []
          ),
          el("div", { class: "crm-comment__time", text: formatDate(item.created_at) }, [])
        ]);
        var body = el("div", { class: "crm-comment__body" }, [
          el("div", { class: "crm-comment__text", text: item.text }, [])
        ]);
        var controls = el("div", { class: "crm-comment__controls" }, []);
        var btnEdit = el("button", { class: "crm-btn crm-btn--ghost crm-btn--sm", type: "button", text: "Редактировать" }, []);
        var btnDel = el("button", { class: "crm-btn crm-btn--danger crm-btn--sm", type: "button", text: "Удалить" }, []);
        controls.appendChild(btnEdit);
        controls.appendChild(btnDel);

        btnEdit.addEventListener("click", function () {
          state.editingId = item.id;
          textarea.value = item.text;
          textarea.focus();
        });

        btnDel.addEventListener("click", function () {
          if (!confirm("Удалить комментарий?")) return;
          apiFetch(apiBaseUrl, apiKey, "/widget/comments/" + item.id, { method: "DELETE" })
            .then(function () { load(true); })
            .catch(function (e) { alert(e.message); });
        });

        card.appendChild(meta);
        card.appendChild(body);
        card.appendChild(controls);
        return card;
      }

      function setLoading(v) {
        state.loading = v;
        root.classList.toggle("crm-widget--loading", v);
        btnSend.disabled = v;
        btnRefresh.disabled = v;
      }

      function load(reset) {
        if (state.loading) return;
        setLoading(true);
        if (reset) {
          list.innerHTML = "";
          state.beforeId = null;
        }
        var q = "?limit=30";
        if (state.beforeId) q += "&before_id=" + encodeURIComponent(state.beforeId);

        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId + "/comments" + q, { method: "GET" })
          .then(function (items) {
            items.forEach(function (it) {
              list.appendChild(renderComment(it));
              state.beforeId = it.id;
            });
          })
          .catch(function (e) {
            list.innerHTML = '<div class="crm-widget__error">' + e.message + "</div>";
          })
          .finally(function () {
            setLoading(false);
          });
      }

      function loadTaskIntoEditor() {
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "GET" })
          .then(function (t) {
            var combined = (t.title || "") + (t.description ? ("\n" + t.description) : "");
            taskTextarea.value = combined.trim();
          })
          .catch(function (e) { alert(e.message); });
      }

      function loadTaskMeta() {
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "GET" })
          .then(function (t) {
            var title = (t && t.title) || "";
            var desc = (t && t.description) || "";
            var ent = "";
            var entHtml = "";
            if (t && t.entity_type && t.entity_id) {
              var et = String(t.entity_type);
              var eid = String(t.entity_id);
              var origin = (window && window.location && window.location.origin) ? window.location.origin : "";
              var path = "";
              // amo entity types are usually plural: contacts/companies/leads/customers
              if (et === "contacts" || et === "contact") path = "/contacts/detail/" + eid;
              else if (et === "companies" || et === "company") path = "/companies/detail/" + eid;
              else if (et === "leads" || et === "lead") path = "/leads/detail/" + eid;
              else if (et === "customers" || et === "customer") path = "/customers/detail/" + eid;
              var label = (et === "contacts" || et === "contact") ? "Контакт" :
                (et === "companies" || et === "company") ? "Компания" :
                (et === "leads" || et === "lead") ? "Сделка" :
                (et === "customers" || et === "customer") ? "Покупатель" :
                et;
              var displayName = (t && t.entity_name) ? String(t.entity_name) : "";
              var linkText = displayName ? (label + " " + displayName) : (label + " #" + eid);
              if (origin && path) {
                entHtml =
                  '<a class="crm-migrator-entity-link" href="' +
                  escapeHtml(origin + path) +
                  '" target="_blank" rel="noopener noreferrer">' +
                  escapeHtml(linkText) +
                  "</a>";
              } else {
                entHtml = escapeHtml(linkText);
              }
            }
            var html = "";
            // Fill "task title" and "task desc" blocks (separate from comments section)
            taskTitleEl.textContent = title ? title : "";
            taskDescEl.textContent = desc ? desc : "";

            // Under "Комментарии к задаче" we don't show entity link (it is already in popup header).
            headerMeta.innerHTML = "";

            // Update overlay header entity link text/href too
            try {
              var $a = document.querySelector("#crm-migrator-overlay .js-migrator-overlay-entity");
              if ($a) {
                if (entHtml) {
                  $a.outerHTML = entHtml.replace('class="crm-migrator-entity-link"', 'class="js-migrator-overlay-entity crm-migrator-entity-link"');
                } else {
                  $a.textContent = title ? title : "CRM Migrator";
                }
              }
            } catch (eHdr) {}
          })
          .catch(function () {});
      }

      btnRefresh.addEventListener("click", function () { load(true); });

      btnEditTask.addEventListener("click", function () {
        taskEditor.classList.remove("crm-hidden");
        loadTaskIntoEditor();
      });

      btnTaskCancel.addEventListener("click", function () {
        taskEditor.classList.add("crm-hidden");
      });

      btnTaskSave.addEventListener("click", function () {
        var text = taskTextarea.value || "";
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, {
          method: "PATCH",
          body: JSON.stringify({ text: text })
        })
          .then(function () {
            taskEditor.classList.add("crm-hidden");
          })
          .catch(function (e) { alert(e.message); });
      });

      btnDeleteTask.addEventListener("click", function () {
        if (!confirm("Удалить задачу в amoCRM? Комментарии останутся в БД (как удалённые).")) return;
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "DELETE" })
          .then(function () {
            $target.html('<div class="crm-widget__empty">Задача удалена.</div>');
          })
          .catch(function (e) { alert(e.message); });
      });

      btnBold.addEventListener("click", function () { markdownFromToolbar(textarea, "**", "**"); });
      btnItalic.addEventListener("click", function () { markdownFromToolbar(textarea, "*", "*"); });
      btnLink.addEventListener("click", function () {
        var url = prompt("Ссылка (URL):");
        if (!url) return;
        markdownFromToolbar(textarea, "[", "](" + url + ")");
      });

      btnSend.addEventListener("click", function () {
        var text = textarea.value || "";
        var payload = { text: text, author_id: currentUserId || null };

        var p;
        if (state.editingId) {
          p = apiFetch(apiBaseUrl, apiKey, "/widget/comments/" + state.editingId, {
            method: "PATCH",
            body: JSON.stringify({ text: text })
          });
        } else {
          p = apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId + "/comments", {
            method: "POST",
            body: JSON.stringify(payload)
          });
        }

        setLoading(true);
        var shouldReload = false;
        p.then(function () {
          textarea.value = "";
          state.editingId = null;
          shouldReload = true;
        })
          .catch(function (e) { alert(e.message); })
          .finally(function () {
            // IMPORTANT: load() early-returns while state.loading is true.
            // So we only call reload after we flip loading=false.
            setLoading(false);
            if (shouldReload) load(true);
          });
      });

      root.appendChild(header);
      root.appendChild(taskBar);
      root.appendChild(taskEditor);
      root.appendChild(list);
      root.appendChild(composer);

      // Footer with technical params (move away from comments header)
      var footer = el(
        "div",
        { class: "crm-widget__footer", text: (widgetVer ? "v" + String(widgetVer) + " • " : "") + "ID: " + String(amoTaskId) },
        []
      );
      root.appendChild(footer);

      $target.empty().append(root);
      load(true);
      loadTaskMeta();
      return true;
    };
  }

  return CustomWidget;
});

