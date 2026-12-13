---
title: Copies
summary: How to get a list of your own, and why a shallow copy is not always enough.
---

When you need your own list, ask for a copy: `b = a.copy()` or `b = list(a)`.

| Code | What you get |
|---|---|
| `b = a` | the same list under a second name |
| `b = a.copy()` | a [[shallow-copy\|shallow copy]]: a new list with the same references |

> [!WARNING]
> A [[shallow-copy|shallow copy]] copies the references, not the objects. If the
> list holds other lists, both copies still share them.

```check
id: which-are-copies
type: multi
prompt: Which lines give `b` a list of its own?
options:
  - "`b = a`"
  - "`b = a.copy()`"
  - "`b = list(a)`"
answer: [2, 3]
explain: >-
  `a.copy()` and `list(a)` build a new list. `b = a` only adds a name. Both copies
  are shallow: nested lists are still shared.
```
