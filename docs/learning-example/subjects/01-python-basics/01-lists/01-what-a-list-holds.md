---
title: What a list holds
summary: A list does not hold its values. It holds references to objects that live elsewhere.
minutes: 15
---

By the end of this part you should be able to say, without looking, what
`[10, 20, 30]` stores and why changing a list through one name shows up
through another.

## The mechanism

A list stores a row of [[reference|references]]. Each one points to an object
somewhere else in memory. The numbers are not inside the list.

```python
numbers = [10, 20, 30]
grid = [[0, 0]]      # a list holding one list; [[0, 0]] here is Python, not a link
```

Inline code is plain text too: `grid = [[0, 0]]`.

> [!IMPORTANT]
> A name is a label on an object, and a list is a row of such labels. Assigning
> never copies anything.

Pick a box in the list and see which object it points to.

```widget
src: widgets/list-boxes.html
title: A list is a row of references
height: 240
```

```check
id: what-a-list-stores
type: single
prompt: In `[10, 20, 30]`, where are the three numbers?
options:
  - Inside the list, one after the other.
  - In three separate objects; the list holds a [[reference]] to each.
  - In a hidden copy made when the list is printed.
answer: 2
explain: >-
  The list holds references. Each number is an object of its own, elsewhere in
  memory.
```

## Two names, one list

Because a list is [[mutable]], a change made through one name is visible through
every other name for the same list. Run it and look at the last line:

```python run
a = [1, 2, 3]
b = a          # no copy: b is a second name for the same list
b.append(4)
print(a)       # [1, 2, 3, 4]
print(a is b)  # True
```

The talk [[video:names-and-values]] explains this model step by step, and the
[[tool:python-docs]] cover every list method. Arrays work differently: see
[[paper:numpy-array-programming]].
