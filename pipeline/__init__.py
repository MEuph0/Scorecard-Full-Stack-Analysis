"""College Scorecard -> PostgreSQL pipeline.

Stages (each is its own module so it can be run, tested and explained alone):
    download.py  find and fetch the newest release from the official site
    clean.py     turn raw text into typed, validated values
    schema.py    create / migrate PostgreSQL tables from the column map
    load.py      write one release into PostgreSQL in a single transaction
    run.py       command-line entry point that chains the stages
"""
