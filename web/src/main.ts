// The demo front: pick a person, ask a question, read an answer that cites its sources.
// It signs in through the API's demo sign-in, which stands in for the company's own.

interface Person {
  id: string;
  name: string;
  title: string;
  office: string;
}

interface Passage {
  document_id: string;
  title: string;
  version: number;
  status: string;
  effective: string;
  text: string;
}

interface Answer {
  question: string;
  answered: boolean;
  text: string;
  reason: string | null;
  citations: { n: number; passage: Passage }[];
  model: string;
  seconds: number;
}

// People whose rights differ the most, listed first.
const FEATURED = [
  "helene.marchand",
  "alice.morel",
  "bruno.leroy",
  "joana.silva",
  "emma.petit",
  "sam.okafor",
];

const EXAMPLES = [
  "Combien de jours de congés payés a un salarié à temps plein ?",
  "Quel est le prix du module Route par véhicule et par mois ?",
  "Quel est le montant de l'offre indicative du projet Héron ?",
  "What does the billing service alert on?",
];

const REASONS: Record<string, string> = {
  no_passages: "No document this person may read matches",
  not_answerable: "the documents this person may read do not answer",
  uncited: "the model cited no source, so its answer was dropped",
  invalid_output: "the model's reply could not be read",
  no_reply: "the model gave no reply",
};

function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`missing #${id}`);
  return found as T;
}

const select = element<HTMLSelectElement>("person");
const identity = element<HTMLElement>("identity");
const form = element<HTMLFormElement>("ask");
const input = element<HTMLInputElement>("question");
const submit = element<HTMLButtonElement>("submit");
const examples = element<HTMLElement>("examples");
const error = element<HTMLElement>("error");
const answers = element<HTMLOListElement>("answers");

let people = new Map<string, Person>();
let token = "";
let renewAt = 0;
let asked = 0;

function node<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: { className?: string; text?: string } = {},
  ...children: (Node | string)[]
): HTMLElementTagNameMap[K] {
  const created = document.createElement(tag);
  if (props.className) created.className = props.className;
  if (props.text !== undefined) created.textContent = props.text;
  created.append(...children);
  return created;
}

