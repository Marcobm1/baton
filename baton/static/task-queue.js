// The queue on /tasks: select, move, drag and drop queued tasks.
// static/live.js replaces #tasks-live while nothing is held, so setup() runs
// again on the new rows after each update; the AbortController removes the
// window listeners of the previous run.
(() => {
function setup(tools, signal) {
  const rows = [...document.querySelectorAll("[data-queue-id]")];
  const all = document.getElementById("queue-all");
  const error = document.getElementById("queue-error");
  const PRIORITIES = ["high", "normal", "low"];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let pending = false;
  let drag = null;       // the drag in progress, see start()
  let armed = null;      // a press that may become a drag
  let swallowClick = false;
  const selected = () => rows.filter(row => row.querySelector(".queue-check").checked);
  function update() {
    const count = selected().length;
    all.checked = count === rows.length;
    all.indeterminate = count > 0 && !all.checked;
    tools.querySelectorAll("[data-action]").forEach(button => button.disabled = pending || !count);
  }
  async function submit(action, ids, target = "") {
    if (pending || (action === "cancel" && !confirm(tools.dataset.confirm))) return false;
    pending = true;
    update();
    error.textContent = "";
    const body = new URLSearchParams({action, target, csrf: tools.dataset.csrf,
      version: tools.dataset.version, priority: document.getElementById("queue-priority").value});
    ids.forEach(id => body.append("ids", id));
    try {
      const result = await fetch("/tasks/queue", {method: "POST", body});
      if (result.ok || result.status === 409) {
        // Show the server's order in place; reload only if that fails.
        if (!window.BatonLive || !await window.BatonLive.refresh()) location.reload();
        return true;
      }
      error.textContent = (await result.json()).detail || tools.dataset.error;
    } catch {
      error.textContent = tools.dataset.error;
    }
    pending = false;
    update();
    return false;
  }
  all.addEventListener("change", () => {
    rows.forEach(row => row.querySelector(".queue-check").checked = all.checked);
    update();
  });
  tools.addEventListener("click", event => {
    const button = event.target.closest("[data-action]");
    if (button) submit(button.dataset.action, selected().map(row => row.dataset.queueId));
  });
  for (const [index, row] of rows.entries()) {
    const id = row.dataset.queueId;
    row.querySelector(".queue-check").addEventListener("change", update);
    row.querySelectorAll("[data-move]").forEach(button => {
      button.disabled = button.dataset.move === "up" ? index === 0 : index === rows.length - 1;
      button.addEventListener("click", async () => {
        pendingFocus = {id, move: button.dataset.move};
        if (!await submit(button.dataset.move, [id])) pendingFocus = null;
      });
    });
    row.querySelectorAll("a").forEach(link => link.draggable = false);
  }

  // ------------------------------------------------------------ drag and drop
  // The same rules as task_queue.move_tasks() on the server, so the page can say
  // where a task may go while it is dragged. The server still checks every move.
  const queue = rows.map(row => ({
    id: row.dataset.queueId, row, priority: row.dataset.priority,
    parents: (row.dataset.parents || "").split(" ").filter(Boolean),
  }));
  const byId = new Map(queue.map(task => [task.id, task]));
  const prioIndex = priority => Math.max(0, PRIORITIES.indexOf(priority));

  function orderedQueue(order, priorityOf) {
    // task_queue.ordered_queue() with every row ranked by its place in `order`.
    const rank = new Map(order.map((task, i) => [task.id, i]));
    const waiting = new Map(order.map(task => [task.id, task.parents.filter(p => rank.has(p)).length]));
    const ready = order.filter(task => !waiting.get(task.id));
    const key = task => [prioIndex(priorityOf(task)), rank.get(task.id)];
    const result = [];
    while (ready.length) {
      ready.sort((a, b) => key(a)[0] - key(b)[0] || key(a)[1] - key(b)[1]);
      const task = ready.shift();
      result.push(task);
      for (const child of order) {
        if (child.parents.includes(task.id)) {
          waiting.set(child.id, waiting.get(child.id) - 1);
          if (!waiting.get(child.id)) ready.push(child);
        }
      }
    }
    return result;
  }

  function blockOf(id) {
    const moving = new Set([id]);
    for (const task of queue) {  // parents already precede children
      if (task.parents.some(p => moving.has(p))) moving.add(task.id);
    }
    return queue.filter(task => moving.has(task.id));
  }

  function plan(block, rest, index) {
    // Where the block lands when inserted before rest[index] (index = rest.length: at the end).
    const own = block[0].priority;
    const after = index === rest.length || (index > 0 && rest[index - 1].priority === own);
    const target = after ? rest[index - 1] : rest[index];
    const order = [...rest.slice(0, index), ...block, ...rest.slice(index)];
    const result = {action: after ? "after" : "before", target: target.id, priority: target.priority, order};
    result.same = order.every((task, i) => task === queue[i]);
    const later = new Set(rest.slice(index).map(task => task.id));
    if (block.some(task => task.parents.some(p => later.has(p)))) return {...result, reason: "chain"};
    const inBlock = new Set(block.map(task => task.id));
    const priorityOf = task => inBlock.has(task.id) ? target.priority : task.priority;
    const ordered = orderedQueue(order, priorityOf);
    if (ordered.some((task, i) => task !== order[i])) return {...result, reason: "priority"};
    return result;
  }

  function hint(choice) {
    const d = tools.dataset;
    const parts = [];
    if (choice.reason === "chain") parts.push(d.dropChain);
    else if (choice.reason === "priority") parts.push(d.dropPriority);
    else if (!choice.same && choice.priority !== drag.block[0].priority) {
      parts.push(d.dropBecomes.replace("%s", d["prio" + choice.priority[0].toUpperCase() + choice.priority.slice(1)]));
    }
    if (drag.block.length > 1) parts.push(d.dropCarries.replace("%d", drag.block.length - 1));
    return parts.join(" · ");
  }

  function start(row, event) {
    const block = blockOf(row.dataset.queueId);
    const inBlock = new Set(block);
    const rest = queue.filter(task => !inBlock.has(task));
    if (!rest.length) return;
    const tops = new Map(queue.map(task => [task, task.row.getBoundingClientRect().top + scrollY]));
    const heights = new Map(queue.map(task => [task, task.row.offsetHeight]));
    const first = tops.get(queue[0]);
    const last = tops.get(queue.at(-1)) + heights.get(queue.at(-1));
    const blockHeight = block.reduce((sum, task) => sum + heights.get(task), 0);
    drag = {block, rest, tops, heights, first, last, blockHeight, pointerId: event.pointerId,
            startY: event.clientY + scrollY, clientY: event.clientY, choice: null, index: -1, frame: 0};
    swallowClick = true;
    document.body.classList.add("queue-dragging");
    row.closest("ul").classList.add("queue-sorting");
    block.forEach((task, i) => task.row.classList.add(i ? "is-carried" : "is-lifted"));
    if (navigator.vibrate && event.pointerType === "touch") navigator.vibrate(12);
    try { row.setPointerCapture(event.pointerId); } catch { /* the pointer may be gone */ }
    move();
    autoScroll();
  }

  function slotTops(order, state = drag) {
    const result = new Map();
    let top = state.first;
    for (const task of order) {
      result.set(task, top);
      top += state.heights.get(task);
    }
    return result;
  }

  function move() {
    const {block, rest, tops, heights} = drag;
    const lead = block[0];
    // Follow the pointer, kept within the queue so the row never leaves the list.
    let top = tops.get(lead) + (drag.clientY + scrollY - drag.startY);
    top = Math.min(Math.max(top, drag.first), drag.last - drag.blockHeight);
    // Choose the gap whose slot is nearest to where the dragged row is now.
    let best = 0;
    let bestDistance = Infinity;
    let slot = drag.first;
    for (let i = 0; i <= rest.length; i++) {
      const distance = Math.abs(slot - top);
      if (distance < bestDistance) [best, bestDistance] = [i, distance];
      if (i < rest.length) slot += heights.get(rest[i]);
    }
    if (best !== drag.index) {
      drag.index = best;
      drag.choice = plan(block, rest, best);
      const slots = slotTops(drag.choice.order);
      for (const task of rest) task.row.style.transform = `translateY(${slots.get(task) - tops.get(task)}px)`;
      lead.row.classList.toggle("is-refused", Boolean(drag.choice.reason));
      const text = hint(drag.choice);
      if (text) lead.row.dataset.hint = text;
      else delete lead.row.dataset.hint;
    }
    let offset = top;
    for (const task of block) {
      task.row.style.transform = `translateY(${offset - tops.get(task)}px)`;
      offset += heights.get(task);
    }
  }

  function autoScroll() {
    if (!drag) return;
    const edge = Math.min(80, innerHeight / 5);
    let speed = 0;
    if (drag.clientY < edge) speed = -Math.ceil((edge - drag.clientY) / 6);
    else if (drag.clientY > innerHeight - edge) speed = Math.ceil((drag.clientY - innerHeight + edge) / 6);
    if (speed) {
      const before = scrollY;
      scrollBy(0, speed);
      if (scrollY !== before) move();
    }
    drag.frame = requestAnimationFrame(autoScroll);
  }

  function reset(animate) {
    for (const task of queue) {
      task.row.classList.remove("is-lifted", "is-carried", "is-refused", "is-dropping");
      delete task.row.dataset.hint;
      if (!animate) task.row.style.transition = "none";
      task.row.style.transform = "";
    }
    requestAnimationFrame(() => queue.forEach(task => task.row.style.transition = ""));
    document.body.classList.remove("queue-dragging");
    rows[0].closest("ul").classList.remove("queue-sorting");
  }

  async function finish(cancelled) {
    const current = drag;
    const choice = current.choice;
    const refused = !cancelled && choice && choice.reason ? hint(choice) : "";
    drag = null;
    cancelAnimationFrame(current.frame);
    if (cancelled || !choice || choice.same || choice.reason) {
      if (refused) error.textContent = refused;
      reset(!reduced);
      setTimeout(() => { swallowClick = false; }, 0);
      return;
    }
    // Settle into the gap, then save. The list is then replaced with the server's order.
    const slots = slotTops(choice.order, current);
    current.block.forEach(task => {
      task.row.classList.add("is-dropping");
      task.row.style.transform = `translateY(${slots.get(task) - current.tops.get(task)}px)`;
    });
    setTimeout(() => { swallowClick = false; }, 0);
    if (!await submit(choice.action, [current.block[0].id], choice.target)) reset(!reduced);
  }

  function end(cancelled) {
    finish(cancelled).catch(err => {
      console.error("Queue drag failed", err);
      pending = false;
      error.textContent = tools.dataset.error;
      reset(false);
      update();
    });
  }

  function disarm() {
    if (!armed) return;
    clearTimeout(armed.timer);
    armed = null;
  }

  for (const task of queue) {
    const row = task.row;
    row.addEventListener("pointerdown", event => {
      if (pending || drag || armed || event.button !== 0 || !event.isPrimary) return;
      if (event.target.closest("button, input, select, textarea, label, summary")) return;
      const grip = Boolean(event.target.closest(".queue-grip"));
      armed = {row, x: event.clientX, y: event.clientY, pointerId: event.pointerId,
               touch: event.pointerType !== "mouse" && !grip, timer: 0};
      if (armed.touch) {
        // On a phone, a short hold starts the drag so a swipe still scrolls the page.
        armed.timer = setTimeout(() => {
          const press = armed;
          armed = null;
          start(press.row, {pointerId: press.pointerId, clientY: press.y, pointerType: "touch"});
        }, 300);
      }
    });
    row.addEventListener("click", event => {
      if (swallowClick) {
        event.preventDefault();
        event.stopPropagation();
      }
    }, true);
    row.addEventListener("contextmenu", event => {
      if (armed || drag) event.preventDefault();
    });
  }

  addEventListener("pointermove", event => {
    if (armed && event.pointerId === armed.pointerId) {
      const distance = Math.hypot(event.clientX - armed.x, event.clientY - armed.y);
      if (armed.touch) {
        if (distance > 10) disarm();  // the person is scrolling
      } else if (distance > 4) {
        const press = armed;
        armed = null;
        start(press.row, {pointerId: press.pointerId, clientY: press.y, pointerType: event.pointerType});
      }
    }
    if (drag && event.pointerId === drag.pointerId) {
      drag.clientY = event.clientY;
      move();
    }
  }, {signal});
  addEventListener("pointerup", event => {
    if (armed && event.pointerId === armed.pointerId) disarm();
    if (drag && event.pointerId === drag.pointerId) end(false);
  }, {signal});
  addEventListener("pointercancel", event => {
    if (armed && event.pointerId === armed.pointerId) disarm();
    if (drag && event.pointerId === drag.pointerId) end(true);
  }, {signal});
  addEventListener("keydown", event => {
    if (drag && event.key === "Escape") end(true);
  }, {signal});
  // While a task is dragged, a finger moving on the screen moves the task, not the page.
  addEventListener("touchmove", event => {
    if (drag && event.cancelable) event.preventDefault();
  }, {passive: false, signal});

  update();
  return () => pending || Boolean(drag || armed) || selected().length > 0 || Boolean(error.textContent);
}

let current = null;  // {controller, busy} of the rows on the page now
let pendingFocus = null;  // {id, move} restored after a keyboard reorder swaps #tasks-live

function boot() {
  if (current) current.controller.abort();
  current = null;
  const tools = document.getElementById("queue-tools");
  if (!tools) return;
  const controller = new AbortController();
  current = {controller, busy: setup(tools, controller.signal)};
  if (pendingFocus) {
    const wanted = pendingFocus;
    pendingFocus = null;
    const row = document.querySelector(`[data-queue-id="${CSS.escape(wanted.id)}"]`);
    if (row) {
      const target = row.querySelector(`[data-move="${wanted.move}"]:not(:disabled)`)
        || row.querySelector("[data-move]:not(:disabled)")
        || row.querySelector(".task-title");
      if (target) target.focus({preventScroll: true});
    }
  }
}

// Never update the list under a drag, a pending save, selected rows or an error being read.
if (window.BatonLive) window.BatonLive.hold(() => Boolean(current && current.busy()));
document.addEventListener("baton:live", boot);
boot();
})();
