import psutil

def snapshot():
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "ram_used_gb": round((vm.total - vm.available) / (1024**3), 1),
        "ram_total_gb": round(vm.total / (1024**3), 1),
    }
