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
    var timeoutMs = opts.timeoutMs || 12000;
    delete opts.timeoutMs;
    opts.headers = opts.headers || {};
    opts.headers["X-API-Key"] = apiKey;
    // Бесплатный ngrok: иначе вместо JSON отдаётся HTML с кнопкой Visit Site
    if (/\.ngrok-free\.(app|dev)\b/i.test(baseUrl) || /\.ngrok\.io\b/i.test(baseUrl)) {
      opts.headers["ngrok-skip-browser-warning"] = "1";
    }
    if (opts.body && !opts.headers["Content-Type"]) {
      opts.headers["Content-Type"] = "application/json";
    }
    var controller = null;
    var tmr = null;
    try {
      controller = new AbortController();
      opts.signal = controller.signal;
      tmr = setTimeout(function () {
        try { controller.abort(); } catch (e) {}
      }, timeoutMs);
    } catch (eCtrl) {}

    return fetch(baseUrl.replace(/\/$/, "") + path, opts).then(function (r) {
      if (!r.ok) {
        return r.text().then(function (t) {
          throw new Error("HTTP " + r.status + " " + t);
        });
      }
      if (r.status === 204) return null;
      return r.json();
    }).finally(function () {
      if (tmr) clearTimeout(tmr);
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
        head.className = "crm-overlay__head";
        head.innerHTML =
          '<div class="crm-overlay__head-left">' +
          '<a href="#" class="js-migrator-overlay-entity crm-migrator-entity-link">Загрузка…</a>' +
          "</div>";

        var btnClose = document.createElement("button");
        btnClose.type = "button";
        btnClose.className = "crm-btn crm-btn--ghost crm-btn--sm";
        btnClose.textContent = "Закрыть";
        btnClose.addEventListener("click", function () {
          try {
            if (ov && ov.parentNode) ov.parentNode.removeChild(ov);
          } catch (e) {}
        });
        head.appendChild(btnClose);

        var mount = document.createElement("div");
        mount.className = "crm-overlay__body";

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
      var spacer = el("div", { class: "crm-widget__taskbar-spacer" }, []);

      var badgeWrap = el("div", {}, []);
      var btnToggleDone = el("button", { class: "crm-btn crm-btn--ghost", type: "button", text: "Закрыть" }, []);

      var deadlineWrap = el("div", { class: "crm-widget__deadline-pop" }, []);
      var deadlineBtn = el("button", { class: "crm-widget__deadline", type: "button", text: "Дедлайн: —" }, []);
      var pop = el("div", { class: "crm-widget__pop crm-hidden" }, []);
      var popTitle = el("div", { class: "crm-widget__pop-title", text: "Перенос дедлайна" }, []);
      var dateInput = el("input", { class: "crm-widget__date", type: "date" }, []);
      var quickRow = el("div", { class: "crm-widget__pop-row" }, []);
      var btnTomorrow = el("button", { class: "crm-btn crm-btn--ghost crm-btn--sm crm-btn--pill", type: "button", text: "Завтра" }, []);
      var btnEow = el("button", { class: "crm-btn crm-btn--ghost crm-btn--sm crm-btn--pill", type: "button", text: "Конец недели" }, []);
      var btnPlus7 = el("button", { class: "crm-btn crm-btn--ghost crm-btn--sm crm-btn--pill", type: "button", text: "+7 дней" }, []);
      var btnPlus30 = el("button", { class: "crm-btn crm-btn--ghost crm-btn--sm crm-btn--pill", type: "button", text: "+30 дней" }, []);
      var btnClear = el("button", { class: "crm-btn crm-btn--danger crm-btn--sm crm-btn--pill", type: "button", text: "Сбросить" }, []);
      quickRow.appendChild(btnTomorrow);
      quickRow.appendChild(btnEow);
      quickRow.appendChild(btnPlus7);
      quickRow.appendChild(btnPlus30);
      quickRow.appendChild(btnClear);

      var popActions = el("div", { class: "crm-widget__row" }, []);
      var btnDeadlineSave = el("button", { class: "crm-btn", type: "button", text: "Сохранить" }, []);
      var btnDeadlineCancel = el("button", { class: "crm-btn crm-btn--ghost", type: "button", text: "Отмена" }, []);
      popActions.appendChild(btnDeadlineSave);
      popActions.appendChild(btnDeadlineCancel);

      pop.appendChild(popTitle);
      pop.appendChild(el("div", { class: "crm-widget__pop-row" }, [dateInput]));
      pop.appendChild(el("div", { style: "height:8px" }, []));
      pop.appendChild(quickRow);
      pop.appendChild(el("div", { style: "height:8px" }, []));
      pop.appendChild(popActions);

      deadlineWrap.appendChild(deadlineBtn);
      deadlineWrap.appendChild(pop);
      taskBar.appendChild(btnRefresh);
      taskBar.appendChild(btnEditTask);
      taskBar.appendChild(btnDeleteTask);
      taskBar.appendChild(spacer);
      taskBar.appendChild(badgeWrap);
      taskBar.appendChild(btnToggleDone);
      taskBar.appendChild(deadlineWrap);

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
        beforeId: null,
        taskTextCombined: "",
        taskCompleteTill: null,
        taskIsCompleted: null
      };

      function nowUnix() {
        return Math.floor(Date.now() / 1000);
      }

      function unixToDateOnly(ts) {
        try {
          if (!ts) return "";
          var d = new Date(Number(ts) * 1000);
          var y = d.getFullYear();
          var m = String(d.getMonth() + 1).padStart(2, "0");
          var dd = String(d.getDate()).padStart(2, "0");
          return y + "-" + m + "-" + dd;
        } catch (e) {
          return "";
        }
      }

      function dateOnlyToUnixEndOfDay(dateStr) {
        try {
          if (!dateStr) return null;
          var m = String(dateStr).match(/^(\d{4})-(\d{2})-(\d{2})$/);
          if (!m) return null;
          var y = Number(m[1]);
          var mo = Number(m[2]) - 1;
          var dd = Number(m[3]);
          // End of day local time (no time selection UX)
          var d = new Date(y, mo, dd, 23, 59, 0, 0);
          return Math.floor(d.getTime() / 1000);
        } catch (e) {
          return null;
        }
      }

      function endOfWeekUnix() {
        // End of current week (Sunday) 23:59 local time
        var d = new Date();
        var day = d.getDay(); // 0 Sun..6 Sat
        var add = (7 - day) % 7;
        var t = new Date(d.getFullYear(), d.getMonth(), d.getDate() + add, 23, 59, 0, 0);
        return Math.floor(t.getTime() / 1000);
      }

      function patchTask(extra, onOk) {
        // backend requires text; send our cached combined text
        var text = String(state.taskTextCombined || taskTextarea.value || "").trim();
        if (!text) {
          // last resort: fetch first
          apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "GET", timeoutMs: 8000 })
            .then(function (t) {
              var combined = (t.title || "") + (t.description ? ("\n" + t.description) : "");
              state.taskTextCombined = (combined || "").trim();
              patchTask(extra, onOk);
            })
            .catch(function (e) { alert(e.message); });
          return;
        }
        var body = { text: text };
        if (extra && typeof extra === "object") {
          Object.keys(extra).forEach(function (k) { body[k] = extra[k]; });
        }
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, {
          method: "PATCH",
          body: JSON.stringify(body)
        })
          .then(function () { if (onOk) onOk(); })
          .catch(function (e) { alert(e.message); });
      }

      function renderComment(item) {
        var isMine = currentUserId && item.author_id && Number(item.author_id) === Number(currentUserId);
        var card = el("div", { class: "crm-comment" + (isMine ? " crm-comment--mine" : "") }, []);
        var timeEl = el("div", { class: "crm-comment__time", text: formatDate(item.created_at) }, []);

        var menuWrap = el("div", { class: "crm-comment__menu" }, []);
        var btnKebab = el("button", { class: "crm-btn crm-btn--ghost crm-comment__kebab", type: "button", text: "⋯" }, []);
        var panel = el("div", { class: "crm-comment__menu-panel crm-hidden" }, []);

        var miEdit = el("button", { class: "crm-comment__menu-item", type: "button", text: "Редактировать" }, []);
        var miDel = el("button", { class: "crm-comment__menu-item crm-comment__menu-item--danger", type: "button", text: "Удалить" }, []);
        panel.appendChild(miEdit);
        panel.appendChild(miDel);

        function closeMenu() {
          panel.classList.add("crm-hidden");
        }

        btnKebab.addEventListener("click", function (e) {
          try { e.preventDefault(); e.stopPropagation(); } catch (e2) {}
          panel.classList.toggle("crm-hidden");
        });

        // Close on outside click
        document.addEventListener(
          "click",
          function (e) {
            try {
              if (panel.classList.contains("crm-hidden")) return;
              if (menuWrap.contains(e.target)) return;
              closeMenu();
            } catch (e2) {}
          },
          true
        );

        miEdit.addEventListener("click", function () {
          closeMenu();
          state.editingId = item.id;
          textarea.value = item.text;
          textarea.focus();
        });

        miDel.addEventListener("click", function () {
          closeMenu();
          if (!confirm("Удалить комментарий?")) return;
          apiFetch(apiBaseUrl, apiKey, "/widget/comments/" + item.id, { method: "DELETE" })
            .then(function () { load(true); })
            .catch(function (e) { alert(e.message); });
        });

        menuWrap.appendChild(btnKebab);
        menuWrap.appendChild(panel);

        var metaRight = el("div", { class: "crm-comment__meta-right" }, [timeEl, menuWrap]);

        var meta = el("div", { class: "crm-comment__meta" }, [
          el(
            "div",
            { class: "crm-comment__author", text: (item.author_name || (item.author_id ? ("User " + item.author_id) : "—")) },
            []
          ),
          metaRight
        ]);
        var body = el("div", { class: "crm-comment__body" }, [
          el("div", { class: "crm-comment__text", text: item.text }, [])
        ]);

        card.appendChild(meta);
        card.appendChild(body);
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
            state.taskTextCombined = (combined || "").trim();
            taskTextarea.value = state.taskTextCombined;
          })
          .catch(function (e) { alert(e.message); });
      }

      function loadTaskMeta() {
        function renderDeadlineChip() {
          try {
            var ts = state.taskCompleteTill;
            var isCompleted = state.taskIsCompleted === true;
            var overdue = false;
            if (!isCompleted && ts && Number(ts) > 0) overdue = Number(ts) < nowUnix();

            var label = "Дедлайн: —";
            if (ts && Number(ts) > 0) {
              // show date only (no time)
              var ds = unixToDateOnly(Number(ts));
              label = "Дедлайн: " + (ds || "—");
            }
            deadlineBtn.textContent = label;

            badgeWrap.innerHTML = "";
            if (isCompleted) {
              badgeWrap.appendChild(
                el("span", { class: "crm-widget__badge crm-widget__badge--done", text: "Выполнена" }, [])
              );
              btnToggleDone.textContent = "Открыть";
            } else if (overdue) {
              badgeWrap.appendChild(
                el("span", { class: "crm-widget__badge crm-widget__badge--overdue", text: "Просрочена" }, [])
              );
              btnToggleDone.textContent = "Закрыть";
            } else {
              btnToggleDone.textContent = "Закрыть";
            }

            dateInput.value = unixToDateOnly(ts);
          } catch (e) {}
        }

        function setOverlayHeaderHtml(htmlOrText) {
          try {
            var a = document.querySelector("#crm-migrator-overlay .js-migrator-overlay-entity");
            if (!a) return;
            if (typeof htmlOrText === "string" && htmlOrText.indexOf("<a") === 0) {
              a.outerHTML = htmlOrText.replace(
                'class="crm-migrator-entity-link"',
                'class="js-migrator-overlay-entity crm-migrator-entity-link"'
              );
            } else {
              a.textContent = String(htmlOrText || "");
            }
          } catch (e) {}
        }

        function tryFromModal() {
          try {
            // Only works when task modal is open (amo already rendered entity link)
            var ctx = self._findTaskModalContext && self._findTaskModalContext();
            if (!ctx || !ctx.modal) return false;
            var tid = self._taskIdFromModalContext && self._taskIdFromModalContext(ctx.modal);
            if (!tid || Number(tid) !== Number(amoTaskId)) return false;

            // Look for any entity detail link within modal
            var links = ctx.modal.querySelectorAll(
              'a[href*="/companies/detail/"],a[href*="/contacts/detail/"],a[href*="/leads/detail/"],a[href*="/customers/detail/"]'
            );
            if (!links || !links.length) return false;
            var chosen = null;
            for (var i = 0; i < links.length; i++) {
              var l = links[i];
              if (!l || !l.href) continue;
              var txt = (l.textContent || "").trim();
              if (!txt) continue;
              chosen = l;
              break;
            }
            if (!chosen) return false;

            var href = String(chosen.href);
            var text = (chosen.textContent || "").trim();
            if (!href || !text) return false;
            // Variant B: "Тип" muted + "Имя" bold, but keep link clickable.
            var mm = String(text).match(/^(Контакт|Компания|Сделка|Покупатель)\s+(.*)$/i);
            var typeLabel = mm && mm[1] ? mm[1] : "";
            var nameLabel = mm && mm[2] ? mm[2] : String(text);
            setOverlayHeaderHtml(
              '<a class="crm-migrator-entity-link crm-overlay__entity" href="' +
                escapeHtml(href) +
                '" target="_blank" rel="noopener noreferrer">' +
                (typeLabel ? '<span class="crm-overlay__entity-type">' + escapeHtml(typeLabel) + "</span>" : "") +
                '<span class="crm-overlay__entity-name">' + escapeHtml(nameLabel) + "</span>" +
                "</a>"
            );
            return true;
          } catch (e) {
            return false;
          }
        }

        // 1) Try to read entity from amo task modal (no API calls)
        if (tryFromModal()) return;

        // 2) Fallback: fetch from our backend (DB cache; may refresh from amo)
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "GET", timeoutMs: 8000 })
          .then(function (t) {
            var title = (t && t.title) || "";
            var desc = (t && t.description) || "";
            var combined = (title || "") + (desc ? ("\n" + desc) : "");
            state.taskTextCombined = (combined || "").trim();
            state.taskCompleteTill = (t && typeof t.complete_till !== "undefined") ? t.complete_till : null;
            state.taskIsCompleted = (t && typeof t.is_completed !== "undefined") ? (t.is_completed === true) : null;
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
                // Variant B: "Тип" muted + "Имя" bold, but keep link clickable.
                entHtml =
                  '<a class="crm-migrator-entity-link crm-overlay__entity" href="' +
                  escapeHtml(origin + path) +
                  '" target="_blank" rel="noopener noreferrer">' +
                  '<span class="crm-overlay__entity-type">' +
                  escapeHtml(label) +
                  "</span>" +
                  '<span class="crm-overlay__entity-name">' +
                  escapeHtml(displayName ? displayName : ("#" + eid)) +
                  "</span>" +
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
            if (entHtml) setOverlayHeaderHtml(entHtml);
            else setOverlayHeaderHtml(title ? title : ("Задача #" + String(amoTaskId)));

            renderDeadlineChip();
          })
          .catch(function () {
            // Fallback: never keep "Загрузка…" forever.
            setOverlayHeaderHtml("Задача #" + String(amoTaskId));
          });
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
        state.taskTextCombined = String(text || "").trim();
        patchTask({}, function () {
          taskEditor.classList.add("crm-hidden");
          loadTaskMeta();
        });
      });

      btnDeleteTask.addEventListener("click", function () {
        if (!confirm("Удалить задачу в amoCRM? Комментарии останутся в БД (как удалённые).")) return;
        apiFetch(apiBaseUrl, apiKey, "/widget/tasks/" + amoTaskId, { method: "DELETE" })
          .then(function () {
            $target.html('<div class="crm-widget__empty">Задача удалена.</div>');
          })
          .catch(function (e) { alert(e.message); });
      });

      function closePop() {
        pop.classList.add("crm-hidden");
      }

      deadlineBtn.addEventListener("click", function (e) {
        try { e.preventDefault(); e.stopPropagation(); } catch (e2) {}
        pop.classList.toggle("crm-hidden");
      });

      btnDeadlineCancel.addEventListener("click", function () { closePop(); });

      document.addEventListener(
        "click",
        function (e) {
          try {
            if (pop.classList.contains("crm-hidden")) return;
            if (deadlineWrap.contains(e.target)) return;
            closePop();
          } catch (e2) {}
        },
        true
      );

      btnTomorrow.addEventListener("click", function () {
        var d = new Date();
        d.setDate(d.getDate() + 1);
        var ds = unixToDateOnly(Math.floor(d.getTime() / 1000));
        dateInput.value = ds;
      });
      btnEow.addEventListener("click", function () {
        dateInput.value = unixToDateOnly(endOfWeekUnix());
      });
      btnPlus7.addEventListener("click", function () {
        var d = new Date();
        d.setDate(d.getDate() + 7);
        dateInput.value = unixToDateOnly(Math.floor(d.getTime() / 1000));
      });
      btnPlus30.addEventListener("click", function () {
        var d = new Date();
        d.setDate(d.getDate() + 30);
        dateInput.value = unixToDateOnly(Math.floor(d.getTime() / 1000));
      });
      btnClear.addEventListener("click", function () { dateInput.value = ""; });

      btnDeadlineSave.addEventListener("click", function () {
        var v = String(dateInput.value || "").trim();
        var ts = v ? dateOnlyToUnixEndOfDay(v) : 0;
        closePop();
        patchTask({ complete_till: ts }, function () {
          loadTaskMeta();
        });
      });

      btnToggleDone.addEventListener("click", function () {
        var next = !(state.taskIsCompleted === true);
        patchTask({ is_completed: next }, function () {
          loadTaskMeta();
        });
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

