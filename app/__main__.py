"""
Entry point for running the worker as a module.
Usage: python -m app.worker
"""
from .worker import main

# When called as python -m app.worker, execute the worker
main()