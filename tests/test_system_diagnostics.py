
from app.system.diagnostics import SystemDiagnostics


def test_collect_system_report():
    report = SystemDiagnostics().collect()
    assert report.os_name
    assert report.architecture
    assert report.logical_cpus >= 1
    assert report.ram_gb > 0
    assert isinstance(report.runtimes, list)
    assert isinstance(report.gpus, list)


def test_runtime_probe_contains_ollama_entry():
    probes = SystemDiagnostics().detect_runtimes()
    names = {p.name for p in probes}
    assert "Ollama" in names
    assert "Python" in names
