const view = document.getElementById("view");

// 게시글 내용은 항상 텍스트 노드로 넣는다(innerHTML을 쓰지 않는다).
function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  const options = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.error === "string" ? data.error : data.error?.message;
    throw new Error(message || `요청 실패 (${response.status})`);
  }
  return data;
}

// 버튼을 누른 동안 중복 요청을 막고, 결과나 오류를 target에 그린다.
async function run(button, target, task) {
  button.disabled = true;
  target.replaceChildren(h("p", { class: "muted" }, "처리 중…"));
  try {
    target.replaceChildren(...[await task()].flat().filter(Boolean));
  } catch (error) {
    target.replaceChildren(h("p", { class: "error" }, error.message));
  } finally {
    button.disabled = false;
  }
}

const date = (iso) => iso.slice(0, 16).replace("T", " ");
const tags = (list) => h("span", { class: "tags" }, list.map((t) => h("span", { class: "tag" }, t)));
const postLink = (p) => h("a", { href: `#/posts/${p.id}` }, `#${p.id} ${p.title}`);
const field = (label, control) => h("label", {}, label, control);

function references(list) {
  if (!list?.length) return h("p", { class: "muted" }, "참고 게시글 없음");
  return h("ul", {}, list.map((p) => h("li", {}, postLink(p), p.score ? h("span", { class: "muted" }, ` 유사도 ${p.score.toFixed(2)}`) : null)));
}

function agentResult(result) {
  return h("section", { class: "result" },
    h("p", { class: "muted" }, `요청 유형: ${result.request_type_label}`),
    h("div", { class: "answer" }, result.answer),
    h("h3", {}, "사용한 tool"),
    result.used_tools.length ? tags(result.used_tools) : h("p", { class: "muted" }, "없음"),
    h("h3", {}, "참고 게시글"),
    references(result.suggestion ? result.suggestion.related_posts : result.references),
    h("details", {},
      h("summary", {}, `실행 과정 (${result.steps.length}단계${result.stop_reason === "max_steps" ? ", 반복 한도 도달" : ""})`),
      h("ol", {}, result.steps.map((s) =>
        h("li", { class: s.ok ? "" : "error" }, `${s.tool}(${JSON.stringify(s.arguments)}) → ${s.ok ? "성공" : s.error}`)))),
  );
}

async function listPage() {
  const posts = await api("/api/posts");
  const rows = h("tbody", {});
  const draw = (word) => {
    const found = posts.filter((p) => `${p.title} ${p.author} ${p.tags.join(" ")}`.toLowerCase().includes(word.toLowerCase()));
    rows.replaceChildren(...found.map((p) => h("tr", {},
      h("td", {}, h("a", { href: `#/posts/${p.id}` }, p.title), p.comment_count ? h("span", { class: "muted" }, ` [${p.comment_count}]`) : null),
      h("td", {}, p.author),
      h("td", {}, tags(p.tags)),
      h("td", { class: "muted nowrap" }, date(p.created_at)))));
  };
  draw("");
  return [
    h("h1", {}, `게시글 ${posts.length}개`),
    h("input", { placeholder: "제목, 작성자, 태그로 거르기", "aria-label": "목록 필터", oninput: (e) => draw(e.target.value) }),
    h("div", { class: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, ["제목", "작성자", "태그", "작성일"].map((t) => h("th", {}, t)))),
      rows)),
  ];
}

async function detailPage(id) {
  const post = await api(`/api/posts/${id}`);
  const summary = h("div", {});
  const summaryButton = h("button", {
    onclick: () => run(summaryButton, summary, async () => {
      const { data } = await api(`/api/posts/${id}/summary`, {});
      const list = (title, items) => items?.length ? [h("h3", {}, title), h("ul", {}, items.map((i) => h("li", {}, i)))] : [];
      return h("section", { class: "result" }, h("p", {}, data.summary), list("핵심 논점", data.key_points), list("남은 질문", data.open_questions));
    }),
  }, "AI 요약");

  const author = h("input", { required: "", maxlength: 50 });
  const body = h("textarea", { required: "", maxlength: 4000, rows: 3 });
  const commentError = h("p", { class: "error" });
  const form = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api(`/api/posts/${id}/comments`, { author: author.value, body: body.value });
        route();
      } catch (error) {
        commentError.textContent = error.message;
      }
    },
  }, field("작성자", author), field("댓글", body), h("button", {}, "댓글 달기"), commentError);

  return [
    h("h1", {}, post.title),
    h("p", { class: "muted" }, `#${post.id} · ${post.author} · ${date(post.created_at)} `, tags(post.tags)),
    h("div", { class: "answer" }, post.body),
    h("div", { class: "actions" }, summaryButton, h("a", { href: `#/ai/${post.id}` }, "이 글에 대해 Agent에게 묻기")),
    summary,
    h("h2", {}, `댓글 ${post.comments.length}`),
    h("ul", { class: "comments" }, post.comments.map((c) =>
      h("li", {}, h("strong", {}, c.author), h("span", { class: "muted" }, ` ${date(c.created_at)}`), h("div", { class: "answer" }, c.body)))),
    form,
  ];
}

