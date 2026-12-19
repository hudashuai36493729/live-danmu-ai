/* 网页展示版的在线演示：使用与安装版一致的本地关键词规则，不发起任何网络请求。 */
(function () {
  "use strict";

  var FALLBACK = "后台部门询问之后再做回复";
  var MIN_LENGTH = 2;
  var IGNORE_KEYWORDS = ["666", "哈哈哈", "...", "???"];
  var INTENTS = [
    {
      id: "intent-price",
      name: "价格咨询",
      keywords: ["多少钱", "价格", "优惠", "便宜", "几块", "打折", "划算", "贵"],
      scripts: [
        "今天直播间下单有专属价，具体的规格和到手价可以点一下下方小黄车，看到的就是实时价格。",
        "这个价格在直播间下单会更划算，优惠券记得先领，结算时自动抵扣。"
      ]
    },
    {
      id: "intent-shipping",
      name: "发货物流",
      keywords: ["发货", "快递", "物流", "几天到", "什么时候到", "包邮", "运费", "单号"],
      scripts: [
        "下单后一般 48 小时内发货，着急的话可以备注一下，我们尽量优先安排。",
        "默认发普通快递，偏远地区可能会慢一两天，单号出来后可以在订单里查看。",
        "直播间下单默认包邮，具体以订单页面显示为准。"
      ]
    },
    {
      id: "intent-product",
      name: "产品咨询",
      keywords: ["材质", "怎么用", "效果", "保质期", "规格", "颜色", "尺码", "适合", "好用吗", "有什么区别"],
      scripts: [
        "这款平时用起来比较省事，具体的规格和适用场景我贴在商品详情里了，下单前可以再核对一下。",
        "材质和尺寸都以商品页标注为准，拿不准的话可以把你的需求发出来，我帮你一起看。"
      ]
    },
    {
      id: "intent-promo",
      name: "优惠活动",
      keywords: ["活动", "满减", "赠品", "买一送一", "领券", "福利", "抽奖", "有什么赠"],
      scripts: [
        "今天直播间的活动是领券加满减，赠品数量有限，具体以商品页面显示为准。",
        "福利都在小黄车里，先领券再下单，能叠加的都会自动算进去。"
      ]
    },
    {
      id: "intent-aftersale",
      name: "售后问题",
      keywords: ["退货", "换货", "退款", "坏了", "破损", "售后", "质量有问题", "不合适"],
      scripts: [
        "收到货如果有问题先别急，在订单里联系客服，把情况拍下来发过去，会尽快给你处理。",
        "支持正常售后，具体规则以商品页面为准，有订单号发客服查起来会更快。"
      ]
    },
    {
      id: "intent-interaction",
      name: "主播互动",
      keywords: ["关注", "点赞", "主播好", "晚上好", "辛苦了", "唱歌", "聊天", "在吗", "来了"],
      scripts: [
        "欢迎来到直播间，喜欢的话点个关注，后面开播会第一时间看到。",
        "谢谢大家的点赞和陪伴，有问题直接在公屏打出来，我尽量一个个回。"
      ]
    }
  ];

  var THEME_KEY = "live-danmu-theme";
  var THEME_COLORS = { light: "#f6f4ef", dark: "#0b0b0c" };
  var themeButton = document.getElementById("theme-toggle");
  var themeLabel = document.getElementById("theme-label");
  var themeMeta = document.getElementById("theme-color");

  function currentTheme() {
    return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  }

  function syncTheme() {
    var theme = currentTheme();
    var next = theme === "dark" ? "白色" : "黑色";
    var label = "切换到" + next + "主题";
    if (themeButton) {
      themeButton.setAttribute("aria-label", label);
      themeButton.setAttribute("title", label);
    }
    if (themeLabel) themeLabel.textContent = next;
    if (themeMeta) themeMeta.setAttribute("content", THEME_COLORS[theme]);
    syncThemeImages(theme);
  }

  function syncThemeImages(theme) {
    var images = document.querySelectorAll("img[data-dark]");
    for (var i = 0; i < images.length; i++) {
      var img = images[i];
      var lightSrc = img.getAttribute("data-light");
      if (!lightSrc) {
        lightSrc = img.getAttribute("src");
        img.setAttribute("data-light", lightSrc);
      }
      var target = theme === "dark" ? img.getAttribute("data-dark") : lightSrc;
      if (target && img.getAttribute("src") !== target) img.setAttribute("src", target);
    }
  }

  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(THEME_KEY, theme); } catch (e) {}
    syncTheme();
  }

  syncTheme();
  if (themeButton) {
    themeButton.addEventListener("click", function () {
      setTheme(currentTheme() === "dark" ? "light" : "dark");
    });
  }

  var form = document.getElementById("demo-form");
  var userInput = document.getElementById("demo-user");
  var contentInput = document.getElementById("demo-input");
  var feed = document.getElementById("demo-feed");
  var empty = document.getElementById("demo-empty");
  if (!form || !contentInput || !feed) return;

  function clean(value, max) {
    return String(value == null ? "" : value).trim().slice(0, max);
  }

  function analyze(rawUser, rawContent) {
    var user = clean(rawUser, 20) || "观众";
    var content = clean(rawContent, 120);
    if (!content) return { filtered: true, reason: "弹幕内容为空", user: user, content: content };

    var reason = "";
    if (content.length < MIN_LENGTH) {
      reason = "短于 " + MIN_LENGTH + " 个字";
    } else if (/^\d+$/.test(content)) {
      reason = "纯数字";
    } else {
      var lower = content.toLowerCase();
      for (var i = 0; i < IGNORE_KEYWORDS.length; i++) {
        if (lower.indexOf(IGNORE_KEYWORDS[i].toLowerCase()) !== -1) {
          reason = "包含忽略关键词「" + IGNORE_KEYWORDS[i] + "」";
          break;
        }
      }
    }
    if (reason) return { filtered: true, reason: reason, user: user, content: content };

    var best = null;
    INTENTS.forEach(function (intent) {
      var hits = intent.keywords.filter(function (kw) { return content.indexOf(kw) !== -1; });
      if (!hits.length) return;
      var score = hits.reduce(function (sum, kw) { return sum + kw.length; }, 0) + hits.length * 0.5;
      if (!best || score > best.score) best = { score: score, intent: intent, hits: hits };
    });

    if (!best) {
      return { filtered: false, matched: false, fallback: true, intent: "未匹配", confidence: 0, script: "", reply: FALLBACK, user: user, content: content };
    }
    var enabled = best.intent.scripts;
    if (!enabled.length) {
      return { filtered: false, matched: false, fallback: true, intent: best.intent.name, confidence: 0, script: "", reply: FALLBACK, user: user, content: content };
    }
    return {
      filtered: false,
      matched: true,
      fallback: false,
      intent: best.intent.name,
      confidence: Math.min(0.9, 0.5 + 0.1 * best.hits.length),
      script: enabled[0],
      reply: enabled[0],
      user: user,
      content: content
    };
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function tag(text, cls) {
    return el("span", "tag" + (cls ? " " + cls : ""), text);
  }

  function render(result) {
    if (empty && empty.parentNode) empty.parentNode.removeChild(empty);

    var item = el("article", "feed-item");
    if (result.filtered) item.classList.add("feed-item--filtered");
    else if (result.fallback) item.classList.add("feed-item--fallback");

    var top = el("div", "feed-item__top");
    var avatar = el("span", "avatar", Array.from(result.user || "观")[0]);
    var name = el("span", "feed-item__name", result.user);
    var time = el("span", "feed-item__time", new Date().toLocaleTimeString("zh-CN", { hour12: false }));
    top.appendChild(avatar);
    top.appendChild(name);
    top.appendChild(time);
    item.appendChild(top);
    item.appendChild(el("p", "feed-item__msg", result.content));

    var tags = el("div", "feed-item__tags");
    if (result.filtered) {
      item.appendChild(el("span", "feed-item__label", "这条弹幕不会进入回复流程"));
      var reply = el("div", "feed-item__reply", "已过滤：" + result.reason + "。");
      item.appendChild(reply);
      tags.appendChild(tag("已过滤", "tag--filtered"));
      tags.appendChild(tag("过滤原因：" + result.reason, "tag--filtered"));
    } else {
      item.appendChild(el("span", "feed-item__label", "智能回复"));
      item.appendChild(el("div", "feed-item__reply", result.reply));
      tags.appendChild(tag(result.intent, result.fallback ? "tag--fallback" : "tag--intent"));
      tags.appendChild(tag("本地规则"));
      if (result.matched) {
        tags.appendChild(tag("置信度 " + Math.round(result.confidence * 100) + "%"));
        tags.appendChild(tag("命中话术"));
      } else {
        tags.appendChild(tag("话术库未命中 · 兜底", "tag--fallback"));
      }
    }
    item.appendChild(tags);

    feed.insertBefore(item, feed.firstChild);
    while (feed.children.length > 6) feed.removeChild(feed.lastChild);
  }

  function submit(text) {
    var result = analyze(userInput ? userInput.value : "", text != null ? text : contentInput.value);
    render(result);
    contentInput.value = "";
    contentInput.focus();
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!clean(contentInput.value, 120)) {
      contentInput.focus();
      return;
    }
    submit();
  });

  document.querySelectorAll(".demo-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      submit(chip.getAttribute("data-text") || "");
    });
  });
})();
