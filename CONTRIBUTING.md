# Contributing

Bug reports and pull requests are welcome. For a larger change, open an issue first.

```sh
make setup   # Python and front dependencies (Python 3.13, uv, Node 24, Docker)
make check   # lint, types, corpus replay, tests, evaluation replay, front
```

`make check` must pass. It starts Postgres in Docker and never calls a model: answers come from
`evals/recordings/` and `evals/hard/recordings/`. If you change a prompt, the corpus or a
question, record again (see the README) and commit the updated recordings, traces and reports;
a changed corpus needs a new generator version.

Anything that touches permissions needs a test that fails without the change: the database
policies are the only thing keeping a passage from the wrong reader.

Commits: one line, `type(scope): subject`, in English.