function newPage() {
  const title = h("input", { required: "", maxlength: 200 });
  const body = h("textarea", { required: "", maxlength: 20000, rows: 10 });
  const tagInput = h("input", { placeholder: "쉼표로 구분" });
  const author = h("input", { required: "", maxlength: 50 });
  const check = h("div", { "aria-live": "polite" });
  const saveError = h("p", { class: "error" });

  const checkButton = h("button", {
    type: "button",
    class: "secondary",
    onclick: () => run(checkButton, check, async () => {
      const result = await api("/api/agent/run", {
        request: "이 질문을 게시판에 새 글로 올려도 될까요?",
        draft: { title: title.value, body: body.value, tags: tagInput.value },
      });
      const s = result.suggestion;
      if (!s) return agentResult(result);
      const level = { high: "높음", medium: "보통", low: "낮음" }[s.duplicate_level];
      return h("div", {},
        h("section", { class: "result" },
          h("h3", {}, `중복 가능성: ${level}`),
          h("p", {}, s.duplicate_reason),
          h("p", {}, s.target_post_id
            ? ["기존 글에 댓글을 다는 것을 권합니다 → ", postLink({ id: s.target_post_id, title: s.related_posts.find((p) => p.id === s.target_post_id)?.title ?? "해당 글" })]
            : "새 글로 작성하는 것을 권합니다."),
          h("p", {}, "추천 제목: ", h("strong", {}, s.suggested_title), " ",
            h("button", { type: "button", class: "small", onclick: () => { title.value = s.suggested_title; } }, "제목 적용")),
          h("p", {}, "추천 태그: ", tags(s.suggested_tags), " ",
            h("button", { type: "button", class: "small", onclick: () => { tagInput.value = s.suggested_tags.join(", "); } }, "태그 적용"))),
        agentResult(result));
    }),
  }, "AI로 점검");

  const form = h("form", {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        const post = await api("/api/posts", { title: title.value, body: body.value, author: author.value, tags: tagInput.value.split(",") });
        location.hash = `#/posts/${post.id}`;
      } catch (error) {
        saveError.textContent = error.message;
      }
    },
  },
    field("제목", title), field("본문", body), field("태그", tagInput), field("작성자", author),
    h("div", { class: "actions" }, checkButton, h("button", {}, "저장")),
    saveError);
  return [h("h1", {}, "글 작성"), form, check];
}

function aiPage(postId) {
  const question = h("textarea", { rows: 4, maxlength: 2000, required: "", placeholder: "예: 프로세스와 스레드 차이를 설명한 글을 찾아줘" });
  const postInput = h("input", { type: "number", min: 1, value: postId ?? "", placeholder: "선택" });
  const output = h("div", { "aria-live": "polite" });

  const ask = (button, task) => () => {
    if (!question.reportValidity()) return;
    run(button, output, task);
  };
  const ragButton = h("button", { type: "button" }, "게시판 근거로 답하기 (RAG)");
  const agentButton = h("button", { type: "button", class: "secondary" }, "Agent 실행");
  ragButton.addEventListener("click", ask(ragButton, async () => {
    const result = await api("/api/rag/ask", { question: question.value });
    return h("section", { class: "result" },
      result.grounded ? null : h("p", { class: "error" }, "근거 부족"),
      h("div", { class: "answer" }, result.answer),
      h("h3", {}, "참고 게시글"),
      references(result.references));
  }));
  agentButton.addEventListener("click", ask(agentButton, async () => {
    const body = { request: question.value };
    if (postInput.value) body.post_id = Number(postInput.value);
    return agentResult(await api("/api/agent/run", body));
  }));

  return [
    h("h1", {}, "AI 도우미"),
    field("질문 또는 요청", question),
    field("대상 게시글 번호 (Agent용)", postInput),
    h("div", { class: "actions" }, ragButton, agentButton),
    output,
  ];
}

async function route() {
  const [, page, id] = location.hash.split("/");
  const pages = {
    posts: () => detailPage(Number(id)),
    new: newPage,
    ai: () => aiPage(id),
  };
  const hash = location.hash;
  try {
    const nodes = await (pages[page] || listPage)();
    if (hash === location.hash) view.replaceChildren(...nodes); // 늦게 온 이전 화면은 버린다.
  } catch (error) {
    view.replaceChildren(h("p", { class: "error" }, error.message));
  }
}

window.addEventListener("hashchange", route);
route();
