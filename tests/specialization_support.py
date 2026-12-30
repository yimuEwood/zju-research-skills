"""Shared CLI and module loading for isolated end-to-end examples."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def script(skill, filename):
    path = ROOT / "skills" / ("zju-" + skill) / "scripts" / (filename + ".py")
    spec = importlib.util.spec_from_file_location("test_specialization_" + skill.replace("-", "_") + "_" + filename, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    previous = sys.modules.get(spec.name)
    sys.modules[spec.name] = module  # Dataclasses resolve postponed annotations via __module__.
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
        if previous is None:
            sys.modules.pop(spec.name, None)
        else:
            sys.modules[spec.name] = previous
    return module


def cli(module, cwd, *args, code=0):
    result = subprocess.run([sys.executable, "-X", "utf8", module.__file__, *map(str, args)], cwd=cwd,
                            text=True, encoding="utf-8", capture_output=True, timeout=50)
    if result.returncode != code:
        raise AssertionError(f"{Path(module.__file__).name}: {result.returncode} != {code}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
