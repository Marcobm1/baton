# Example course

A tiny course in the format of [docs/learning.md](../learning.md). It uses every
feature once, the tests load it, and it is what you copy to start your own:

    cp -r docs/learning-example ~/my-course
    baton learn check ~/my-course

Then set `BATON_LEARNING_DIR` to that folder. Baton only reads it.

This README is not part of the course: files the format does not name are ignored.
