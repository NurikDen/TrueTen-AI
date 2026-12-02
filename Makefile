PY ?= py -3
CASE ?= additional files/benchmarks_v2/benchmarks_v2/cases/easy_daytime_s11.json
BLOCK ?= 1:n029_n030,1:n030_n029

.PHONY: test solve batch results live demo clean

test:
	$(PY) -m unittest discover -s tests -v

solve:
	$(PY) -m scooter.cli solve "$(CASE)" -o out/solve.json

batch:
	$(PY) -m scooter.cli batch --output out/results.csv --processes 8

results:
	$(PY) experiments/run_all.py --all --processes 8

live:
	$(PY) -m scooter.cli live --case "$(CASE)" --port 8000

demo:
	$(PY) -m scooter.cli demo "$(CASE)" -o out/demo.json --block "$(BLOCK)"

clean:
	$(PY) -c "import shutil, pathlib; shutil.rmtree(pathlib.Path('out'), ignore_errors=True)"
