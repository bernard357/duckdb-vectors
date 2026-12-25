# Multilingual fixture

Four short pages about a fictional repair workshop, each in one language:
French, German, Spanish and Japanese. They are written for this project, under its licence.

`questions.yaml` lists questions with the page that answers them. Some are in
the language of the page, others in another language, and some hold a code that
only the keyword search can find.

`scripts/make_conformance_set.py` builds a database from these pages, to compare
another implementation of the search with the Python one.
