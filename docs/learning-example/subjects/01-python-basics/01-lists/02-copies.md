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

```python check
id: with-item
prompt: >-
  Write `with_item(items, item)`: it returns a new list with `item` at the end, and
  leaves `items` as it was.
start: |
  def with_item(items, item):
      items.append(item)
      return items
tests:
  - call: with_item([1, 2], 3)
    expect: "[1, 2, 3]"
  - call: |
      mine = [1, 2]
      with_item(mine, 3)
      mine
    expect: "[1, 2]"
    note: The list that was given changed too.
  - call: with_item([], "a")
    expect: '["a"]'
hints:
  - Which list does `append` change, and who else has it?
  - Make a list of your own first, then add to that one.
  - "`return items + [item]` builds a new list and touches neither."
explain: >-
  `append` changes the list it is called on, and `items` is the caller's list under
  another name. A copy, or `+`, gives a list of your own.
```