function showError(message: string): void {
  error.textContent = message;
  error.hidden = message === "";
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
    throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

// A token for `id`, kept with when it must be renewed (a minute before it expires).
async function fetchToken(id: string): Promise<void> {
  const result = await api<{ token: string; expires_in: number }>("/demo/sign-in", {
    method: "POST",
    body: JSON.stringify({ user: id }),
  });
  // Switched to someone else meanwhile: this token is for nobody on screen.
  if (select.value !== id) return;
  token = result.token;
  renewAt = Date.now() + (result.expires_in - 60) * 1000;
}

async function signIn(id: string): Promise<void> {
  token = "";
  answers.replaceChildren();
  showError("");
  const person = people.get(id);
  if (!person) return;
  await fetchToken(id);
  if (select.value !== id) return;
  identity.replaceChildren(
    node("strong", { text: person.name }),
    `, ${person.title}, ${person.office}. Answers come only from the documents ${person.name} may read.`,
  );
  history.replaceState(null, "", `#${id}`);
}

// The answer's text with each [n] turned into a link to its source.
function cited(text: string, prefix: string): Node[] {
  const parts: Node[] = [];
  let last = 0;
  for (const match of text.matchAll(/\[(\d+)\]/g)) {
    const index = match.index ?? 0;
    parts.push(document.createTextNode(text.slice(last, index)));
    const link = node("a", { className: "cite", text: match[1] ?? "" });
    link.href = `#${prefix}-${match[1]}`;
    link.setAttribute("aria-label", `source ${match[1]}`);
    parts.push(link);
    last = index + match[0].length;
  }
  parts.push(document.createTextNode(text.slice(last)));
  return parts;
}

// Models and documents write Markdown; the page shows plain text.
function plain(text: string): string {
  return text.replace(/\*\*|__/g, "").replace(/^#{1,6}\s+/gm, "");
}

const EXCERPT = 400;

// A passage as a reader wants it: without the title it repeats, cut when long.
function excerpt(passage: Passage): string {
  const lines = plain(passage.text).split("\n");
  if (lines[0]?.trim() === passage.title) lines.shift();
  const text = lines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return text.length > EXCERPT ? `${text.slice(0, EXCERPT).trimEnd()}…` : text;
}

function source(prefix: string, n: number, passage: Passage): HTMLLIElement {
  const meta = node(
    "span",
    { className: "meta" },
    `${passage.document_id} · v${passage.version} · ${passage.effective}`,
  );
  const header = node(
    "header",
    {},
    node("a", { className: "cite", text: String(n) }),
    node("strong", { text: passage.title }),
    meta,
  );
  if (passage.status !== "current")
    header.append(node("span", { className: "badge", text: passage.status }));
  const item = node("li", { className: "source" }, header, node("p", { text: excerpt(passage) }));
  item.id = `${prefix}-${n}`;
  return item;
}

function render(answer: Answer): HTMLLIElement {
  asked += 1;
  const prefix = `a${asked}`;
  const card = node("li", { className: answer.answered ? "answer" : "answer refused" });
  card.append(
    node("h2", { text: answer.question }),
    node("p", { className: "text" }, ...cited(plain(answer.text), prefix)),
  );
  if (answer.citations.length) {
    card.append(
      node(
        "ol",
        { className: "sources" },
        ...answer.citations.map((c) => source(prefix, c.n, c.passage)),
      ),
    );
  }
  const why = answer.reason ? (REASONS[answer.reason] ?? answer.reason) : "";
  card.append(
    node(
      "p",
      { className: "footnote" },
      answer.reason === "no_passages"
        ? `${why}: no model was asked.`
        : `${answer.model} · ${answer.seconds.toFixed(1)} s${why ? ` · ${why}` : ""}`,
    ),
  );
  return card;
}

async function ask(question: string): Promise<void> {
  showError("");
  if (!token) {
    showError("Still signing in; ask again in a moment.");
    return;
  }
  const asker = select.value;
  submit.disabled = true;
  submit.textContent = "Asking…";
  try {
    if (Date.now() > renewAt) await fetchToken(asker);
    const answer = await api<Answer>("/answer", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    // The answer was for whoever asked; it is not shown to someone signed in since.
    if (select.value !== asker) return;
    answers.prepend(render(answer));
    input.value = "";
  } catch (failure) {
    showError(failure instanceof Error ? failure.message : String(failure));
  } finally {
    submit.disabled = false;
    submit.textContent = "Ask";
  }
}

async function start(): Promise<void> {
  const list = await api<Person[]>("/demo/people");
  people = new Map(list.map((p) => [p.id, p]));
  const option = (p: Person) => {
    const created = node("option", { text: `${p.name} — ${p.title}` });
    created.value = p.id;
    return created;
  };
  const featured = FEATURED.flatMap((id) => (people.has(id) ? [people.get(id) as Person] : []));
  const others = list
    .filter((p) => !FEATURED.includes(p.id))
    .sort((a, b) => a.name.localeCompare(b.name));
  const groups: [string, Person[]][] = [
    ["Different rights", featured],
    ["Everyone else", others],
  ];
  for (const [label, members] of groups) {
    const group = node("optgroup");
    group.label = label;
    group.append(...members.map(option));
    select.append(group);
  }
  const wanted = decodeURIComponent(location.hash.slice(1));
  select.value = people.has(wanted) ? wanted : (FEATURED[0] ?? "");
  examples.append(
    ...EXAMPLES.map((text) => {
      const chip = node("button", { className: "chip", text });
      chip.type = "button";
      chip.addEventListener("click", () => {
        input.value = text;
        void ask(text);
      });
      return chip;
    }),
  );
  await signIn(select.value);
}

select.addEventListener("change", () => {
  signIn(select.value).catch((failure: unknown) => showError(String(failure)));
});
form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (question) void ask(question);
});
start().catch((failure: unknown) =>
  showError(`The demo needs the API with RAG_DEMO_SIGN_IN=1: ${String(failure)}`),
);
