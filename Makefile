.PHONY: demo test lint web
demo:
	python3 demo.py
test:
	python3 -m unittest discover -s tests -v
lint:
	ruff check src tests demo.py || python3 -m ruff check src tests demo.py
web:
	python3 -m http.server 8000 --directory web
